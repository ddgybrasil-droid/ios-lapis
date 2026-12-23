"""Prepare the pinned DPD2345 dump for an offline TB520FU integration build."""

import argparse
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request


REV = "956b9e03ccad790c67ed1b330bea5aa83eca49ba"
API = "https://gitlab.com/api/v4/projects/85657550/repository"
INDEX_SHA256 = "cf6f698ffc125da898d50abcbf9abb8d1477826daf66aeedceb9345da081ae98"
PARTS = {"system": "system/build.prop", "product": "etc/build.prop",
         "system_ext": "etc/build.prop"}
CONTEXTS = {"system": "system/etc/selinux/plat_file_contexts",
            "product": "etc/selinux/product_file_contexts",
            "system_ext": "etc/selinux/system_ext_file_contexts"}
MOUNTS = ("apex", "data", "dev", "linkerconfig", "metadata", "mnt", "odm", "proc",
          "product", "storage", "sys", "system_ext", "vendor", "vendor_dlkm", "system_dlkm")


def fetch(url, dest):
    if dest.exists():
        return
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / "download"
        with urllib.request.urlopen(url, timeout=120) as source, path.open("wb") as out:
            for chunk in iter(lambda: source.read(1024**2), b""):
                out.write(chunk)
        path.rename(dest)


def index(folder):
    data = (folder / "all_files.sha1").read_bytes()
    if hashlib.sha256(data).hexdigest() != INDEX_SHA256:
        raise ValueError("wrong DPD2345 inventory")
    return dict(line.rsplit("|", 1) for line in data.decode().splitlines())


def adapt(part, data):
    lines = data.splitlines()
    expected = (f"ro.{part}.build.fingerprint=vivo/DPD2345/DPD2345:16/"
                "BP2A.250605.031.A3/compiler260806220908:user/release-keys")
    if expected.encode() not in lines or f"ro.{part}.build.version.sdk=36".encode() not in lines:
        raise ValueError(f"wrong {part} build")
    if part == "system":
        if (b"ro.vivo.os.build.display.id=OriginOS 6" not in lines
                or lines.count(b"ro.sf.lcd_density=400") != 1):
            raise ValueError("unexpected OriginOS display configuration")
        return b"\n".join(b"ro.sf.lcd_density=340" if line == b"ro.sf.lcd_density=400" else line
                          for line in lines) + b"\n"
    return data


def members(sources, part):
    for source, subtree in sources:
        root = f"DPD2345_82394-{REV}-{REV}-{subtree.replace('/', '-')}"
        with gzip.open(source) as stream, tarfile.open(fileobj=stream, mode="r|", bufsize=1024**2) as src:
            # A subtree cached from the full archive retains the parent export's prefix.
            parent = f"DPD2345_82394-{REV}-{REV}-{part}"
            if src.firstmember and src.firstmember.name.startswith(parent + "/"):
                root = parent
            prefix = f"{root}/{part}/"
            for entry in src:
                if entry.isdir() and entry.name in (root, prefix.rstrip("/")):
                    continue
                if not entry.name.startswith(prefix):
                    raise ValueError(f"wrong archive root: {entry.name}")
                if subtree != part and entry.isdir() and entry.name == prefix + "system":
                    continue
                if not (entry.name == root + "/" + subtree or entry.name.startswith(root + "/" + subtree + "/")):
                    raise ValueError(f"wrong subtree: {entry.name}")
                yield entry.name[len(prefix):], entry, src


