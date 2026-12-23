"""Stage Lenovo hardware partitions for an offline Android port, never flash."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import zipfile

from inspect_row import MIB, PATH, lp
from super_plan import LENOVO, GROUP_LIMIT


FOLDER = PATH.rsplit("/", 1)[1][:-4] + "/image/"
LP_HASH = "c78148eeee42434154b38281f4fdcb5b8241cfcaebc1c8eff14ccb503bed6f76"
PARTS = {"odm": 2, "system_dlkm": 5, "vendor": 7, "vendor_dlkm": 8}
EXPECTED = {
    "vendor": "83d3f14d8a8c855069531340bc0687c4d9a10699debaa75b32bdca44fbd8e172",
    "odm": "21685bf9527bf42f306a78097633247f289dfecf7f2f983dc9e6c5eab003a063",
    "system_dlkm": "da3856ffdb7abbd49d6d4224c1b6c3a36f91870941144a9618130afc8896f43d",
    "vendor_dlkm": "df2afbb1b00d64942e319f418e3c68963b51d31078b7ce8b9f56bd2c7e12ff27",
}


def filesystem(header):
    if header[1024:1028] == b"\xe2\xe1\xf5\xe0":
        return "erofs"
    if header[1080:1082] == b"\x53\xef":
        return "ext4"
    raise ValueError("expected raw EROFS or ext image")


def copy_partition(src, dst, size):
    digest = sha256()
    written = 0
    for chunk in iter(lambda: src.read(MIB), b""):
        if written == 0:
            kind = filesystem(chunk)
        written += len(chunk)
        if written > size:
            raise ValueError("partition larger than LP extent")
        digest.update(chunk)
        dst.write(chunk)
    if not written or written != size:
        raise ValueError("truncated partition")
    return {"bytes": written, "filesystem": kind, "sha256": digest.hexdigest()}


def stage(archive, output):
    if output.exists():
        raise FileExistsError(output)
    metadata = archive.getinfo(FOLDER + "super_1.img")
    if metadata.file_size != 405504:
        raise ValueError("unexpected super metadata length")
    raw = archive.read(metadata)
    if sha256(raw).hexdigest() != LP_HASH:
        raise ValueError("wrong TB520FU ROW layout")
    layout = lp(raw)
    if not layout["board_match"]:
        raise ValueError("board mismatch")
    sizes = {name: size for name, _, size in layout["partitions"]}
    records = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "hardware"
        folder.mkdir()
        for name in LENOVO:
            entry = archive.getinfo(FOLDER + f"super_{PARTS[name]}.img")
            if entry.file_size != sizes[name + "_a"]:
                raise ValueError(f"{name}: ZIP/LP size mismatch")
            with archive.open(entry) as src, (folder / (name + ".img")).open("xb") as dst:
                records[name] = copy_partition(src, dst, entry.file_size)
            if records[name]["sha256"] != EXPECTED[name]:
                raise ValueError(f"{name}: unexpected ROW image digest")
        report = {"source": PATH, "partitions": records,
                  "donor_limit_bytes": GROUP_LIMIT - sum(r["bytes"] for r in records.values())}
        (folder / "hardware.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        folder.rename(output)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("row_zip", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with zipfile.ZipFile(args.row_zip) as package:
        print(json.dumps(stage(package, args.output), indent=2))
