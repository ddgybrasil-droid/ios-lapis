"""Build a local debug APK using the Android SDK and JDK (no Gradle)."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile


def run(*args):
    subprocess.run(args, check=True)


def build(tools, android, output, key):
    def tool(name):
        if os.name == "nt":
            name += ".bat" if name in ("d8", "apksigner") else ".exe"
        return tools / name

    src = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        classes = work / "classes"
        classes.mkdir()
        run("javac", "-encoding", "UTF-8", "--release", "8", "-cp", android,
            "-d", classes, src / "Lab.java", src / "Benchmark.java")
        run(tool("d8"), "--min-api", "30", "--lib", android, "--output", work,
            *classes.rglob("*.class"))
        apk = work / "raw.apk"
        run(tool("aapt2"), "link", "-I", android, "--manifest", src / "AndroidManifest.xml",
            "-A", src / "assets", "-o", apk)
        with zipfile.ZipFile(apk, "a") as archive:
            archive.write(work / "classes.dex", "classes.dex")
        aligned = work / "aligned.apk"
        run(tool("zipalign"), "4", apk, aligned)
        if not key.exists():
            key.parent.mkdir(parents=True, exist_ok=True)
            run("keytool", "-genkeypair", "-alias", "lapisdebug", "-keystore", key,
                "-storepass", "android", "-keypass", "android", "-keyalg", "RSA",
                "-validity", "3650", "-dname", "CN=Lapis Debug")
        output.parent.mkdir(parents=True, exist_ok=True)
        run(tool("apksigner"), "sign", "--ks", key, "--ks-key-alias", "lapisdebug",
            "--ks-pass", "pass:android", "--v4-signing-enabled", "false", "--out", output, aligned)
        run(tool("apksigner"), "verify", "--verbose", output)
        run(tool("aapt2"), "dump", "badging", output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build_tools", type=Path)
    parser.add_argument("android_jar", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.build_tools, args.android_jar, args.output,
          Path.home() / ".android" / "lapis-debug.keystore")
