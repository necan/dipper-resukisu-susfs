#!/usr/bin/env python3
"""Integrate pinned MiCode sdm845 audio + WLAN drivers as built-in (=y) for MIUI 12.5 dipper (4.9.186)."""
import argparse
import json
import re
import shutil
from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected 1 occurrence of patch target, found {count}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")


def strip_werror(root: Path) -> list[str]:
    modified: list[str] = []
    for p in list(root.rglob("Makefile")) + list(root.rglob("Kbuild")):
        text = p.read_text(encoding="utf-8", errors="ignore")
        new_text = re.sub(r"(^|[\s=])-Werror(\b|\\)", r"\1-Wno-error\2", text, flags=re.M)
        if new_text != text:
            p.write_text(new_text, encoding="utf-8", newline="\n")
            modified.append(str(p.relative_to(root)))
    return modified


def patch_ksud_boot_wlan(kernel: Path) -> str:
    """Inject boot_wlan trigger into BakaSU (ReSukiSU) or SukiSU init.rc hook so built-in qcacld-3.0 starts on boot."""
    candidates = [
        kernel / "KernelSU/kernel/runtime/ksud_integration.c",
        kernel / "drivers/kernelsu/runtime/ksud_integration.c",
        kernel / "drivers/kernelsu/runtime/ksud.c",
        kernel / "KernelSU/kernel/ksud.c",
    ]
    target = next((p for p in candidates if p.is_file()), None)
    if target is None:
        raise RuntimeError("Could not find ksud_integration.c / ksud.c to inject boot_wlan trigger")

    text = target.read_text(encoding="utf-8")
    if "/sys/kernel/boot_wlan/boot_wlan" in text:
        return f"{target.relative_to(kernel)} (already patched)"

    if "KERNEL_SU_DOMAIN" in text:
        trigger_line = (
            '    "\texec u:r:" KERNEL_SU_DOMAIN ":s0 root -- '
            '/system/bin/sh -c \\"echo 1 > /sys/kernel/boot_wlan/boot_wlan\\"\\n"\n'
        )
    else:
        trigger_line = (
            '    "    exec u:r:ksu:s0 root -- '
            '/system/bin/sh -c \\"echo 1 > /sys/kernel/boot_wlan/boot_wlan\\"\\n"\n'
        )

    for event in ("on nonencrypted", "on property:vold.decrypt=trigger_restart_framework"):
        anchor = f'    "{event}\\n"\n'
        if text.count(anchor) != 1:
            raise RuntimeError(f"{target}: expected 1 anchor {anchor!r}, found {text.count(anchor)}")
        text = text.replace(anchor, anchor + trigger_line, 1)

    target.write_text(text, encoding="utf-8", newline="\n")
    return str(target.relative_to(kernel))


