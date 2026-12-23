"""SDK-only debug build, following ../visual/build.py."""

import argparse
import os
from pathlib import Path
from subprocess import run
import tempfile
import zipfile


def build(tools, android, output):
    def sdk(name, *args):
        if os.name == "nt":
            name += ".bat" if name in ("d8", "apksigner") else ".exe"
        run([tools / name, *args], check=True)

    src = Path(__file__).resolve().parent
    key = Path.home() / ".android" / "lapis-debug.keystore"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        classes = work / "classes"
        classes.mkdir()
        run(["javac", "-encoding", "UTF-8", "--release", "8", "-cp", android,
             "-d", classes, src / "Selector.java", src / "RateTile.java", src / "Peak.java"],
            check=True)
        sdk("d8", "--min-api", "30", "--lib", android, "--output", work,
            *classes.rglob("*.class"))
        apk = work / "raw.apk"
        sdk("aapt2", "link", "-I", android, "--manifest", src / "AndroidManifest.xml",
            "-o", apk)
        with zipfile.ZipFile(apk, "a") as archive:
            archive.write(work / "classes.dex", "classes.dex")
        aligned = work / "aligned.apk"
        sdk("zipalign", "4", apk, aligned)
        if not key.exists():
            key.parent.mkdir(parents=True, exist_ok=True)
            run(["keytool", "-genkeypair", "-alias", "lapisdebug", "-keystore", key,
                 "-storepass", "android", "-keypass", "android", "-keyalg", "RSA",
                 "-validity", "3650", "-dname", "CN=Lapis Debug"], check=True)
        output.parent.mkdir(parents=True, exist_ok=True)
        sdk("apksigner", "sign", "--ks", key, "--ks-key-alias", "lapisdebug",
            "--ks-pass", "pass:android", "--v4-signing-enabled", "false", "--out", output, aligned)
        sdk("apksigner", "verify", "--verbose", output)
        sdk("aapt2", "dump", "badging", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_tools", type=Path)
    parser.add_argument("android_jar", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.build_tools, args.android_jar, args.output)