def normalize(sources, target, part, inventory, context):
    """Never materialize guest paths or symlinks on the host."""
    remaining = {key: val for key, val in inventory.items() if key.startswith(part + "/")}
    seen = set()
    links = set()
    with tarfile.open(target, "w") as dst:
        dst.copybufsize = 1024**2
        for path, entry, src in members(sources, part):
            pieces = path.split("/")
            if (set(pieces) & {"", ".", ".."} or "\\" in path or path in seen
                    or any("/".join(pieces[:i]) in links for i in range(1, len(pieces)))):
                raise ValueError(f"invalid path: {path}")
            seen.add(path)
            item = tarfile.TarInfo(path)
            item.mtime = entry.mtime
            if entry.isdir():
                item.type, item.mode = tarfile.DIRTYPE, 0o755
                dst.addfile(item)
            elif entry.issym():
                links.add(path)
                item.type, item.mode, item.linkname = tarfile.SYMTYPE, 0o777, entry.linkname
                dst.addfile(item)
            elif entry.isfile():
                key = part + "/" + path
                if key not in remaining or entry.size > 1024**3:
                    raise ValueError(f"unexpected file: {key}")
                data = src.extractfile(entry).read()
                if hashlib.sha1(data, usedforsecurity=False).hexdigest() != remaining.pop(key):
                    raise ValueError(f"inventory mismatch: {key}")
                if path == PARTS[part]:
                    data = adapt(part, data)
                if path == CONTEXTS[part]:
                    context.write_bytes(data)
                item.mode = 0o755 if entry.mode & 0o111 else 0o644
                item.size = len(data)
                dst.addfile(item, io.BytesIO(data))
                del data
            else:
                raise ValueError(f"unexpected type: {path}")
        if remaining or PARTS[part] not in seen or CONTEXTS[part] not in seen:
            raise ValueError(f"incomplete {part}: {len(remaining)} missing, e.g. {list(remaining)[:3]}")
        if part == "system":
            # Git does not preserve empty mount points.
            for path in MOUNTS:
                if path not in seen:
                    item = tarfile.TarInfo(path)
                    item.type, item.mode = tarfile.DIRTYPE, 0o755
                    dst.addfile(item)


def prepare(folder, part):
    base = f"{API}/archive.tar.gz?sha={REV}&path="
    if part == "system":
        # Split at directory boundaries to avoid a single multi-GB GitLab export.
        sources = [(folder / "system-core.tar.gz", part),
                   (folder / "system-app.tar.gz", "system/system/app"),
                   (folder / "system-custom.tar.gz", "system/system/custom")]
        fetch(base + "system&exclude_paths=system/system/app,system/system/custom", sources[0][0])
        for archive, subtree in sources[1:]:
            fetch(base + subtree, archive)
    else:
        sources = [(folder / (part + ".tar.gz"), part)]
        fetch(base + part, sources[0][0])
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        tar = Path(tmp) / (part + ".tar")
        context = Path(tmp) / (part + ".contexts")
        normalize(sources, tar, part, index(folder), context)
        context.replace(folder / context.name)
        tar.replace(folder / tar.name)


def rules(text):
    # The pinned Android context files contain plain rules and regular-file
    # qualifiers only. Exact paths take priority; later regexes override earlier.
    exact, patterns = {}, []
    for line in text.splitlines():
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        if len(fields) not in (2, 3) or (len(fields) == 3 and fields[1] != "--"):
            raise ValueError(f"unsupported context: {line}")
        pattern, label = fields[0], fields[-1]
        if len(fields) == 2 and re.fullmatch(r"[/\w-]+", pattern):
            exact[pattern] = label
        else:
            patterns.append((re.compile(pattern), len(fields) == 3, label))

    def lookup(path, regular):
        if path in exact:
            return exact[path]
        for regex, file_only, label in reversed(patterns):
            if (regular or not file_only) and regex.fullmatch(path):
                return label
        raise ValueError(f"no file context for {path}")
    return lookup


