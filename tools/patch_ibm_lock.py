#!/usr/bin/env python3
"""Patch the 528 B AIX profile in an IBM ST1600FM0013 (6214) SPI flash dump.

WARNING: the dump MUST come from the exact disk it will be written back to.
The configuration block contains that unit's serial number and calibration.

Checksum: the sum of 16-bit little-endian words across the whole block
(including the checksum field) must be 0. Derived from the hddguru analysis
of the LOD format.

Usage:
  python patch_ibm_lock.py input.bin output.bin [--mode blocksize] [--also-inquiry]

The default keeps all complete 512 B sectors (3,125,627,562, 384 B left over).
The README explicitly selects the model's nominal count with --blocks 3125627568.
"""
import argparse
import struct
from pathlib import Path

MAGIC = b"yqnI"
CONFIG_LENGTH = 0x6F0
UINT32_MAX = 0xFFFFFFFF
BLOCKS_528 = 3_030_911_576
NOMINAL_BLOCKS_512 = 3_125_627_568
LARGE_DISK_ERROR = (
    "Disk nad 2,2 TB není podporován. Čtyřbajtové pole počtu bloků nestačí "
    "(je potřeba alespoň 33 bitů). Uložení horních bitů u většího modelu "
    "není ověřeno. Nic se nezapsalo."
)

# Record headers and offsets relative to yqnI in the verified 6214 layout.
INQUIRY_HEADER = bytes.fromhex("ff 00 a4 00 00 00 06 32 9f 00")
MODEL_HEADER = bytes.fromhex("c3 02 fc 00 00 c3 00 f6")
AIX_HEADER = bytes.fromhex("c8 00 d8 00 00 c8 00 d4 09")
GEOMETRY_OFFSET = 0x434
INQUIRY_OFFSET = 0x12
AIX_NAME = b"AIX      "
AIX_DESCRIPTOR = AIX_NAME + b"\x00\x00\x00\x08"


def summ_le16(seg):
    # Koho uses complete words. Padding a truncated word could mask corruption.
    if len(seg) % 2:
        raise SystemExit("GETSUMM requires an even number of bytes")
    return sum(word for word, in struct.iter_unpack("<H", seg)) & 0xFFFF


def fix_checksum(data, base, length, cks_off=6):
    """Recompute the checksum so the whole block sums to zero."""
    blk = bytearray(data[base:base + length])
    blk[cks_off:cks_off + 2] = b"\x00\x00"
    s = summ_le16(blk)
    cks = (-s) & 0xFFFF
    blk[cks_off:cks_off + 2] = struct.pack("<H", cks)
    if summ_le16(blk) != 0:
        raise SystemExit("GETSUMM verification failed after patching")
    data[base:base + length] = blk
    return cks


def find_config(data):
    base = data.find(MAGIC)
    if base < 0:
        raise SystemExit("configuration block (magic yqnI) not found")
    if data.find(MAGIC, base + 1) != -1:
        raise SystemExit("multiple yqnI markers, configuration block is ambiguous")
    if base + 8 > len(data):
        raise SystemExit("truncated yqnI header")
    length, cks = struct.unpack_from("<HH", data, base + 4)
    if length <= 8 or length % 2 or base + length > len(data):
        raise SystemExit("invalid or truncated yqnI block (length 0x%04x)" % length)
    if length != CONFIG_LENGTH:
        raise SystemExit("unsupported yqnI layout (length 0x%04x)" % length)
    if not any(data[base + 8:base + length]):
        raise SystemExit("empty yqnI payload")
    return base, length, cks


def verify_koho_format(data, base=None, length=None):
    """Return the block only after checking its bounds and GETSUMM."""
    found_base, found_length, _ = find_config(data)
    if ((base is not None and base != found_base)
            or (length is not None and length != found_length)):
        raise SystemExit("supplied bounds do not match the yqnI block")
    block = data[found_base:found_base + found_length]
    s = summ_le16(block)
    if s != 0:
        raise SystemExit("invalid Koho yqnI GETSUMM (0x%04x), nothing written" % s)
    return found_base, block


def show(data, label):
    base, length, cks = find_config(data)
    s = summ_le16(data[base:base + length])
    inq = bytes(data[base + 0x14:base + 0x14 + 44]).decode("ascii", "replace")
    print("  %-10s magic@0x%06x length=0x%04x cks=0x%04x sum=0x%04x %s"
          % (label, base, length, cks, s, "OK" if s == 0 else "!! NESEDI"))
    print("  %-10s INQUIRY: %r" % ("", inq.strip()))
    return base, length


