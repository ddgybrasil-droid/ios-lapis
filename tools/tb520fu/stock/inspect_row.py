"""Read the pinned ROW ZIP directory, primary GPTs and LP metadata in RAM."""

import argparse
import hashlib
import http.client
import io
import json
import re
import struct
import sys
import zipfile
from pathlib import Path
from zlib import crc32

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from super_plan import read_sizes


HOST = "mirrors.lolinet.com"
PATH = ("/firmware/lenowow/2024/Yoga_Tab_Plus_2025/TB520FU/"
        "TB520FU_ROW_OPEN_USER_Q00002.0_W_ZUI_17.5.10.096_ST_251127.zip")
SIZE = 12384398474
ETAG = '"6932c06f-2e22aec8a"'
MIB = 1024**2
BOARD = dict(boot=100663296, dtbo=25165824, init_boot=8388608,
             recovery=104857600, vendor_boot=100663296, super=23622320128)


def fetch(conn, start, end):
    span = f"{start}-{end - 1}"
    conn.request("GET", PATH, headers={"Range": "bytes=" + span, "If-Match": ETAG})
    with conn.getresponse() as reply:
        if (reply.status != 206 or reply.getheader("ETag") != ETAG
                or reply.getheader("Content-Range") != f"bytes {span}/{SIZE}"
                or reply.getheader("Content-Encoding", "identity") != "identity"):
            raise ValueError(f"unexpected response for {span}: HTTP {reply.status}")
        data = reply.read(end - start)
        if len(data) != end - start:
            raise ValueError("truncated range")
        return data


class RemoteZip(io.RawIOBase):
    def __init__(self, conn):
        self.conn = conn
        self.pos = self.total = 0
        self.blocks = {}

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        pos = (0, self.pos, SIZE)[whence] + offset
        if not 0 <= pos <= SIZE:
            raise OSError("invalid ZIP offset")
        self.pos = pos
        return pos

    def read(self, n=-1):
        pos = self.pos
        end = SIZE if n < 0 else min(pos + n, SIZE)
        if pos == end:
            return b""
        for start, block in self.blocks.items():
            if start <= pos and end <= start + len(block):
                break
        else:
            # Only these byte spans of this ETag are needed, even for ZIP64.
            for start, stop in ((SIZE - 65557, SIZE), (45001435, 45008240),
                                (110746520, 110749658)):
                if start <= pos and end <= stop:
                    break
            else:
                raise ValueError("read outside pinned metadata ranges")
            block = self.blocks[start] = fetch(self.conn, start, stop)
            self.total += len(block)
        self.pos = end
        return block[pos - start:end - start]


def gpt(data):
    header = bytearray(data[4096:4096 + 92])
    if header[:8] != b"EFI PART" or struct.unpack_from("<I", header, 12)[0] != 92:
        raise ValueError("unexpected GPT header")
    expected, = struct.unpack_from("<I", header, 16)
    header[16:20] = bytes(4)
    lba, count, stride, checksum = struct.unpack_from("<QIII", header, 72)
    table = data[lba * 4096:lba * 4096 + count * stride]
    if (crc32(header) != expected or stride != 128 or len(table) != count * stride
            or crc32(table) != checksum):
        raise ValueError("invalid GPT CRC or dimensions")
    for guid, first, last, raw in struct.iter_unpack("<16s16xQQ8x72s", table):
        if guid != bytes(16):
            name = raw.decode("utf-16-le").rstrip("\0")
            size = (last - first + 1) * 4096
            reference = BOARD.get(re.sub("_[ab]$", "", name))
            yield [name, first, last, size, None if reference is None else size == reference]


def lp(data):
    sizes = read_sizes(io.BytesIO(data))
    header = data[12288:]
    length, = struct.unpack_from("<I", header, 8)
    size, = struct.unpack_from("<I", header, 44)
    tables = header[length:length + size]

    def rows(index, fmt):
        offset, count, stride = struct.unpack_from("<III", header, 80 + 12 * index)
        if stride != struct.calcsize(fmt) or offset + count * stride > size:
            raise ValueError("bad LP table")
        return struct.iter_unpack(fmt, tables[offset:offset + count * stride])

    groups = [[name.rstrip(b"\0").decode(), limit]
              for name, limit in rows(2, "<36s4xQ")]
    devices = [[name.rstrip(b"\0").decode(), capacity, align]
               for align, capacity, name in rows(3, "<8xI4xQ36s4x")]
    parts = []
    for raw, group in rows(0, "<36s12xI"):
        name = raw.rstrip(b"\0").decode()
        if group >= len(groups):
            raise ValueError("unknown LP group")
        parts.append([name, groups[group][0], sizes[name]])
    expected = "odm product system system_dlkm system_ext vendor vendor_dlkm".split()
    matches = len(devices) == 1 and devices[0][:2] == ["super", BOARD["super"]]
    for suffix in ("_a", "_b"):
        group = "qti_dynamic_partitions" + suffix
        members = sorted(name for name, owner, _ in parts if owner == group)
        matches &= (dict(groups).get(group) == BOARD["super"] - 4 * MIB
                    and members == sorted(name + suffix for name in expected))
    return dict(groups=groups, devices=devices, partitions=parts,
                total=sum(sizes.values()), board_match=matches)


def inspect(stream, pattern):
    with zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
        print(json.dumps({"count": len(entries), "directory_offset": archive.start_dir}))
        for entry in entries:
            if re.search(pattern, entry.filename, re.I):
                print(json.dumps([entry.filename, entry.header_offset, entry.compress_size,
                                  entry.file_size, f"{entry.CRC:08x}"]))
        folder = PATH.rsplit("/", 1)[1][:-4] + "/image/"
        for name in [f"gpt_main{i}.bin" for i in range(6)] + ["super_1.img"]:
            info = archive.getinfo(folder + name)
            if info.file_size > MIB or info.compress_type not in (0, 8):
                raise ValueError("unexpected metadata entry")
            data = archive.read(info)
            print(name, hashlib.sha256(data).hexdigest())
            print(json.dumps(lp(data) if name == "super_1.img" else list(gpt(data))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", default=r"super.*img$|gpt_main", help="filename regex")
    args = parser.parse_args()
    connection = http.client.HTTPSConnection(HOST, timeout=45)
    stream = RemoteZip(connection)
    try:
        inspect(stream, args.list)
    finally:
        connection.close()
        print(json.dumps({"ranges": len(stream.blocks), "bytes": stream.total}))
