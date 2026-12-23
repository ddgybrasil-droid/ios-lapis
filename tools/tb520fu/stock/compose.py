"""Assemble an offline, unsigned TB520FU super candidate using AOSP lpmake."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

from inspect_row import BOARD, MIB
from stage import EXPECTED, filesystem
from super_plan import DONOR, GROUP_LIMIT, LENOVO, read_layout


def inputs(hardware, donor):
    images = {}
    for name in LENOVO + DONOR:
        folder = hardware if name in LENOVO else donor
        path = folder / (name + ".img")
        size = path.stat().st_size
        if not path.is_file() or path.is_symlink() or not size or size % 4096:
            raise ValueError(f"{path}: expected a regular, block-aligned image")
        with path.open("rb") as stream:
            filesystem(stream.read(4096))
            if name in LENOVO:
                stream.seek(0)
                if hashlib.file_digest(stream, "sha256").hexdigest() != EXPECTED[name]:
                    raise ValueError(f"{name}: wrong hardware base")
        images[name] = (path, size)
    return images


def layout(images):
    # Primary + backup geometry and three pairs of 64 KiB LP metadata slots.
    cursor = 3 * 4096 + 6 * 65536
    args = ["--device", f"super:{BOARD['super']}:{MIB}:0", "--metadata-size", "65536",
            "--metadata-slots", "3", "--virtual-ab", "--block-size", "4096"]
    sizes = {}
    for suffix in ("_a", "_b"):
        group = "qti_dynamic_partitions" + suffix
        args += ["--group", f"{group}:{GROUP_LIMIT}"]
        for name in sorted(LENOVO + DONOR):
            path, size = images[name]
            key = name + suffix
            size = size if suffix == "_a" else 0
            sizes[key] = size
            args += ["--partition", f"{key}:readonly:{size}:{group}"]
            if size:
                cursor = (cursor + MIB - 1) // MIB * MIB + size
                args += ["--image", f"{key}={path}"]
    if cursor > BOARD["super"] or sum(sizes.values()) > GROUP_LIMIT:
        raise ValueError("images exceed TB520FU partition budget after alignment")
    return args, sizes


def compare_contents(stream, images, extents):
    """Check the actual bytes, not just the advertised logical lengths."""
    for name, (path, size) in images.items():
        with path.open("rb") as original:
            for sectors, kind, sector, device in extents[name + "_a"]:
                if kind != 0 or device != 0:
                    raise ValueError("expected a single-device linear mapping")
                stream.seek(sector * 512)
                left = sectors * 512
                while left:
                    count = min(left, 4 * MIB)
                    data = stream.read(count)
                    if len(data) != count or data != original.read(count):
                        raise ValueError(f"{name}: payload mismatch")
                    left -= count
            if original.tell() != size or original.read(1):
                raise ValueError(f"{name}: incomplete mapping")


def compose(hardware, donor, output):
    if output.exists():
        raise FileExistsError(output)
    images = inputs(hardware, donor)
    args, sizes = layout(images)
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        candidate = Path(folder) / "super.img"
        subprocess.run(["lpmake", *args, "--output", candidate], check=True)
        if candidate.stat().st_size != BOARD["super"]:
            raise ValueError("unexpected output size")
        with candidate.open("rb") as stream:
            extents = read_layout(stream)
            if {k: sum(row[0] for row in rows) * 512 for k, rows in extents.items()} != sizes:
                raise ValueError("invalid partition sizes")
            for slot in (1, 2):
                if read_layout(stream, slot) != extents:
                    raise ValueError(f"invalid partition layout in slot {slot}")
            compare_contents(stream, images, extents)
        candidate.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hardware", type=Path)
    parser.add_argument("donor", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    compose(args.hardware, args.donor, args.output)
