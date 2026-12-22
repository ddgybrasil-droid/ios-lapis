import struct
import unittest
from unittest.mock import MagicMock, patch
from zlib import crc32

import inspect_row as row


class StockTests(unittest.TestCase):
    def test_reject_full_or_wrong_range_before_read(self):
        conn = MagicMock()
        reply = conn.getresponse.return_value.__enter__.return_value
        headers = {"ETag": row.ETAG, "Content-Range": f"bytes 0-2/{row.SIZE}"}
        reply.getheader.side_effect = headers.get
        for reply.status in (200, 206):
            with self.assertRaises(ValueError):
                row.fetch(conn, 0, 2)
        reply.read.assert_not_called()
        headers["Content-Range"] = f"bytes 0-1/{row.SIZE}"
        reply.read.return_value = b"a"
        with self.assertRaisesRegex(ValueError, "truncated"):
            row.fetch(conn, 0, 2)
        reply.read.assert_called_once_with(2)

    def test_whitelist_and_cache(self):
        stream = row.RemoteZip(None)
        with patch.object(row, "fetch", side_effect=lambda _, a, b: bytes(b - a)) as fetch:
            with self.assertRaises(ValueError):
                stream.read()
            for pos in (-22, -65557, 45001435, 45007675, 110746520):
                stream.seek(pos, 2 if pos < 0 else 0)
                self.assertEqual(stream.read(10), bytes(10))
            self.assertEqual(fetch.call_count, 3)
            self.assertEqual(stream.total, 75500)
            stream.seek(110749658)
            with self.assertRaises(ValueError):
                stream.read(1)

    def test_gpt_inclusive_bounds_and_crc(self):
        entry = struct.pack("<16s16xQQ8x72s", b"x", 6, 24581, "boot_b".encode("utf-16-le"))
        header = bytearray(92)
        struct.pack_into("<8sII", header, 0, b"EFI PART", 65536, 92)
        struct.pack_into("<QIII", header, 72, 2, 1, 128, crc32(entry))
        struct.pack_into("<I", header, 16, crc32(header))
        data = bytes(4096) + header.ljust(4096, b"\0") + entry
        self.assertEqual(list(row.gpt(data)), [["boot_b", 6, 24581, 100663296, True]])
        with self.assertRaisesRegex(ValueError, "CRC"):
            list(row.gpt(data[:-1] + b"x"))
