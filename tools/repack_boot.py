#!/usr/bin/env python3
"""
Repack an Android Boot Image (header v0/v1/v2) by replacing the kernel (Image.gz-dtb)
while keeping the original header parameters, cmdline, ramdisk, and optional second/dtbo/dtb intact.

Designed for Xiaomi Mi 8 (dipper) MIUI 12.5 Android 10 (boot header v1, page_size=4096)
so you can safely test a newly built Image.gz-dtb with `fastboot boot boot_susfs.img`
before flashing anything to the boot partition.
"""
import argparse
import hashlib
import struct
from pathlib import Path


def align(size: int, page_size: int) -> int:
    return ((size + page_size - 1) // page_size) * page_size


def pad(data: bytes, page_size: int) -> bytes:
    rem = len(data) % page_size
    return data if rem == 0 else data + b"\x00" * (page_size - rem)


def repack(base_boot: Path, new_kernel: Path, output_boot: Path) -> None:
    raw = base_boot.read_bytes()
    if len(raw) < 4096 or raw[:8] != b"ANDROID!":
        raise ValueError(f"{base_boot} is not a valid Android boot image (missing ANDROID! magic)")

    (
        kernel_size,
        kernel_addr,
        ramdisk_size,
        ramdisk_addr,
        second_size,
        second_addr,
        tags_addr,
        page_size,
        header_ver,
        os_ver,
    ) = struct.unpack("<10I", raw[8:48])

    if header_ver not in (0, 1, 2):
        raise ValueError(f"Unsupported Android boot header version: {header_ver}")

    offset = page_size
    old_kernel_aligned = align(kernel_size, page_size)
    offset += old_kernel_aligned

    ramdisk = raw[offset : offset + ramdisk_size]
    offset += align(ramdisk_size, page_size)

    second = raw[offset : offset + second_size]
    offset += align(second_size, page_size)

    rec_dtbo = b""
    rec_dtbo_size = 0
    if header_ver >= 1:
        rec_dtbo_size, _rec_dtbo_offset, _header_size = struct.unpack("<IQI", raw[1632:1648])
        rec_dtbo = raw[offset : offset + rec_dtbo_size]
        offset += align(rec_dtbo_size, page_size)

    dtb = b""
    dtb_size = 0
    if header_ver >= 2:
        dtb_size, _dtb_addr = struct.unpack("<IQ", raw[1648:1660])
        dtb = raw[offset : offset + dtb_size]

    kernel_bytes = new_kernel.read_bytes()
    if not kernel_bytes:
        raise ValueError(f"{new_kernel} is empty")

    # Recompute Android boot image SHA-1 ID field (bytes 576..608, zero-padded to 32 bytes)
    sha = hashlib.sha1()
    sha.update(kernel_bytes)
    sha.update(struct.pack("<I", len(kernel_bytes)))
    sha.update(ramdisk)
    sha.update(struct.pack("<I", len(ramdisk)))
    sha.update(second)
    sha.update(struct.pack("<I", len(second)))
    if header_ver >= 1:
        sha.update(rec_dtbo)
        sha.update(struct.pack("<I", len(rec_dtbo)))
    if header_ver >= 2:
        sha.update(dtb)
        sha.update(struct.pack("<I", len(dtb)))
    boot_id = sha.digest().ljust(32, b"\x00")

    header = bytearray(raw[:page_size])
    struct.pack_into("<I", header, 8, len(kernel_bytes))
    header[576:608] = boot_id

    if header_ver >= 1 and rec_dtbo_size > 0:
        new_rec_dtbo_offset = (
            page_size
            + align(len(kernel_bytes), page_size)
            + align(len(ramdisk), page_size)
            + align(len(second), page_size)
        )
        struct.pack_into("<Q", header, 1636, new_rec_dtbo_offset)

    out_chunks = [bytes(header), pad(kernel_bytes, page_size)]
    if ramdisk_size:
        out_chunks.append(pad(ramdisk, page_size))
    if second_size:
        out_chunks.append(pad(second, page_size))
    if rec_dtbo_size:
        out_chunks.append(pad(rec_dtbo, page_size))
    if dtb_size:
        out_chunks.append(pad(dtb, page_size))

    repacked = b"".join(out_chunks)
    if len(repacked) > 64 * 1024 * 1024:
        raise ValueError(f"Repacked boot image ({len(repacked)} bytes) exceeds dipper 64 MiB boot partition!")

    output_boot.write_bytes(repacked)
    print(f"[+] Repacked {output_boot} ({len(repacked):,} bytes)")
    print(f"    header_ver={header_ver}, page_size={page_size}")
    print(f"    kernel: {kernel_size:,} -> {len(kernel_bytes):,} bytes")
    print(f"    ramdisk: {ramdisk_size:,} bytes (preserved)")
    print(f"    SHA256: {hashlib.sha256(repacked).hexdigest()}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Repack Xiaomi Mi 8 (dipper) boot.img with a new Image.gz-dtb")
    p.add_argument("base_boot", type=Path, help="Original/backup boot.img (e.g. boot_backup_ksu095.img)")
    p.add_argument("new_kernel", type=Path, help="Newly built Image.gz-dtb")
    p.add_argument("output_boot", type=Path, help="Output boot image path (e.g. boot_susfs.img)")
    args = p.parse_args()
    repack(args.base_boot, args.new_kernel, args.output_boot)
