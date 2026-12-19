"""Builds the installer bundles in dist/ (run on any computer with internet and Python 3.9+; users never need to).

    python tools/build_bundle.py windows        dist/lighthouse-windows-x64.zip   (with its own Python)
    python tools/build_bundle.py linux          dist/lighthouse-linux-x64.tar.gz  (uses the user's Python 3.9+)
    python tools/build_bundle.py                both

What it downloads, over HTTPS, into a fresh build/ folder (never into the project):
  * Windows only: the official embeddable Python from python.org (about 11 MB), checked against PYTHON_SHA256.
  * Wheels from PyPI: pip, Playwright and its dependencies for the target (Linux: one set per Python 3.9-3.13).
The bundle also contains audit.py, panel.js, assets/ and the installer. Nothing from data/ is ever included.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD, DIST = ROOT / "build", ROOT / "dist"

PLAYWRIGHT = "1.66.0"
PYTHON = "3.12.10"                                    # the Windows bundle's own Python (wheels are built for cp312)
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"   # python.org embed zip, recorded at the first build
LINUX_PYTHONS = ["3.9", "3.10", "3.11", "3.12", "3.13"]
APP_FILES = ["audit.py", "panel.js"]
TOOL_FILES = ["install.py", "INSTALL.txt"]


def say(msg):
    print(msg, flush=True)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pip_download(dest, platform, py, packages, abi=None):
    cmd = [sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--only-binary=:all:", "--dest", str(dest),
           "--platform", platform, "--python-version", py, "--implementation", "cp", "--abi", abi or f"cp{py.replace('.', '')}", *packages]
    return subprocess.call(cmd) == 0


def stage(name):
    out = BUILD / name
    if out.exists():
        shutil.rmtree(out)                            # our own scratch folder, made by an earlier build
    top = out / "lighthouse"
    (top / "wheels").mkdir(parents=True)
    for f in APP_FILES:
        shutil.copy2(ROOT / f, top / f)
    for f in TOOL_FILES:
        shutil.copy2(ROOT / "tools" / f, top / f)
    shutil.copytree(ROOT / "assets", top / "assets")
    return top


def finish_notes(top, extra):
    wheels = sorted((top / "wheels").glob("*.whl"))
    lines = [f"Lighthouse bundle built {date.today()} (Playwright {PLAYWRIGHT})", *extra, "", "Wheels (sha256):"]
    lines += [f"  {sha256(w)}  {w.name}" for w in wheels]
    (top / "BUNDLE.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_windows():
    say("== Windows bundle ==")
    top = stage("windows")
    if not (pip_download(top / "wheels", "win_amd64", "3.12", [f"playwright=={PLAYWRIGHT}"]) and
            pip_download(top / "wheels", "any", "3.12", ["pip"])):
        sys.exit("Could not download the Windows wheels.")
    zpath = BUILD / f"python-{PYTHON}-embed-amd64.zip"
    if not zpath.exists():
        say(f"Downloading {PYTHON_URL}")
        urllib.request.urlretrieve(PYTHON_URL, zpath)
    digest = sha256(zpath)
    say(f"Embeddable Python sha256: {digest}")
    if PYTHON_SHA256 and digest != PYTHON_SHA256:
        zpath.unlink()
        sys.exit("The embeddable Python does not match PYTHON_SHA256. Stopping: do not ship this.")
    with zipfile.ZipFile(zpath) as z:
        z.extractall(top / "python")
    shutil.copy2(ROOT / "tools" / "INSTALL.bat", top / "INSTALL.bat")
    finish_notes(top, [f"Python {PYTHON} embeddable (python.org), sha256 {digest}"])
    DIST.mkdir(exist_ok=True)
    out = DIST / "lighthouse-windows-x64.zip"
    out.unlink(missing_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(top.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(top.parent))
    say(f"Wrote {out} ({out.stat().st_size / 1e6:.0f} MB)")


def build_linux():
    say("== Linux bundle ==")
    top = stage("linux")
    ok = []
    for py in LINUX_PYTHONS:
        say(f"-- wheels for Python {py}")
        if pip_download(top / "wheels", "manylinux2014_x86_64", py, [f"playwright=={PLAYWRIGHT}"]):
            ok.append(py)
        else:
            say(f"   no complete set for Python {py}; leaving it out")
    if not ok or not pip_download(top / "wheels", "any", "3.12", ["pip"]):
        sys.exit("Could not download the Linux wheels.")
    shutil.copy2(ROOT / "tools" / "install.sh", top / "install.sh")
    finish_notes(top, ["Linux x86-64, wheels for Python " + ", ".join(ok) + " (a newer or older Python falls back to PyPI)"])
    DIST.mkdir(exist_ok=True)
    out = DIST / "lighthouse-linux-x64.tar.gz"
    out.unlink(missing_ok=True)
    with tarfile.open(out, "w:gz") as t:
        for f in sorted(top.rglob("*")):
            info = t.gettarinfo(f, str(f.relative_to(top.parent)))
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            if f.is_file():
                info.mode = 0o755 if f.name == "install.sh" else 0o644
                with open(f, "rb") as fh:
                    t.addfile(info, fh)
            else:
                info.mode = 0o755
                t.addfile(info)
    say(f"Wrote {out} ({out.stat().st_size / 1e6:.0f} MB)")


def main():
    want = set(sys.argv[1:]) or {"windows", "linux"}
    if not want <= {"windows", "linux"}:
        sys.exit(__doc__)
    BUILD.mkdir(exist_ok=True)
    if "windows" in want:
        build_windows()
    if "linux" in want:
        build_linux()


if __name__ == "__main__":
    main()
