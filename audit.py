"""Read-only Canvas extension audit.

Opens a separate Chrome window (own profile folder) for you to log in to Canvas,
then reads ordinary Canvas pages through that window and lists individual-student
assignment overrides for courses whose SIS ID matches BIOSX-20YZ.

No /api/ requests from this program, no writes to Canvas, no data leaves this
machine. Local control page on 127.0.0.1 only.

Usage:  python audit.py https://canvas.liverpool.ac.uk
"""
import csv
import json
import queue
import re
import sys
import threading
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

# ---- settings (change here) --------------------------------------------------
START_YEAR = 26          # first year of the pair: 26 = 2026/27. None = any year.
PAUSE_MS = 600           # gap between page loads
PORT = 8765
DATA = Path(__file__).parent / "data"
PROFILE = DATA / "profile"
RESULTS = DATA / "results.csv"
COLUMNS = ["course_id", "course_name", "sis_id", "assignment_id", "assignment_title",
           "override_title", "student_count", "student_ids", "due_at", "unlock_at", "lock_at"]

# Page paths and selectors: all ordinary UI pages, never /api/.
PATH_COURSES = "/courses"
PATH_SETTINGS = "/courses/{c}/settings"
PATH_SYLLABUS = "/courses/{c}/assignments/syllabus"
PATH_EDIT = "/courses/{c}/assignments/{a}/edit"
SIS_INPUT_ID = "course_sis_source_id"
RE_COURSE = re.compile(r"^/courses/(\d+)/?$")
RE_ASSIGNMENT = re.compile(r"/assignments/(\d+)/?$")


# ---- pure helpers (tested without a browser) ----------------------------------
def match_sis(sis):
    """BIOSX-20YZ: X 101..399, Y start year, Z = Y + 1. e.g. BIOS101-202627."""
    m = re.fullmatch(r"BIOS(\d{3})-20(\d{2})(\d{2})", (sis or "").strip())
    if not m:
        return False
    x, y, z = map(int, m.groups())
    if not 101 <= x <= 399 or z != (y + 1) % 100:
        return False
    return START_YEAR is None or y == START_YEAR


class Scan(HTMLParser):
    """Collects links (href, text) and input values (by id) from a page."""

    def __init__(self):
        super().__init__()
        self.anchors, self.inputs = [], {}
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self._href, self._text = a.get("href") or "", []
        elif tag == "input" and a.get("id"):
            self.inputs[a["id"]] = a.get("value") or ""

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.anchors.append((self._href, " ".join("".join(self._text).split())))
            self._href = None


def scan(html):
    s = Scan()
    s.feed(html)
    return s


def link_ids(s, pattern):
    """{id: text} for links whose path matches pattern, first sighting wins."""
    out = {}
    for href, text in s.anchors:
        m = pattern.search(urlparse(href).path)
        if m and m.group(1) not in out:
            out[m.group(1)] = text
    return out


def extract_env(html):
    """Parse the balanced `ENV = {...}` object Canvas puts in an inline script."""
    m = re.search(r"\bENV\s*=\s*\{", html)
    if not m:
        return None
    start = html.index("{", m.start())
    depth, in_str, esc = 0, False, False
    for i in range(start, len(html)):
        ch = html[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start:i + 1])
                except ValueError:
                    return None
    return None


# ---- shared state between the web thread and the browser thread ----------------
LOG, LOCK = [], threading.Lock()
CMDS = queue.Queue()
STOP = threading.Event()
BUSY = threading.Event()


def log(msg):
    with LOCK:
        LOG.append(msg)
    print(msg, flush=True)


# ---- browser work (runs on the main thread) ------------------------------------
FETCH_JS = """async (p) => {
  const r = await fetch(p, {credentials: 'same-origin', headers: {Accept: 'text/html'}});
  return {status: r.status, url: r.url, text: await r.text()};
}"""


class Reader:
    def __init__(self, page, base):
        self.page, self.base = page, base
        self.host = urlparse(base).netloc

    def get(self, path):
        if not path.startswith("/") or "/api/" in path:
            raise ValueError("Refusing path: " + path)
        if urlparse(self.page.url).netloc != self.host:
            raise RuntimeError("The browser tab is not on Canvas. Log in first, then retry.")
        r = self.page.evaluate(FETCH_JS, path)
        if urlparse(r["url"]).netloc != self.host or "/login" in urlparse(r["url"]).path:
            raise RuntimeError("Not logged in to Canvas (redirected to sign-in).")
        if r["status"] != 200:
            raise RuntimeError(f"{path}: HTTP {r['status']}")
        return r["text"]

    def pause(self):
        self.page.wait_for_timeout(PAUSE_MS)


def probe(rd):
    path = urlparse(rd.page.url).path
    html = rd.get(path)
    s, env = scan(html), extract_env(html)
    log(f"Page: {path}")
    log(f"ENV found: {'yes' if env else 'no'}")
    if env:
        keys = list(env)
        log(f"ENV keys ({len(keys)}): {', '.join(keys)}")
        log("Relevant keys: " + (", ".join(k for k in keys if re.search(r"override|student|due|assign", k, re.I)) or "none"))
    sis = s.inputs.get(SIS_INPUT_ID)
    log("SIS input present: " + (f'yes, value "{sis}"' if sis is not None else "no"))
    log(f"Course links: {len(link_ids(s, RE_COURSE))}")
    log(f"Assignment links: {len(link_ids(s, RE_ASSIGNMENT))}")


