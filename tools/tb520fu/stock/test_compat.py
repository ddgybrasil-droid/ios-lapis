import unittest
from pathlib import Path
from unittest.mock import patch

import compat


class Fixture:
    def __init__(self):
        self.data = {
            ("vendor", "vintf/manifest_pineapple.xml"):
                '<manifest target-level="8"><sepolicy><version>34.0</version></sepolicy></manifest>',
            ("system", "vintf/compatibility_matrix.8.xml"):
                '<compatibility-matrix type="framework" level="8"/>',
            ("system", "vintf/compatibility_matrix.device.xml"):
                '<matrix><sepolicy><sepolicy-version>34.0</sepolicy-version></sepolicy></matrix>',
            ("vendor", "selinux/plat_sepolicy_vers.txt"): "34.0\n",
            ("vendor", "selinux/plat_pub_versioned.cil"): "(typeattribute foo-bar_34_0)",
            ("vendor", "selinux/vendor_sepolicy.cil"): """
                ; (allow ignored_34_0 file (file (read)))
                (typeattribute local_34_0)
                (allow local_34_0 foo-bar_34_0 (file (read)))
                (typeattributeset domain (other_34_0))
                (genfscon proc "ignored_34_0" (u object_r t ((s0) (s0))))
            """,
            ("system", "selinux/plat_sepolicy.cil"): "(type foo)",
            ("system_ext", "selinux/system_ext_sepolicy.cil"): "(typeattribute other_34_0)",
            ("product", "selinux/product_sepolicy.cil"): "(type bar)",
            ("system", "selinux/mapping/34.0.cil"): "(typeattributeset foo-bar_34_0 (foo))",
            ("system_ext", "selinux/mapping/34.0.cil"): "",
            ("product", "selinux/mapping/34.0.cil"): "(typeattributeset other_34_0 (bar))",
        }

    def read(self, part, path):
        return self.data[part, path]

    def files(self, part, path):
        return {p.split("/")[-1] for image, p in self.data if image == part and p.startswith(path + "/")}


class CompatTest(unittest.TestCase):
    def test_combined_policy(self):
        report = compat.diagnose(Fixture())
        self.assertEqual(report["issues"], [])
        self.assertEqual(report["external_versioned_refs"], 2)
        self.assertEqual(report["declared_only_by_vendor_public"], 1)

    def test_assignment_is_not_declaration(self):
        images = Fixture()
        images.data["vendor", "selinux/plat_pub_versioned.cil"] = ""
        self.assertEqual(compat.diagnose(images)["missing_declarations"], ["foo-bar_34_0"])

    def test_missing_mapping_and_optional_compat(self):
        images = Fixture()
        del images.data["system", "selinux/mapping/34.0.cil"]
        report = compat.diagnose(images)
        self.assertEqual(report["unassigned_in_vendor_allow"], ["foo-bar_34_0"])
        self.assertIn("Missing system mapping 34.0.cil", report["issues"])
        images.data["system", "selinux/mapping/34.0.compat.cil"] = "(typeattributeset foo-bar_34_0 (foo))"
        self.assertFalse(compat.diagnose(images)["without_explicit_typeattributeset"])

    def test_wrong_matrix_and_policy_version(self):
        images = Fixture()
        images.data["system", "vintf/compatibility_matrix.8.xml"] = '<matrix level="7"/>'
        images.data["system", "vintf/compatibility_matrix.device.xml"] = "<matrix/>"
        self.assertEqual(len(compat.diagnose(images)["issues"]), 2)

    @patch("compat.subprocess.run")
    def test_dump_paths(self, run):
        images = compat.Images(Path("root"), "dump.erofs")
        run.return_value.stdout = "NID TYPE FILENAME\n 2 2 .\n 3 1 34.0.cil\n"
        self.assertEqual(images.files("system", "selinux/mapping"), {"34.0.cil"})
        self.assertEqual(run.call_args.args[0][1:3], ["--ls", "--path=/system/etc/selinux/mapping"])
        images.read("vendor", "selinux/vendor_sepolicy.cil")
        self.assertEqual(run.call_args.args[0][1:], [
            "--cat", "--path=/etc/selinux/vendor_sepolicy.cil", Path("root/verified-row/vendor.img")
        ])


if __name__ == "__main__":
    unittest.main()
