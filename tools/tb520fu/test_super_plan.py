import hashlib
import io
import struct
import unittest

from super_plan import DONOR, GROUP_LIMIT, LENOVO, plan, read_sizes, select


def prefix(minor=2, first=0):
    geometry = bytearray(struct.pack("<II32xIII", 0x616C4467, 52, 65536, 2, 4096))
    geometry[8:40] = hashlib.sha256(geometry).digest()
    parts = struct.pack("<36sIIII", b"system_a", 1, first, 2, 0)
    parts += struct.pack("<36sIIII", b"system_b", 1, 2, 0, 0)
    tables = parts + struct.pack("<QIQI", 32, 0, 2048, 0) + struct.pack("<QIQI", 8, 1, 0, 0)
    header = bytearray(256 if minor == 2 else 128)
    struct.pack_into("<IHHI", header, 0, 0x414C5030, 10, minor, len(header))
    struct.pack_into("<I32s", header, 44, len(tables), hashlib.sha256(tables).digest())
    struct.pack_into("<6I", header, 80, 0, 2, 52, len(parts), 2, 24)
    header[12:44] = hashlib.sha256(header).digest()
    return bytes(4096) + geometry.ljust(8192, b"\0") + header + tables


class SuperPlanTests(unittest.TestCase):
    def test_partial_image_and_multiple_extents(self):
        for minor in (0, 1, 2):
            sizes = read_sizes(io.BytesIO(prefix(minor)))
            self.assertEqual(sizes, {"system_a": 20480, "system_b": 0})
            with self.assertRaisesRegex(ValueError, "empty system_b"):
                select(sizes, ["system"], "_b")

    def test_damaged_metadata(self):
        for index in (4104, 12300, -1):
            data = bytearray(prefix())
            data[index] ^= 1
            with self.assertRaisesRegex(ValueError, "checksum"):
                read_sizes(io.BytesIO(data))

    def test_reject_invalid_input(self):
        for data in (b"\x3a\xff\x26\xed", prefix()[:-1], prefix(first=1)):
            with self.assertRaises(ValueError):
                read_sizes(io.BytesIO(data))
        with self.assertRaises(ValueError):
            read_sizes(io.BytesIO(prefix()), 2)

    def test_separate_origins_and_capacity(self):
        donor = select({**dict.fromkeys(DONOR, 4096), "vendor": 99}, DONOR, "")
        target = select({**dict.fromkeys(LENOVO, 8192), "system": 99}, LENOVO, "")
        self.assertNotIn("remaining_bytes", plan(donor))
        self.assertEqual(plan(donor, target)["remaining_bytes"], GROUP_LIMIT - 45056)
        donor["system"] = GROUP_LIMIT
        self.assertLess(plan(donor, target)["remaining_bytes"], 0)
