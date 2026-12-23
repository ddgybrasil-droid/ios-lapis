import io
from pathlib import Path
import unittest

import compose
import stage


class PortTests(unittest.TestCase):
    def test_raw_only(self):
        for offset, magic, expected in [(1024, b"\xe2\xe1\xf5\xe0", "erofs"),
                                        (1080, b"\x53\xef", "ext4")]:
            raw = (bytes(offset) + magic).ljust(4096, b"\0")
            out = io.BytesIO()
            result = stage.copy_partition(io.BytesIO(raw), out, len(raw))
            self.assertEqual(result["filesystem"], expected)
            self.assertEqual(out.getvalue(), raw)
            for wrong in (4095, 4097):
                with self.assertRaises(ValueError):
                    stage.copy_partition(io.BytesIO(raw), io.BytesIO(), wrong)
        with self.assertRaises(ValueError):
            stage.filesystem(bytes(4096))

    def test_slot_sources(self):
        images = {name: (Path(name), 4096) for name in compose.LENOVO + compose.DONOR}
        images["boot"] = (Path("foreign-boot"), 4096)
        args, sizes = compose.layout(images)
        self.assertEqual(len(sizes), 14)
        self.assertEqual(args.count("--image"), 7)
        self.assertNotIn("foreign-boot", " ".join(args))
        for name in compose.LENOVO + compose.DONOR:
            self.assertIn(f"{name}_a={name}", args)
            self.assertEqual(sizes[name + "_b"], 0)
        images["system"] = (Path("system"), compose.GROUP_LIMIT - 6 * 4096)
        with self.assertRaisesRegex(ValueError, "alignment"):
            compose.layout(images)