def integrate(kernel: Path, wlan_src: Path) -> None:
    audio = kernel / "techpack/audio"
    if not audio.is_dir():
        raise RuntimeError(f"Missing {audio} (clone MiCode/vendor_qcom_opensource_audio-kernel first)")

    # 1. Convert sdm845 audio module options (=m) to built-in (=y)
    conf = audio / "config/sdm845auto.conf"
    conf_text = conf.read_text(encoding="utf-8")
    modular = re.findall(r"^(CONFIG_\w+)=m$", conf_text, flags=re.M)
    if modular:
        conf.write_text(re.sub(r"^(CONFIG_\w+)=m$", r"\1=y", conf_text, flags=re.M), encoding="utf-8", newline="\n")

    # 2. Enforce initcall link order: soc -> ipc -> dsp -> asoc; codec providers before sound card
    audio_mk = audio / "Makefile"
    old_order = "obj-y += asoc/\nobj-y += dsp/\nobj-y += ipc/\nobj-y += soc/\n"
    new_order = "obj-y += soc/\nobj-y += ipc/\nobj-y += dsp/\nobj-y += asoc/\n"
    if old_order in audio_mk.read_text(encoding="utf-8"):
        replace_once(audio_mk, old_order, new_order)

    asoc_mk = audio / "asoc/Makefile"
    machine_line = "obj-$(CONFIG_SND_SOC_MACHINE_SDM845) += snd-soc-sdm845.o\n"
    asoc_text = asoc_mk.read_text(encoding="utf-8")
    if asoc_text.count(machine_line) == 1 and not asoc_text.endswith(machine_line):
        replace_once(asoc_mk, machine_line, "")
        asoc_mk.write_text(asoc_mk.read_text(encoding="utf-8") + "\n" + machine_line, encoding="utf-8", newline="\n")

    codecs_mk = audio / "asoc/codecs/Makefile"
    codecs_text = codecs_mk.read_text(encoding="utf-8")
    provider_names = [
        "WCD9XXX_CODEC_CORE",
        "SND_SOC_WCD9XXX_V2",
        "SND_SOC_WCD_MBHC",
        "SND_SOC_WCD_SPI",
        "SND_SOC_WSA881X",
    ]
    moved_lines: list[str] = []
    for name in provider_names:
        hits = [ln for ln in codecs_text.splitlines(True) if re.match(rf"obj-\$\(CONFIG_{name}\)\s*\+=", ln)]
        if len(hits) != 1:
            raise RuntimeError(f"{codecs_mk}: expected 1 line for {name}, found {len(hits)}")
        moved_lines.append(hits[0])
        codecs_text = codecs_text.replace(hits[0], "", 1)
    codecs_mk.write_text("".join(moved_lines) + "\n" + codecs_text, encoding="utf-8", newline="\n")

    techpack_mk = kernel / "techpack/Makefile"
    if not techpack_mk.exists():
        techpack_mk.write_text("obj-y += audio/\n", encoding="utf-8", newline="\n")

    audio_werror_fixed = strip_werror(audio)

    # 3. Copy qcacld-3.0, qca-wifi-host-cmn, fw-api into drivers/staging/
    staging = kernel / "drivers/staging"
    for name in ("qcacld-3.0", "qca-wifi-host-cmn", "fw-api"):
        src = wlan_src / name
        dst = staging / name
        if not src.is_dir():
            raise RuntimeError(f"Missing {src}")
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst)

    qcacld_kbuild = staging / "qcacld-3.0/Kbuild"
    replace_once(
        qcacld_kbuild,
        "WLAN_ROOT := drivers/staging/qcacld-3.0",
        "WLAN_ROOT := $(srctree)/drivers/staging/qcacld-3.0",
    )
    wlan_werror_fixed = strip_werror(staging / "qcacld-3.0")

    staging_mk = staging / "Makefile"
    if "qcacld-3.0" not in staging_mk.read_text(encoding="utf-8"):
        staging_mk.write_text(
            staging_mk.read_text(encoding="utf-8") + "\nobj-$(CONFIG_QCA_CLD_WLAN) += qcacld-3.0/\n",
            encoding="utf-8",
            newline="\n",
        )

    staging_kcfg = staging / "Kconfig"
    if "qcacld-3.0/Kconfig" not in staging_kcfg.read_text(encoding="utf-8"):
        replace_once(
            staging_kcfg,
            "endif # STAGING",
            'source "drivers/staging/qcacld-3.0/Kconfig"\n\nendif # STAGING',
        )

    # 4. Inject boot_wlan trigger into KernelSU init.rc snippet
    ksud_patched = patch_ksud_boot_wlan(kernel)

    report = {
        "audio_converted_to_builtin": modular,
        "audio_werror_stripped": audio_werror_fixed,
        "wlan_builtin": "CONFIG_QCA_CLD_WLAN=y",
        "wlan_werror_stripped": wlan_werror_fixed,
        "boot_wlan_trigger_patched": ksud_patched,
    }
    (kernel / "builtin-drivers-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kernel", type=Path, help="Path to kernel source tree")
    parser.add_argument("wlan", type=Path, help="Path to vendor_qcom_opensource_wlan checkout")
    args = parser.parse_args()
    integrate(args.kernel.resolve(), args.wlan.resolve())
