#!/usr/bin/env python3
"""Integrate extra out-of-tree drivers and stealth tweaks for Xiaomi Mi 8 (dipper, Linux 4.9.186):
  1. Realtek USB 1G/2.5G Ethernet (wget/realtek-r8152-linux -> drivers/net/usb/)
  2. exFAT filesystem (arter97/exfat-linux -> fs/exfat/)
  3. WireGuard VPN (WireGuard/wireguard-linux-compat -> net/wireguard/)
  4. Strip '-dirty' localversion suffix from scripts/setlocalversion
"""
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


def insert_after_regex(path: Path, pattern: str, insertion: str, guard: str) -> str:
    text = path.read_text(encoding="utf-8")
    if guard in text:
        return "already_wired"
    matches = list(re.finditer(pattern, text, flags=re.M))
    if len(matches) != 1:
        raise RuntimeError(f"{path}: expected 1 match for {pattern!r}, found {len(matches)}")
    pos = matches[0].end()
    new_text = text[:pos] + "\n" + insertion + text[pos:]
    path.write_text(new_text, encoding="utf-8", newline="\n")
    return "wired"


def strip_werror(root: Path) -> list[str]:
    modified: list[str] = []
    for p in list(root.rglob("Makefile")) + list(root.rglob("Kbuild*")):
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        new_text = re.sub(r"(^|[\s=])-Werror(\b|\\)", r"\1-Wno-error\2", text, flags=re.M)
        if new_text != text:
            p.write_text(new_text, encoding="utf-8", newline="\n")
            modified.append(str(p.relative_to(root)))
    return modified


def integrate_r8152(kernel: Path, r8152_src: Path) -> dict:
    src_c = r8152_src / "r8152.c"
    src_h = r8152_src / "compatibility.h"
    for f in (src_c, src_h):
        if not f.is_file():
            raise RuntimeError(f"Missing {f}")

    dst_dir = kernel / "drivers/net/usb"
    shutil.copy2(src_c, dst_dir / "r8152.c")
    shutil.copy2(src_h, dst_dir / "compatibility.h")

    c_text = (dst_dir / "r8152.c").read_text(encoding="utf-8", errors="ignore")
    if "r8156_init" not in c_text:
        raise RuntimeError("Copied r8152.c does not contain r8156_init (2.5G support missing?)")
    ver_match = re.search(r'#define\s+DRIVER_VERSION\s+(.+)', c_text)
    version = ver_match.group(1).strip() if ver_match else "unknown"

    # Linux < 5.5 lacks skb_queue_len_lockless(), which r8152 v2.22.1 uses in rtl_enable()
    compat_h = dst_dir / "compatibility.h"
    compat_text = compat_h.read_text(encoding="utf-8", errors="ignore")
    if "skb_queue_len_lockless" not in compat_text:
        helper = (
            "\n#if LINUX_VERSION_CODE < KERNEL_VERSION(5,5,0)\n"
            "static inline __u32 skb_queue_len_lockless(const struct sk_buff_head *list_)\n"
            "{\n"
            "\treturn READ_ONCE(list_->qlen);\n"
            "}\n"
            "#endif\n"
        )
        anchor = "#endif /* LINUX_COMPATIBILITY_H */"
        if anchor in compat_text:
            compat_text = compat_text.replace(anchor, helper + "\n" + anchor, 1)
        else:
            compat_text += helper
        compat_h.write_text(compat_text, encoding="utf-8", newline="\n")

    mk = dst_dir / "Makefile"
    mk_text = mk.read_text(encoding="utf-8")
    cflags_line = (
        "CFLAGS_r8152.o += -DLINUX_VERSION_MAJOR=$(VERSION) "
        "-DLINUX_VERSION_PATCHLEVEL=$(PATCHLEVEL) "
        "-DLINUX_VERSION_SUBLEVEL=$(SUBLEVEL) -Wno-error"
    )
    if "LINUX_VERSION_MAJOR" not in mk_text:
        if not mk_text.endswith("\n"):
            mk_text += "\n"
        mk.write_text(mk_text + "\n" + cflags_line + "\n", encoding="utf-8", newline="\n")
        mk_status = "cflags_added"
    else:
        mk_status = "already_configured"

    return {
        "driver": "r8152 (RTL8152/8153/8156/8156B/8157 1G & 2.5G USB Ethernet)",
        "version": version,
        "makefile": mk_status,
    }


def integrate_exfat(kernel: Path, exfat_src: Path) -> dict:
    for required in ("Kconfig", "Makefile", "super.c"):
        if not (exfat_src / required).is_file():
            raise RuntimeError(f"Missing {exfat_src / required}")

    dst = kernel / "fs/exfat"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(
        exfat_src,
        dst,
        ignore=shutil.ignore_patterns(".git", ".github", "debian", "*.md"),
    )
    werror_fixed = strip_werror(dst)

    kcfg_status = insert_after_regex(
        kernel / "fs/Kconfig",
        r'^source "fs/ntfs/Kconfig"$',
        'source "fs/exfat/Kconfig"',
        'source "fs/exfat/Kconfig"',
    )
    mk_status = insert_after_regex(
        kernel / "fs/Makefile",
        r'^obj-\$\(CONFIG_NTFS_FS\)\s*\+=\s*ntfs/$',
        "obj-$(CONFIG_EXFAT_FS)\t\t+= exfat/",
        "CONFIG_EXFAT_FS",
    )

    return {
        "driver": "arter97/exfat-linux",
        "kconfig": kcfg_status,
        "makefile": mk_status,
        "werror_stripped": werror_fixed,
    }