def android_metadata(item, path):
    """Subset of Android 16 libcutils/fs_config.cpp for the three donor mounts."""
    shell, system, logd = 2000, 1000, 1036
    bins = ("/system/bin", "/system_ext/bin", "/product/bin")
    if item.isdir():
        if path in bins or path.startswith(tuple(p + "/" for p in bins)):
            item.mode, item.gid = 0o751, shell
        elif path == "/data":
            item.mode, item.uid, item.gid = 0o771, system, system
        elif path == "/storage":
            item.mode, item.gid = 0o751, 1028
        elif path == "/mnt":
            item.gid = system
        elif path == "/vendor":
            item.gid = shell
        return
    if not item.isfile():
        return
    if path == "/system/bin/logd":
        item.mode, item.uid, item.gid = 0o550, logd, logd
    elif path == "/system/bin/secilc":
        item.mode = 0o700
    elif path == "/system/bin/uncrypt":
        item.mode = 0o750
    elif path in ("/system/bin/run-as", "/system/bin/simpleperf_app_runner"):
        # Don't synthesize capabilities or setuid bits from a Git dump.
        item.mode, item.gid = 0o750, shell
    elif path in ("/system/build.prop", "/system/etc/prop.default",
                  "/system_ext/build.prop", "/product/build.prop"):
        item.mode = 0o600
    elif re.fullmatch(r"/(system|system_ext|product)/etc/fs_config_(files|dirs)", path):
        item.mode = 0o444
    elif path.startswith("/init"):
        item.mode, item.gid = 0o750, shell
    elif path.startswith(tuple(p + "/" for p in bins)):
        item.mode, item.gid = 0o755, shell
    elif re.match(r"/(system|system_ext|product)/(app|priv-app|framework)/", path):
        item.mode = 0o644


def adapt_init(data):
    """Drop only these stale autostarts on the pinned DPD2345 + ROW pair."""
    for block in (
        b"service EncodeService /vendor/bin/EncodeService\n\tclass main\n\tuser root\n",
        b"service remosaic_daemon /system/vendor/bin/remosaic_daemon\n"
        b"    class late_start\n    user camera\n    group camera\n",
        b"service superreolution /system/bin/superreolution\n"
        b"    user system\n    group system sdcard_r\n    class late_start\n",
    ):
        before, found, after = data.partition(block)
        if (not found or block in after or (before and not before.endswith(b"\n"))
                or after.startswith((b" ", b"\t"))):
            raise ValueError("unexpected init.vivo.rc service definitions")
        data = before + after
    return data


def label_tar(folder, part, target):
    # mkfs.erofs --tar does not apply --file-contexts to tar members.
    lookup = rules("\n".join((folder / (p + ".contexts")).read_text(encoding="utf8")
                             for p in PARTS if p in ("system", part)))
    mount = "/" if part == "system" else "/" + part + "/"
    with tarfile.open(folder / (part + ".tar")) as src, tarfile.open(target, "w") as dst:
        dst.copybufsize = 1024**2
        root = tarfile.TarInfo(".")
        root.type, root.mode = tarfile.DIRTYPE, 0o755
        root.pax_headers["SCHILY.xattr.security.selinux"] = lookup(mount.rstrip("/") or "/", False) + "\0"
        dst.addfile(root)
        for item in src:
            android_metadata(item, mount + item.name)
            label = lookup(mount + item.name, item.isfile())
            item.pax_headers["SCHILY.xattr.security.selinux"] = label + "\0"
            if mount + item.name == "/init.vivo.rc":
                data = adapt_init(src.extractfile(item).read())
                item.size = len(data)
                dst.addfile(item, io.BytesIO(data))
            else:
                dst.addfile(item, src.extractfile(item) if item.isfile() else None)


def pack(folder, part):
    # Run with relative paths for Cygwin builds of erofs-utils.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        image = Path(tmp) / (part + ".img")
        labeled = Path(tmp) / "labeled.tar"
        label_tar(folder, part, labeled)
        subprocess.run([Path(shutil.which("mkfs.erofs") or "mkfs.erofs").resolve(),
                        "--tar=f", "--quiet", "-b4096", image.relative_to(folder).as_posix(),
                        labeled.relative_to(folder).as_posix()], cwd=folder, check=True,
                       env={**os.environ, "TMPDIR": "."})
        subprocess.run([Path(shutil.which("fsck.erofs") or "fsck.erofs").resolve(), "--extract",
                        image.relative_to(folder).as_posix()],
                       cwd=folder, check=True)
        image.replace(folder / image.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--part", choices=PARTS)
    parser.add_argument("--phase", choices=("prepare", "pack", "both"), default="both")
    args = parser.parse_args()
    folder = args.folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    selected = [args.part] if args.part else list(PARTS)
    if args.phase != "pack":
        fetch(f"{API}/files/all_files.sha1/raw?ref={REV}", folder / "all_files.sha1")
        for part in selected:
            prepare(folder, part)
    if args.phase != "prepare":
        for part in selected:
            pack(folder, part)
