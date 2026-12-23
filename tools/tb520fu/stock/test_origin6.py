import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest

import compose
import origin6


class OriginTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.props = (b"ro.system.build.fingerprint=vivo/DPD2345/DPD2345:16/"
                      b"BP2A.250605.031.A3/compiler260806220908:user/release-keys\n"
                      b"ro.system.build.version.sdk=36\nro.vivo.os.build.display.id=OriginOS 6\n"
                      b"ro.sf.lcd_density=400\n")

    def test_reject_mixed_build(self):
        for field in (b"sdk=36", b"DPD2345", b"OriginOS 6", b"density=400"):
            with self.assertRaises(ValueError):
                origin6.adapt("system", self.props.replace(field, b"unknown"))

    def prepare(self, extra=None, missing=False):
        archive = self.folder / "input.tar.gz"
        regular = {origin6.PARTS["system"]: self.props,
                   origin6.CONTEXTS["system"]: b"/.* u:object_r:rootfs:s0\n"
                   b"/system/build\\.prop -- u:object_r:system_file:s0\n"}
        if extra:
            regular[extra] = b"test"
        root = f"DPD2345_82394-{origin6.REV}-{origin6.REV}-system/system/"
        with tarfile.open(archive, "w:gz") as tar:
            link = tarfile.TarInfo(root + "bin")
            link.type = tarfile.SYMTYPE
            link.linkname = "/system/bin"
            tar.addfile(link)
            for path, data in regular.items():
                item = tarfile.TarInfo(root + path)
                item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
        inventory = {"system/" + k: hashlib.sha1(v, usedforsecurity=False).hexdigest()
                     for k, v in regular.items()}
        if missing:
            inventory["system/system/absent"] = "0" * 40
        origin6.normalize([(archive, "system")], self.folder / "system.tar", "system",
                          inventory, self.folder / "system.contexts")

    def test_preserve_link_and_apply_density_and_labels(self):
        self.prepare()
        target = self.folder / "labeled.tar"
        origin6.label_tar(self.folder, "system", target)
        with tarfile.open(target) as tar:
            self.assertEqual(tar.getmember("bin").linkname, "/system/bin")
            self.assertTrue(tar.getmember("vendor").isdir())
            prop = tar.getmember("system/build.prop")
            self.assertEqual(prop.mode, 0o600)
            self.assertEqual(tar.getmember("data").uid, 1000)
            self.assertEqual(prop.pax_headers["SCHILY.xattr.security.selinux"],
                             "u:object_r:system_file:s0\0")
            self.assertEqual(tar.extractfile(prop).read(), self.props.replace(b"400", b"340"))

    def test_display_is_nonprivileged_and_product_only(self):
        self.prepare()
        target = self.folder / "product-labeled.tar"
        (self.folder / "product.contexts").write_text("/product(/.*)? u:object_r:system_file:s0\n")
        with self.assertRaisesRegex(ValueError, "product only"):
            origin6.label_tar(self.folder, "system", target, b"apk")
        for path in ("wrong", "app", origin6.DISPLAY_DIR):
            with tarfile.open(self.folder / "product.tar", "w") as tar:
                item = tarfile.TarInfo(path)
                item.type = tarfile.DIRTYPE
                tar.addfile(item)
            if path != "app":
                with self.assertRaisesRegex(ValueError, "already present|missing product"):
                    origin6.label_tar(self.folder, "product", target, b"apk")
                continue
            origin6.label_tar(self.folder, "product", target, b"apk")
            with tarfile.open(target) as tar:
                apk = tar.getmember("app/LapisDisplay/LapisDisplay.apk")
                self.assertEqual(apk.mode, 0o644)
                self.assertEqual(apk.pax_headers["SCHILY.xattr.security.selinux"],
                                 "u:object_r:system_file:s0\0")
                self.assertEqual(tar.extractfile(apk).read(), b"apk")

    def test_remove_only_known_missing_autostarts(self):
        keep = b"service other /system/bin/other\n    class main\n"
        data = (b"service EncodeService /vendor/bin/EncodeService\n\tclass main\n\tuser root\n"
                b"service remosaic_daemon /system/vendor/bin/remosaic_daemon\n"
                b"    class late_start\n    user camera\n    group camera\n"
                b"service superreolution /system/bin/superreolution\n"
                b"    user system\n    group system sdcard_r\n    class late_start\n")
        self.assertEqual(origin6.adapt_init(data + keep), keep)
        for invalid in (data + data, data + b"    disabled\n", keep):
            with self.assertRaises(ValueError):
                origin6.adapt_init(invalid)

    def test_android_metadata(self):
        for path, kind, expected in (
            ("/system/bin", tarfile.DIRTYPE, (0o751, 0, 2000)),
            ("/system/bin/logd", tarfile.REGTYPE, (0o550, 1036, 1036)),
            ("/system/bin/secilc", tarfile.REGTYPE, (0o700, 0, 0)),
            ("/system/bin/run-as", tarfile.REGTYPE, (0o750, 0, 2000)),
            ("/system_ext/bin/tool", tarfile.REGTYPE, (0o755, 0, 2000)),
            ("/product/app/test/test.apk", tarfile.REGTYPE, (0o644, 0, 0)),
            ("/system/bin/link", tarfile.SYMTYPE, (0o777, 0, 0)),
        ):
            item = tarfile.TarInfo(path)
            item.mode, item.type = 0o777, kind
            origin6.android_metadata(item, path)
            self.assertEqual((item.mode, item.uid, item.gid), expected, path)
            self.assertFalse(item.pax_headers)

    def test_reject_partial_or_unsafe_archive(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            self.prepare(missing=True)
        for path in ("../escape", "bin/subfile"):
            with self.assertRaisesRegex(ValueError, "invalid path"):
                self.prepare(path)

    def test_subtree_accepts_original_and_split_export_prefixes(self):
        archive = self.folder / "app.tar.gz"
        for suffix in ("system", "system-system-app"):
            root = f"DPD2345_82394-{origin6.REV}-{origin6.REV}-{suffix}/system/system/"
            with tarfile.open(archive, "w:gz") as tar:
                tar.addfile(tarfile.TarInfo(root + "app/example.apk"))
                tar.addfile(tarfile.TarInfo(root + "bin/example"))
            entries = origin6.members([(archive, "system/system/app")], "system")
            self.assertEqual(next(entries)[0], "system/app/example.apk")
            with self.assertRaisesRegex(ValueError, "wrong subtree"):
                next(entries)

    def test_round_trip_extent_order_and_damage(self):
        original = self.folder / "product.img"
        original.write_bytes(b"a" * 512 + b"b" * 512)
        images = {"product": (original, 1024)}
        extents = {"product_a": [(1, 0, 2, 0), (1, 0, 0, 0)]}
        data = b"b" * 512 + bytes(512) + b"a" * 512
        compose.compare_contents(io.BytesIO(data), images, extents)
        with self.assertRaisesRegex(ValueError, "payload mismatch"):
            compose.compare_contents(io.BytesIO(data[:-1]), images, extents)