def patch_blocksize(data, new_bs=512, new_blocks=None, inquiry=False, base=None, length=None):
    """Validate the entire input profile before changing any field."""
    if not isinstance(new_bs, int) or new_bs != 512:
        raise SystemExit("only 528 to 512 B conversion is supported")
    if new_blocks is not None:
        if not isinstance(new_blocks, int) or new_blocks <= 0:
            raise SystemExit("--blocks must be a positive integer")
        if new_blocks > UINT32_MAX:
            raise SystemExit(LARGE_DISK_ERROR)

    base, block = verify_koho_format(data, base, length)

    # Only the AIX name in record 0xc8 precedes an eight-byte descriptor.
    aix = block.find(AIX_DESCRIPTOR)
    if (aix != 0x561 or block.count(AIX_DESCRIPTOR) != 1
            or not block.startswith(AIX_HEADER, 0x558)):
        raise SystemExit("missing, misplaced or ambiguous AIX block descriptor in yqnI")
    idx = aix + len(AIX_NAME)
    old_blocks, old_bs = struct.unpack_from(">II", block, idx + 4)
    if old_bs != 528:
        raise SystemExit("expected 528 B sectors in AIX, found %d" % old_bs)
    if not old_blocks:
        raise SystemExit("empty AIX block count")

    # Always check the full conversion, even if --blocks requests fewer sectors.
    # Floor division preserves complete sectors without rounding up the last 384 B.
    default_blocks = old_blocks * old_bs // new_bs
    if default_blocks > UINT32_MAX:
        raise SystemExit(LARGE_DISK_ERROR)

    # A larger disk's low 32 bits alone can look like a plausible small disk.
    # Require the matching inquiry, model record (0xc3) and original capacity.
    if (not block.startswith(INQUIRY_HEADER, 0x08)
            or not block.startswith(b"IBM-SSG IBM-SSGSSVJ1P6  6214", 0x14)
            or not block.startswith(MODEL_HEADER, 0x388)
            or not block.startswith(b"ST1600FM0013    ", 0x393)
            or old_blocks != BLOCKS_528):
        raise SystemExit("Neověřený model nebo kapacita. Očekáván ST1600FM0013 "
                         f"6214 s {BLOCKS_528} bloky. {LARGE_DISK_ERROR}")
    if new_blocks is None:
        new_blocks = default_blocks
    elif new_blocks not in (default_blocks, NOMINAL_BLOCKS_512):
        raise SystemExit("unsupported --blocks for ST1600FM0013 (expected %d or %d)"
                         % (default_blocks, NOMINAL_BLOCKS_512))

    # The descriptor accounts for one occurrence. Only patch the known 0xc3 field.
    be_528 = struct.pack(">I", 528)
    extra = block.count(be_528) - 1
    if extra != 1 or not block.startswith(be_528, GEOMETRY_OFFSET):
        raise SystemExit("expected one additional BE 528 at yqnI+0x%x, found %d in block"
                         % (GEOMETRY_OFFSET, extra))
    if struct.unpack_from("<H", block, INQUIRY_OFFSET)[0] != 528:
        raise SystemExit("expected 528 B in the inquiry field")

    idx += base
    print("  descriptor found at 0x%06x: %d blocks x %d B = %.2f GB"
          % (idx, old_blocks, old_bs, old_blocks * old_bs / 1e9))
    struct.pack_into(">II", data, idx + 4, new_blocks, new_bs)
    print("  changed to:                  %d blocks x %d B = %.2f GB"
          % (new_blocks, new_bs, new_blocks * new_bs / 1e9))
    struct.pack_into(">I", data, base + GEOMETRY_OFFSET, new_bs)
    print("  geometry 528 -> 512 at 0x%06x (%d additional field)"
          % (base + GEOMETRY_OFFSET, extra))
    if inquiry:
        struct.pack_into("<H", data, base + INQUIRY_OFFSET, new_bs)
        print("  inquiry field 528 -> 512 at 0x%06x" % (base + INQUIRY_OFFSET))
    return idx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("infile", type=Path)
    ap.add_argument("outfile", type=Path)
    ap.add_argument("--mode", choices=("blocksize", "strip"), default="blocksize")
    ap.add_argument("--blocks", type=int, default=None,
                    help="default: 3125627562 (floor of bytes / 512). "
                         "Use 3125627568 for the nominal count in the README.")
    ap.add_argument("--also-inquiry", action="store_true",
                    help="take the inquiry record sector-size field too (base+0x12)")
    a = ap.parse_args()

    if (a.infile.resolve() == a.outfile.resolve()
            or (a.outfile.exists() and a.infile.samefile(a.outfile))):
        raise SystemExit("input and output refer to the same file, nothing written")
    orig = a.infile.read_bytes()
    data = bytearray(orig)
    print("vstup: %s (%d B)" % (a.infile, len(data)))
    base, length = show(data, "puvodni")

    if a.mode == "blocksize":
        print()
        print("  rezim: zmena velikosti sektoru")
        patch_blocksize(data, 512, a.blocks, a.also_inquiry, base, length)
    else:
        raise SystemExit("rezim 'strip' zatim neimplementovan - vyzaduje "
                         "recomputes both the block length and the record index")

    print()
    cks = fix_checksum(data, base, length)
    print("  novy checksum: 0x%04x" % cks)
    show(data, "upraveny")

    if len(data) != len(orig):
        raise SystemExit("unexpected change in file size")
    diff = [i for i in range(len(data)) if data[i] != orig[i]]
    if any(i < base or i >= base + length for i in diff):
        raise SystemExit("unexpected change outside yqnI, nothing written")
    a.outfile.write_bytes(data)
    print()
    print("zapsano: %s" % a.outfile)
    print("bytes changed: %d at offsets %s"
          % (len(diff), ", ".join("0x%06x" % d for d in diff)))


if __name__ == "__main__":
    main()
