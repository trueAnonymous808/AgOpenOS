#!/usr/bin/env python3
"""Lets machines without UEFI start from a disk or stick: GRUB for the old BIOS in front of the first partition.

  bios.py <disk or image> <boot.img> <core.img>

What grub-bios-setup does, for a GPT disk of ours. The partitions begin at 1 MiB, so there is room between
the table and them, and nothing in the table changes: UEFI machines start as before.
"""
import os
import struct
import sys

SECTOR = 512
FIRST, END = 34, 2048               # behind the partition table, before the first partition
KERNEL_SECTOR, DRIVE_CHECK = 0x5C, 0x66     # places in boot.img
BPB, TABLE = slice(3, 0x5A), slice(440, 512)        # what stays of the first sector that is there
# Some old machines only start a disk with a partition marked active, some new ones refuse a GPT disk whose
# own entry is marked. An empty entry with the mark suits both (Debian's and Ubuntu's sticks do the same).
ACTIVE = bytes.fromhex("80000200 00000200 00000000 01000000")


def first_sector(boot, old):
    """boot.img around the partition table that is there."""
    if len(boot) != SECTOR or old[510:] != b"\x55\xaa" or old[450] != 0xEE:
        raise ValueError("no GPT disk, or no boot.img")
    new = bytearray(boot)
    new[BPB], new[TABLE] = old[BPB], old[TABLE]
    struct.pack_into("<Q", new, KERNEL_SECTOR, FIRST)
    new[DRIVE_CHECK:DRIVE_CHECK + 2] = b"\x90\x90"      # firmware that passes a wrong drive number
    if not any(new[462:510]):
        new[462:478] = ACTIVE
    return bytes(new)


def placed(core):
    """core.img told where the rest of it is; grub-mkimage has filled in how long that is."""
    core = bytearray(core.ljust(-(-len(core) // SECTOR) * SECTOR, b"\0"))
    if not SECTOR < len(core) <= (END - FIRST) * SECTOR:
        raise ValueError("core.img does not fit")
    struct.pack_into("<Q", core, SECTOR - 12, FIRST + 1)
    return bytes(core)


def write(disk, boot, core):
    with open(boot, "rb") as b, open(core, "rb") as c, open(disk, "r+b") as f:
        rest = placed(c.read())
        first = first_sector(b.read(), f.read(SECTOR))
        f.seek(SECTOR)
        if f.read(8) != b"EFI PART":
            raise ValueError("the partition table is not at 512 bytes")     # sectors of 4096: no BIOS starts from these
        f.seek(FIRST * SECTOR)
        f.write(rest)
        f.flush()
        os.fsync(f.fileno())
        f.seek(0)
        f.write(first)
        f.flush()
        os.fsync(f.fileno())


if __name__ == "__main__":
    write(*sys.argv[1:])