def sweep(rd):
    rows = []
    try:
        log("Reading course list...")
        courses = link_ids(scan(rd.get(PATH_COURSES)), RE_COURSE)
        log(f"{len(courses)} courses listed. Checking SIS IDs...")
        matched = []
        for cid, name in courses.items():
            if STOP.is_set():
                return log("Stopped.")
            rd.pause()
            try:
                sis = scan(rd.get(PATH_SETTINGS.format(c=cid))).inputs.get(SIS_INPUT_ID, "")
            except RuntimeError as e:
                log(f"  skip {cid}: {e}")
                continue
            if match_sis(sis):
                matched.append((cid, name, sis))
        log(f"{len(matched)} matching courses.")

        for cid, cname, sis in matched:
            log(f"{sis}: {cname}")
            rd.pause()
            try:
                assignments = link_ids(scan(rd.get(PATH_SYLLABUS.format(c=cid))), RE_ASSIGNMENT)
            except RuntimeError as e:
                log(f"  cannot list assignments: {e}")
                continue
            for aid, title in assignments.items():
                if STOP.is_set():
                    return log("Stopped.")
                rd.pause()
                try:
                    env = extract_env(rd.get(PATH_EDIT.format(c=cid, a=aid))) or {}
                except RuntimeError as e:
                    log(f"  {title}: {e}")
                    continue
                for o in env.get("ASSIGNMENT_OVERRIDES") or []:
                    students = o.get("student_ids") or []
                    if not students:       # individual-student overrides only
                        continue
                    rows.append({
                        "course_id": cid, "course_name": cname, "sis_id": sis,
                        "assignment_id": aid, "assignment_title": title,
                        "override_title": o.get("title") or "", "student_count": len(students),
                        "student_ids": " ".join(map(str, students)),
                        "due_at": o.get("due_at") or "", "unlock_at": o.get("unlock_at") or "",
                        "lock_at": o.get("lock_at") or ""})
        log(f"Done. {len(rows)} individual overrides found.")
    finally:
        if rows:
            DATA.mkdir(exist_ok=True)
            with RESULTS.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, COLUMNS)
                w.writeheader()
                w.writerows(rows)
            log(f"Saved {RESULTS}")


# ---- local control page ---------------------------------------------------------
PAGE = """<!doctype html><meta charset=utf-8><title>Extension audit</title>
<style>body{font:16px Georgia,serif;max-width:46rem;margin:3rem auto;padding:0 1rem}
button{font:inherit;margin:.2rem;padding:.3rem .8rem;border:1px solid #000;background:#fff;cursor:pointer}
pre{border:1px solid #000;padding:.8rem;min-height:14rem;max-height:30rem;overflow:auto;white-space:pre-wrap;font-size:14px}</style>
<h1>Extension audit</h1>
<p>Read-only. Log in to Canvas in the browser window first.</p>
<button onclick="cmd('probe')">Probe current tab</button>
<button onclick="cmd('run')">Run sweep</button>
<button onclick="cmd('stop')">Stop</button>
<a href="/csv"><button>Download CSV</button></a>
<button onclick="cmd('clear')">Clear results</button>
<pre id=l></pre>
<script>
let n=0;
function cmd(c){fetch('/cmd/'+c,{method:'POST',headers:{'X-Audit':'1'}})}
setInterval(async()=>{const r=await (await fetch('/log?from='+n)).json();
 if(r.lines.length){const l=document.getElementById('l');l.textContent+=r.lines.join('\\n')+'\\n';l.scrollTop=l.scrollHeight;n=r.next}},1000);
</script>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_host(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")

    def _send(self, code, body, ctype="text/html; charset=utf-8", extra=()):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._ok_host():
            return self._send(403, "Forbidden")
        path = urlparse(self.path)
        if path.path == "/":
            self._send(200, PAGE)
        elif path.path == "/log":
            start = int((path.query.split("from=") + ["0"])[1] or 0)
            with LOCK:
                lines = LOG[start:]
                nxt = len(LOG)
            self._send(200, json.dumps({"lines": lines, "next": nxt}), "application/json")
        elif path.path == "/csv" and RESULTS.exists():
            self._send(200, RESULTS.read_bytes(), "text/csv",
                       [("Content-Disposition", "attachment; filename=extensions.csv")])
        else:
            self._send(404, "Nothing here (run a sweep first for the CSV).")

    def do_POST(self):
        if not self._ok_host() or self.headers.get("X-Audit") != "1":
            return self._send(403, "Forbidden")
        name = urlparse(self.path).path.rsplit("/", 1)[-1]
        if name == "stop":
            STOP.set()
        elif name == "clear":
            RESULTS.unlink(missing_ok=True)
            log("Results cleared.")
        elif name in ("probe", "run"):
            if BUSY.is_set():
                log("Busy: wait for the current task or press Stop.")
            else:
                CMDS.put(name)
        self._send(204, "")


def main():
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit(__doc__)
    base = sys.argv[1].rstrip("/")
    from playwright.sync_api import sync_playwright

    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"Control page: http://127.0.0.1:{PORT}/")

    PROFILE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        opts = dict(user_data_dir=str(PROFILE), headless=False, no_viewport=True)
        try:
            ctx = p.chromium.launch_persistent_context(channel="chrome", **opts)
        except Exception as e:  # no installed Chrome: fall back to Playwright's Chromium
            log(f"Could not start installed Chrome ({e}); using bundled Chromium.")
            ctx = p.chromium.launch_persistent_context(**opts)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(base)
        log("Log in to Canvas in the browser window, then use the control page.")
        try:
            while True:
                try:
                    cmd = CMDS.get_nowait()
                except queue.Empty:
                    page.wait_for_timeout(300)   # also keeps the browser connection serviced
                    continue
                STOP.clear()
                BUSY.set()
                try:
                    (probe if cmd == "probe" else sweep)(Reader(page, base))
                except Exception as e:
                    log(f"Error: {e}")
                finally:
                    BUSY.clear()
        except Exception:
            log("Browser window closed. Exiting.")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    main()
