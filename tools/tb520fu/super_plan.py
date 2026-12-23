"""Read primary Android LP metadata only; never extract or flash images."""

import argparse
import hashlib
import json
import struct
from pathlib import Path


# lenovo-sm8650/android_device_lenovo_sm8650-common, seventeen, BoardConfigCommon.mk
GROUP_LIMIT = 23622320128 - 4194304
DONOR = ("system", "system_ext", "product")
LENOVO = ("vendor", "odm", "system_dlkm", "vendor_dlkm")


def read_at(stream, offset, size):
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise ValueError(f"need at least {offset + size} bytes of raw super.img")
    return data


def check_digest(data, offset, label):
    checksum = data[offset:offset + 32]
    cleared = data[:offset] + bytes(32) + data[offset + 32:]
    if hashlib.sha256(cleared).digest() != checksum:
        raise ValueError(f"invalid {label} checksum")


def read_layout(stream, slot=0):
    """Read a raw super image or its prefix (liblp metadata format v10)."""
    if read_at(stream, 0, 4) == b"\x3a\xff\x26\xed":
        raise ValueError("Android sparse image: convert with simg2img first")
    geometry = read_at(stream, 4096, 52)
    if struct.unpack_from("<II", geometry) != (0x616C4467, 52):
        raise ValueError("expected raw Android super geometry")
    check_digest(geometry, 8, "geometry")
    maximum, slots, block = struct.unpack_from("<III", geometry, 40)
    if not (0 <= slot < slots and 128 <= maximum <= 16 * 1024**2
            and maximum % 512 == 0 and block >= 512 and block % 512 == 0):
        raise ValueError("unsupported metadata slot or geometry")
    start = 12288 + slot * maximum
    magic, major, minor, length = struct.unpack("<IHHI", read_at(stream, start, 12))
    if (magic != 0x414C5030 or major != 10 or minor > 2
            or length != (256 if minor == 2 else 128)):
        raise ValueError("unsupported LP header")
    header = read_at(stream, start, length)
    check_digest(header, 12, "header")
    size, = struct.unpack_from("<I", header, 44)
    if length + size > maximum:
        raise ValueError("LP tables exceed metadata slot")
    tables = read_at(stream, start + length, size)
    if hashlib.sha256(tables).digest() != header[48:80]:
        raise ValueError("invalid tables checksum")

    def table(index, fmt):
        offset, count, stride = struct.unpack_from("<III", header, 80 + index * 12)
        if stride != struct.calcsize(fmt) or offset + count * stride > size:
            raise ValueError("invalid LP table boundaries")
        return struct.iter_unpack(fmt, tables[offset:offset + count * stride])

    partitions = table(0, "<36sIIII")
    extents = list(table(1, "<QIQI"))
    layout = {}
    used = set()
    for raw_name, _, first, count, _ in partitions:
        name = raw_name.split(b"\0", 1)[0].decode("ascii")
        if not name or name in layout or first + count > len(extents):
            raise ValueError("invalid partition name or extent range")
        layout[name] = []
        for i in range(first, first + count):
            sectors, kind, _, _ = extents[i]
            if i in used or kind not in (0, 1) or not sectors:
                raise ValueError("invalid or reused extent")
            used.add(i)
            layout[name].append(extents[i])
    return layout


def read_sizes(stream, slot=0):
    return {name: sum(row[0] for row in rows) * 512
            for name, rows in read_layout(stream, slot).items()}


def select(sizes, names, suffix):
    result = {}
    for name in names:
        key = name + suffix
        if not sizes.get(key):
            raise ValueError(f"missing or empty {key}; check slot and partition list: {sorted(sizes)}")
        result[key] = sizes[key]
    return result


def plan(donor, target=None):
    required = sum(donor.values())
    result = {"donor_bytes": donor, "group_limit_bytes": GROUP_LIMIT,
              "available_for_lenovo_bytes": GROUP_LIMIT - required}
    if target is not None:
        result["lenovo_bytes"] = target
        result["remaining_bytes"] = GROUP_LIMIT - required - sum(target.values())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for role in ("donor", "lenovo"):
        parser.add_argument("--" + role, type=Path, required=role == "donor")
        parser.add_argument(f"--{role}-suffix", choices=["_a", "_b", "none"], default="_a")
        parser.add_argument(f"--{role}-slot", type=int, default=0, help="LP metadata slot index")
    args = parser.parse_args()

    def load(role, names):
        suffix = getattr(args, role + "_suffix")
        with getattr(args, role).open("rb") as stream:
            sizes = read_sizes(stream, getattr(args, role + "_slot"))
        return select(sizes, names, "" if suffix == "none" else suffix)

    try:
        report = plan(load("donor", DONOR), load("lenovo", LENOVO) if args.lenovo else None)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(report, indent=2))
    return int(report.get("remaining_bytes", report["available_for_lenovo_bytes"]) < 0)


if __name__ == "__main__":
    raise SystemExit(main())