def integrate_wireguard(kernel: Path, wg_src: Path) -> dict:
    src_dir = wg_src / "src"
    for required in ("Kbuild", "Kconfig", "main.c"):
        if not (src_dir / required).is_file():
            raise RuntimeError(f"Missing {src_dir / required}")

    dst = kernel / "net/wireguard"
    if dst.exists() or dst.is_symlink():
        if dst.is_symlink():
            dst.unlink()
        else:
            shutil.rmtree(dst)
    shutil.copytree(
        src_dir,
        dst,
        ignore=shutil.ignore_patterns(".git", ".github"),
    )
    werror_fixed = strip_werror(dst)

    kcfg_status = insert_after_regex(
        kernel / "net/Kconfig",
        r"^if INET$",
        'source "net/wireguard/Kconfig"',
        'source "net/wireguard/Kconfig"',
    )
    mk_status = insert_after_regex(
        kernel / "net/Makefile",
        r"^obj-\$\(CONFIG_NETFILTER\)\s*\+=\s*netfilter/$",
        "obj-$(CONFIG_WIREGUARD)\t\t+= wireguard/",
        "CONFIG_WIREGUARD",
    )

    return {
        "driver": "WireGuard/wireguard-linux-compat",
        "kconfig": kcfg_status,
        "makefile": mk_status,
        "werror_stripped": werror_fixed,
    }


def strip_dirty_version(kernel: Path) -> dict:
    slv = kernel / "scripts/setlocalversion"
    if not slv.is_file():
        raise RuntimeError(f"Missing {slv}")
    text = slv.read_text(encoding="utf-8")
    target = "printf '%s' -dirty"
    count = text.count(target)
    if count > 0:
        slv.write_text(text.replace(target, "printf '%s' ''"), encoding="utf-8", newline="\n")
        return {"file": "scripts/setlocalversion", "replaced_occurrences": count}
    return {"file": "scripts/setlocalversion", "replaced_occurrences": 0, "status": "already_stripped"}


def fixup_susfs_nolog(kernel: Path) -> dict:
    """SUSFS v2.4.0 omits SUSFS_LOGI_RL/SUSFS_LOGE_RL stubs when CONFIG_KSU_SUSFS_ENABLE_LOG=n."""
    susfs_c = kernel / "fs/susfs.c"
    if not susfs_c.is_file():
        return {"file": "fs/susfs.c", "status": "not_present"}
    text = susfs_c.read_text(encoding="utf-8", errors="ignore")
    old = "#else\n#define SUSFS_LOGI(fmt, ...) \n#define SUSFS_LOGE(fmt, ...) \n#endif"
    old_stripped = "#else\n#define SUSFS_LOGI(fmt, ...)\n#define SUSFS_LOGE(fmt, ...)\n#endif"
    new = (
        "#else\n"
        "#define SUSFS_LOGI(fmt, ...)\n"
        "#define SUSFS_LOGE(fmt, ...)\n"
        "#define SUSFS_LOGI_RL(fmt, ...)\n"
        "#define SUSFS_LOGE_RL(fmt, ...)\n"
        "#endif"
    )
    if "#define SUSFS_LOGI_RL(fmt, ...)\n#define SUSFS_LOGE_RL(fmt, ...)\n#endif" in text:
        return {"file": "fs/susfs.c", "status": "already_fixed"}
    for candidate in (old, old_stripped):
        if candidate in text:
            susfs_c.write_text(text.replace(candidate, new, 1), encoding="utf-8", newline="\n")
            return {"file": "fs/susfs.c", "status": "fixed"}
    return {"file": "fs/susfs.c", "status": "pattern_not_needed"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("kernel", type=Path, help="Path to kernel source tree")
    parser.add_argument("--r8152", type=Path, help="Path to realtek-r8152-linux checkout")
    parser.add_argument("--exfat", type=Path, help="Path to arter97/exfat-linux checkout")
    parser.add_argument("--wireguard", type=Path, help="Path to wireguard-linux-compat checkout")
    parser.add_argument("--no-strip-dirty", action="store_true", help="Do not strip -dirty suffix")
    args = parser.parse_args()

    kernel = args.kernel.resolve()
    report: dict = {}

    if args.r8152:
        report["r8152"] = integrate_r8152(kernel, args.r8152.resolve())
    if args.exfat:
        report["exfat"] = integrate_exfat(kernel, args.exfat.resolve())
    if args.wireguard:
        report["wireguard"] = integrate_wireguard(kernel, args.wireguard.resolve())
    if not args.no_strip_dirty:
        report["strip_dirty"] = strip_dirty_version(kernel)
    report["susfs_nolog_fix"] = fixup_susfs_nolog(kernel)

    (kernel / "extra-features-report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
