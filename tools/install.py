"""Installs Lighthouse from this folder. No admin rights; nothing outside this folder is changed except the shortcuts.

    python install.py                 install; it asks for your Canvas address, then makes the shortcuts
    python install.py --url https://canvas.example.ac.uk   give the address up front (no question)
    python install.py --no-shortcuts  install only
    python install.py --remove        take the shortcuts away again (your data/ folder is left alone)

Windows bundles run it with the Python that ships in python\\; on Linux it uses your Python 3.9 or newer.
The wheels in wheels\\ are installed into lib\\ without needing the internet. If none fits your Python
(Linux only), pip falls back to PyPI.
"""
import argparse
import base64
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "Lighthouse"
WINDOWS = os.name == "nt"


def say(msg=""):
    print(msg, flush=True)


def install_wheels():
    pip = next(iter(sorted((HERE / "wheels").glob("pip-*.whl"))), None)
    if pip is None:
        sys.exit("This folder has no wheels\\pip-*.whl, so it is not a complete bundle. Download it again.")
    lib = HERE / "lib"
    base = [sys.executable, str(pip / "pip"), "install", "--target", str(lib), "--upgrade", "--no-warn-script-location",
            "--disable-pip-version-check", "--find-links", str(HERE / "wheels")]
    say("Installing Playwright from the wheels in this folder...")
    if subprocess.call(base + ["--no-index", "playwright"]) != 0:
        say("Not every wheel fits this Python; trying the internet (PyPI) for the rest...")
        if subprocess.call(base + ["playwright"]) != 0:
            sys.exit("Could not install Playwright. Python here is %s; the bundle has wheels for the Python it was built for." % sys.version.split()[0])
    check = [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import playwright.sync_api; print('Playwright ok')", str(lib)]
    if subprocess.call(check) != 0:
        sys.exit("Playwright installed but does not import. Delete the lib folder and run this again.")


def normalise_url(text):
    """'canvas.example.ac.uk', 'https://canvas.example.ac.uk/courses/1' -> 'https://canvas.example.ac.uk'; None if it is not an address."""
    from urllib.parse import urlparse
    text = (text or "").strip().strip('"\'')
    if not text:
        return None
    if "://" not in text:
        text = "https://" + text
    u = urlparse(text)
    if u.scheme != "https" or not u.hostname or "." not in u.hostname or " " in u.netloc:
        return None
    return "https://" + u.netloc.lower()


def ask_url():
    """Lighthouse works with any Canvas site, so the user says which one."""
    if not sys.stdin or not sys.stdin.isatty():
        sys.exit("Say which Canvas site to use:  install.py --url https://your-canvas.example.ac.uk")
    say("Which Canvas site will you use? Type its web address, for example https://canvas.liverpool.ac.uk")
    say("(the address you see in your browser when you are in Canvas, without anything after the .uk or .com)\n")
    while True:
        try:
            url = normalise_url(input("Canvas address: "))
        except EOFError:
            sys.exit("No Canvas address given. Run again and type it, or use:  install.py --url https://your-canvas.example.ac.uk")
        if url:
            say(f"Using {url}\n")
            return url
        say("That does not look like a web address. It should look like https://canvas.example.ac.uk. Try again.")


def check_driver():
    """Playwright runs its own Node. On a minimal Linux it can lack a system library; say which."""
    node = HERE / "lib" / "playwright" / "driver" / ("node.exe" if WINDOWS else "node")
    r = subprocess.run([str(node), "--version"], capture_output=True, text=True)
    if r.returncode == 0:
        say(f"Playwright driver ok (Node {r.stdout.strip()})")
        return
    say("\nPlaywright's driver will not start: " + (r.stderr.strip().splitlines() or ["unknown error"])[-1])
    if not WINDOWS:
        say("A package is missing. On Debian/Ubuntu try:  sudo apt install libatomic1\n"
            "(Playwright's own list: python3 -m playwright install-deps  needs root and the internet.)")


def unblock_files():
    """Files from a downloaded zip carry a 'from the internet' mark that makes Windows warn; remove it."""
    n = 0
    for root, _dirs, files in os.walk(HERE):
        for f in files:
            try:
                os.remove(os.path.join(root, f) + ":Zone.Identifier")
                n += 1
            except OSError:
                pass
    if n:
        say(f"Cleared the 'downloaded from the internet' mark on {n} files.")


def windows_shortcuts(url, remove):
    exe = Path(sys.executable)
    target = exe.with_name("pythonw.exe") if exe.with_name("pythonw.exe").exists() else exe       # pythonw: no console window
    script = r"""
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  $file = Join-Path $dir 'Lighthouse.lnk'
  if ($env:LH_REMOVE -eq '1') { if (Test-Path $file) { Remove-Item $file; "Removed $file" }; continue }
  $link = $shell.CreateShortcut($file)
  $link.TargetPath = $env:LH_TARGET
  $link.Arguments = '"' + $env:LH_SCRIPT + '" ' + $env:LH_URL
  $link.WorkingDirectory = $env:LH_HERE
  $link.IconLocation = $env:LH_ICON + ',0'
  $link.Description = 'Lighthouse: your Canvas assignments, submissions and extensions'
  $link.Save()
  "Created $file"
}
"""
    env = dict(os.environ, LH_TARGET=str(target), LH_SCRIPT=str(HERE / "audit.py"), LH_URL=url, LH_HERE=str(HERE),
               LH_ICON=str(HERE / "assets" / "lighthouse.ico"), LH_REMOVE="1" if remove else "0")
    enc = base64.b64encode(script.encode("utf-16-le")).decode()                  # -Command, not a script file: execution policy does not apply
    if subprocess.call(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc], env=env) != 0:
        say("Could not make the shortcuts. You can still start Lighthouse with start-lighthouse.bat in this folder.")


