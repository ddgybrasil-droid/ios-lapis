"""Read-only TB520FU pineapple / OriginOS 6 compatibility screening."""

import argparse
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path


class Images:
    def __init__(self, directory, dump):
        self.directory = directory
        self.dump = dump

    def read(self, part, path, mode="--cat"):
        root = "/system" if part == "system" else ""
        image = self.directory / ("verified-row" if part == "vendor" else "") / f"{part}.img"
        result = subprocess.run(
            [self.dump, mode, f"--path={root}/etc/{path}", image],
            stdout=subprocess.PIPE, check=True, encoding="utf-8",
        )
        return result.stdout

    def files(self, part, path):
        listing = self.read(part, path, "--ls")
        if "FILENAME" not in listing:
            raise ValueError(f"Unrecognized directory listing: {part}/{path}")
        return set(re.findall(r"(?m)^[ \t]*\d+[ \t]+1[ \t]+(\S+)", listing))


def symbols(text):
    # Generated flat CIL. Keep hyphens in identifiers; sets are not declarations.
    code = re.sub(r'"(?:\\.|[^"\\])*"|;[^\n]*', " ", text)
    decl = re.compile(r"\(\s*(?:type|typeattribute|typealias)\s+([^\s()]+)\s*\)")
    declared = set(decl.findall(code))
    references = set(re.findall(r"[^\s()]+", decl.sub(" ", code)))
    sets = set(re.findall(r"\(\s*typeattributeset\s+([^\s()]+)", code))
    allow = {name for pair in re.findall(r"\(\s*allow\s+([^\s()]+)\s+([^\s()]+)", code)
             for name in pair}
    return declared, references, sets, allow


def diagnose(images):
    issues = []
    manifest = ET.fromstring(images.read("vendor", "vintf/manifest_pineapple.xml"))
    level = manifest.get("target-level", "")
    version = images.read("vendor", "selinux/plat_sepolicy_vers.txt").strip()
    if not re.fullmatch(r"\d+", level) or not re.fullmatch(r"\d+(?:\.\d+)?", version):
        raise ValueError("Invalid vendor target-level or policy version")
    matrix = f"compatibility_matrix.{level}.xml"
    if matrix not in images.files("system", "vintf"):
        issues.append(f"Missing {matrix}")
    else:
        fcm = ET.fromstring(images.read("system", f"vintf/{matrix}"))
        if fcm.get("type") != "framework" or fcm.get("level") != level:
            issues.append(f"Wrong framework type or level in {matrix}")
    device = ET.fromstring(images.read("system", "vintf/compatibility_matrix.device.xml"))
    if version != manifest.findtext("sepolicy/version"):
        issues.append("Vendor manifest and plat_sepolicy_vers.txt disagree")
    if version not in [v.text for v in device.findall("sepolicy/sepolicy-version")]:
        issues.append(f"No exact {version} entry in framework device matrix")

    platform = set()
    assignments = set()
    mappings = {}
    for part in ("system", "system_ext", "product"):
        prefix = "plat" if part == "system" else part
        names = images.files(part, "selinux/mapping")
        mappings[part] = [name for name in (f"{version}.cil", f"{version}.compat.cil")
                          if name in names]
        if f"{version}.cil" not in names:
            issues.append(f"Missing {part} mapping {version}.cil")
        paths = [f"{prefix}_sepolicy.cil"] + [f"mapping/{n}" for n in mappings[part]]
        for path in paths:
            declared, _, sets, _ = symbols(images.read(part, f"selinux/{path}"))
            platform.update(declared)
            assignments.update(sets)

    local, refs, local_sets, allow = symbols(images.read("vendor", "selinux/vendor_sepolicy.cil"))
    public, _, public_sets, _ = symbols(images.read("vendor", "selinux/plat_pub_versioned.cil"))
    suffix = "_" + version.replace(".", "_")
    external = {name for name in refs - local if name.endswith(suffix)}
    if not external:
        raise ValueError("No external versioned references detected in vendor policy")
    gaps = external - platform - public
    unassigned = external - assignments - public_sets - local_sets
    if gaps:
        issues.append(f"{len(gaps)} vendor references lack declarations")
    if unassigned:
        issues.append(f"{len(unassigned)} references have no explicit typeattributeset")
    return {
        "target_fcm": level, "policy_version": version, "mappings": mappings,
        "external_versioned_refs": len(external),
        "declared_by_framework": len(external & platform),
        "declared_only_by_vendor_public": len((external - platform) & public),
        "missing_declarations": sorted(gaps),
        "without_explicit_typeattributeset": sorted(unassigned),
        "unassigned_in_vendor_allow": sorted(unassigned & allow),
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--dump", default="dump.erofs")
    args = parser.parse_args()
    report = diagnose(Images(args.directory, args.dump))
    print(json.dumps(report, indent=2))
    return int(bool(report["issues"]))


if __name__ == "__main__":
    raise SystemExit(main())