def linux_shortcuts(url, remove):
    home = Path.home()
    apps = Path(os.environ.get("XDG_DATA_HOME") or home / ".local" / "share") / "applications"
    desktop_dir = None
    try:
        out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True).stdout.strip()
        desktop_dir = Path(out) if out else None
    except OSError:
        pass
    places = [apps / "lighthouse.desktop"] + ([desktop_dir / "lighthouse.desktop"] if desktop_dir and desktop_dir.is_dir() and desktop_dir != home else [])
    if remove:
        for f in places:
            if f.exists():
                f.unlink(); say(f"Removed {f}")
        return
    q = lambda p: '"' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '"'
    entry = ("[Desktop Entry]\nType=Application\nName=Lighthouse\nComment=Your Canvas assignments, submissions and extensions\n"
             f"Exec={q(sys.executable)} {q(HERE / 'audit.py')} {url}\nPath={HERE}\nIcon={HERE / 'assets' / 'lighthouse-icon.png'}\n"
             "Terminal=false\nCategories=Education;Office;\nStartupWMClass=Lighthouse\n")
    for f in places:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(entry, encoding="utf-8")
        f.chmod(0o755)
        say(f"Created {f}")


def launcher(url):
    """A plain launcher in this folder, for when shortcuts are not wanted or not possible."""
    if WINDOWS:
        exe = Path(sys.executable)
        (HERE / "start-lighthouse.bat").write_text(f'@echo off\r\ncd /d "%~dp0"\r\nstart "" "{exe.with_name("pythonw.exe")}" "%~dp0audit.py" {url}\r\n', encoding="utf-8")
    else:
        f = HERE / "start-lighthouse.sh"
        f.write_text(f'#!/bin/sh\ncd "$(dirname "$0")" || exit 1\nexec "{sys.executable}" audit.py {url}\n', encoding="utf-8")
        f.chmod(0o755)


def check_browser():
    sys.path.insert(0, str(HERE))
    import audit
    exe = audit.find_chrome()
    if exe:
        say(f"Found a browser: {exe}")
    else:
        say("\nNo Chrome, Chromium or Edge found. Lighthouse drives your own browser, so install Google Chrome "
            "(or Chromium) and it will be picked up.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=None, help="your Canvas address, e.g. https://canvas.example.ac.uk (asked for if left out)")
    ap.add_argument("--no-shortcuts", action="store_true")
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    shortcuts = windows_shortcuts if WINDOWS else linux_shortcuts
    if a.remove:
        shortcuts("", True)
        return
    if sys.version_info < (3, 9):
        sys.exit("Lighthouse needs Python 3.9 or newer.")
    url = normalise_url(a.url) if a.url else ask_url()
    if not url:
        sys.exit("--url must be a web address such as https://canvas.example.ac.uk")
    say(f"Installing {NAME} in {HERE}\n")
    install_wheels()
    if WINDOWS:
        unblock_files()
    check_driver()
    launcher(url)
    check_browser()
    if not a.no_shortcuts:
        shortcuts(url, False)
    say(f"\nDone. Start {NAME} from its shortcut" + (" (Desktop or Start menu)" if WINDOWS else " (application menu)") +
        f", or with {'start-lighthouse.bat' if WINDOWS else 'start-lighthouse.sh'} in this folder.\n"
        "A Chrome window opens: log in to Canvas there. The window keeps its own login in the data folder.")


if __name__ == "__main__":
    main()
