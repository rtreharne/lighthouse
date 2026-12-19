"""Lighthouse: read-only Canvas extension audit.

Opens a separate Chrome window (own profile folder) for you to log in to Canvas,
then reads ordinary Canvas pages through that window and lists individual-student
assignment overrides (one row per student) for the courses inside your saved limit,
including admin courses you are not enrolled on.

No /api/ requests from this program, no writes to Canvas, no data leaves this
machine. No server at all: the controls are a small panel drawn on Canvas pages
in that window.

Usage:  python audit.py https://canvas.liverpool.ac.uk [--dev]

--dev (development only) runs Chrome as its own program, so restarting this one keeps
the window and its login; saving panel.js updates the sidebar live; saving audit.py
restarts this program. It makes Chrome listen on 127.0.0.1 for a debugger: see README.
"""
import base64
import csv
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlparse

# ---- settings (change here) --------------------------------------------------
START_YEAR = 26          # first year of the pair: 26 = 2026/27. None = any year.
PAUSE_MS = 600
EDIT_AT_ONCE = 3        # assignment edit pages fetched at the same time
ONLY_MULTIPLE_DATES = True   # open only the edit pages of assignments Canvas marks "Multiple Dates" (see CLAUDE.md)           # gap between page loads
ASSETS = Path(__file__).parent / "assets"
DEV_PORT = 9222          # --dev only: Chrome's debugging port, on 127.0.0.1
DATA = Path(__file__).parent / "data"
PROFILE = DATA / "profile"
RESULTS = DATA / "results.csv"
COLUMNS = ["course_id", "course_name", "assignment_id", "assignment_title", "override_id", "shared_with",
           "student_canvas_id", "student_name",
           "base_due", "due", "due_days", "base_unlock", "unlock", "base_lock", "lock", "lock_days", "is_extension"]

# Page paths and selectors: all ordinary UI pages, never /api/.
PATH_COURSES = "/courses"
PATH_SETTINGS = "/courses/{c}/settings"
PATH_ASSIGNMENTS = "/courses/{c}/assignments"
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


class CourseRows(HTMLParser):
    """Rows of the /courses tables (current and past enrolments), straight from the page's HTML."""
    TABLES = {"my_courses_table": "current", "past_enrollments_table": "past",
              "future_enrollments_table": "future"}
    CELLS = {"course-list-course-title-column": "name", "course-list-nickname-column": "nick",
             "course-list-term-column": "term", "course-list-enrolled-as-column": "role",
             "course-list-published-column": "pub"}

    def __init__(self):
        super().__init__()
        self.rows, self.section, self.row, self.cell = [], None, None, None
        self.quiet = []          # stack: is each open <span> screen-reader-only text?

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class") or ""
        if tag == "table" and a.get("id") in self.TABLES:
            self.section = self.TABLES[a["id"]]
        elif tag == "tr" and self.section and "course-list-table-row" in cls:
            self.row = {"id": "", "name": "", "nick": "", "term": "", "role": "", "pub": "",
                        "section": self.section}
        elif self.row is not None:
            if tag in ("td", "th"):
                self.cell = next((v for k, v in self.CELLS.items() if k in cls), None)
            elif tag == "span":
                self.quiet.append("screenreader-only" in cls)
            elif tag == "a" and self.cell == "name":
                m = RE_COURSE.match(urlparse(a.get("href") or "").path)
                if m and not self.row["id"]:
                    self.row["id"] = m.group(1)

    def handle_data(self, data):
        if self.row is not None and self.cell and not any(self.quiet):
            self.row[self.cell] += data

    def handle_endtag(self, tag):
        if tag == "span" and self.quiet:
            self.quiet.pop()
        elif tag in ("td", "th"):
            self.cell = None
        elif tag == "tr" and self.row is not None:
            r = {k: " ".join(v.split()) if k != "id" and k != "section" else v for k, v in self.row.items()}
            if r["id"] and r["name"]:
                r["pub"] = r["pub"].lower().startswith("yes")
                self.rows.append(r)
            self.row, self.cell, self.quiet = None, None, []
        elif tag == "table":
            self.section = None


def course_year(name, term):
    """Start year of the academic year a course belongs to: 202122-PSYC130 -> 2021; 0 if unknown."""
    for m in re.finditer(r"(?<!\d)(20\d{2})(\d{2})(?!\d)", name):
        if int(m.group(2)) == (int(m.group(1)) + 1) % 100:
            return int(m.group(1))
    m = re.search(r"(?<!\d)(20\d{2})-(\d{2})(?!\d)", term)
    return int(m.group(1)) if m else 0


def parse_courses(html):
    """[{id, name, nick, term, role, pub, section, year}], current enrolments first, no duplicates."""
    p = CourseRows()
    p.feed(html)
    seen, out = set(), []
    for r in p.rows:
        if r["id"] not in seen:
            seen.add(r["id"])
            r["year"] = course_year(r["name"], r["term"])
            out.append(r)
    return out


def shift(base, over):
    """(days later than base, whether it is later) for two ISO date strings; either may be missing.
    A date set where the assignment has none counts as later but has no number of days."""
    if not over:
        return None, False
    if not base:
        return None, True
    try:
        d = (datetime.fromisoformat(over.replace("Z", "+00:00"))
             - datetime.fromisoformat(base.replace("Z", "+00:00"))).total_seconds() / 86400
    except ValueError:
        return None, False
    return round(d, 2), d > 0


def extension_rows(course, aid, title, env):
    """One row per student on each individual-student override of an assignment, set against the
    assignment's own dates. Section and group overrides, and 'unassign' ones, are not extensions."""
    a = env.get("ASSIGNMENT") or {}
    rows = []
    for o in env.get("ASSIGNMENT_OVERRIDES") or []:
        ids = o.get("student_ids") or []
        if not ids or o.get("unassign_item"):
            continue
        names = {s.get("id"): s.get("name", "") for s in o.get("students") or [] if isinstance(s, dict)}
        due_days, due_later = shift(a.get("due_at"), o.get("due_at"))
        lock_days, lock_later = shift(a.get("lock_at"), o.get("lock_at"))
        for sid in ids:
            rows.append({
                "course_id": course["id"], "course_name": course["name"],
                "assignment_id": aid, "assignment_title": title,
                "override_id": o.get("id") or "", "shared_with": len(ids),
                "student_canvas_id": sid, "student_name": names.get(sid, ""),
                "base_due": a.get("due_at") or "", "due": o.get("due_at") or "", "due_days": "" if due_days is None else due_days,
                "base_unlock": a.get("unlock_at") or "", "unlock": o.get("unlock_at") or "",
                "base_lock": a.get("lock_at") or "", "lock": o.get("lock_at") or "",
                "lock_days": "" if lock_days is None else lock_days,
                "is_extension": due_later or lock_later})
    return rows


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
SCOPE_FILE = DATA / "scope.json"
SCOPE = {"codes": [], "terms": []}   # a course must match one code (if any) and one term (if any)
SCOPE_MAX = (20, 40)                 # terms per filter, characters per term
COURSES_FILE = DATA / "courses.json"
COURSES_MAX_AGE = 24 * 3600      # re-read /courses at most daily unless asked
COURSES = {"list": [], "updated": 0, "version": 0, "refreshing": False,
           "accounts": None,      # admin accounts: None = not looked up yet, [] = none
           "manual": False,       # the current refresh was asked for (look up accounts again too)
           "admin": [], "admin_for": "",   # courses found in those accounts, and the limit they were found for
           "finding": False, "note": ""}   # a search of the accounts is running, and where it has got to
STUDENTS_FILE = DATA / "students.json"
STUDENTS = {"courses": {}, "updated": 0, "version": 0, "reading": False, "note": "", "by_id": {}}
ASSIGN_FILE = DATA / "assignments.json"              # every assignment with a deadline, per course (no student data)
ASSIGN = {"courses": {}, "updated": 0, "version": 0, "reading": False, "note": ""}
ASSIGN_MAX_AGE = 24 * 3600                          # a course read within a day is not read again
ASSIGN_HITS = 60
STUDENT_MAX_SCROLLS = 60          # People page scrolls per course (50 people each)
STUDENTS_MAX_AGE = 24 * 3600      # a course read more recently than this is not read again
ADMIN_MAX_PAGES = 100             # admin search pages read per account and search word (15 courses a page)


def log(msg):
    msg = f"{time.strftime('%H:%M:%S')}  {msg}"
    with LOCK:
        LOG.append(msg)
    print(msg, flush=True)


# what the running task has done so far, for the progress bar (the panel works out the rate and the time left)
PROGRESS = {"label": "", "done": 0, "total": 0, "started": 0.0, "unit": "courses"}
# a sync runs the ticked steps one after another; each step has its own progress
SYNC_STEPS = (("courses", "Course list"), ("admin", "Admin courses"), ("assignments", "Assignments"),
              ("extensions", "Extensions"), ("students", "Students"))
SYNC = {"keys": [], "step": 0, "started": 0.0}      # keys: what this run does, in order; step: 1-based, 0 = not syncing


def progress_start(label, total, unit="courses"):
    with LOCK:
        PROGRESS.update(label=label, done=0, total=total, started=time.time(), unit=unit)


def progress_done(n=1):
    with LOCK:
        PROGRESS["done"] += n


def progress_end():
    with LOCK:
        PROGRESS.update(label="", done=0, total=0)


def progress_snapshot():
    """For the panel; call with LOCK held. None when nothing is running."""
    syncing = SYNC["step"] > 0
    prefix = f"Step {SYNC['step']} of {len(SYNC['keys'])} \u00b7 " if syncing and len(SYNC["keys"]) > 1 else ""
    if not PROGRESS["label"]:
        if not syncing:
            return None
        name = dict(SYNC_STEPS)[SYNC["keys"][SYNC["step"] - 1]]       # a step with no count of its own (the course list)
        return {"label": prefix + name, "done": 0, "total": 0, "unit": "courses", "elapsed": round(time.time() - SYNC["started"], 1)}
    return {"label": prefix + PROGRESS["label"], "done": PROGRESS["done"], "total": PROGRESS["total"], "unit": PROGRESS["unit"],
            "elapsed": round(time.time() - PROGRESS["started"], 1)}


def override_notes(title, new):
    """Log lines (no student names) for the rows one assignment's edit page gave: one per override."""
    out = []
    for oid in dict.fromkeys(r["override_id"] for r in new):
        rs = [r for r in new if r["override_id"] == oid]
        r = rs[0]
        kind = f"cohort-wide, {len(rs)} students" if len(rs) > 5 else f"individual, {len(rs)} student" + ("s" if len(rs) != 1 else "")
        bits = [f"due +{r['due_days']} d" if r["due_days"] not in ("", None) and float(r["due_days"]) > 0 else "",
                f"closes +{r['lock_days']} d" if r["lock_days"] not in ("", None) and float(r["lock_days"]) > 0 else ""]
        out.append(f"    override on \"{title[:50]}\": {kind}" + "".join(", " + b for b in bits if b)
                   + ("" if any(r2["is_extension"] for r2 in rs) else ", not later than the assignment's own dates"))
    return out


# ---- browser work (runs on the main thread) ------------------------------------
FETCH_MANY_JS = """async (ps) => Promise.all(ps.map(async (p) => {
  const r = await fetch(p, {credentials: 'same-origin', headers: {Accept: 'text/html'}});
  return {status: r.status, url: r.url, text: await r.text()};
}))"""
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

    def get_many(self, paths, at_once=EDIT_AT_ONCE):
        """Several pages, a few at a time (Canvas takes seconds to draw an edit page, so waiting for one
        after another is slow). Same rules as get(); returns the texts in order."""
        paths = list(paths)
        for path in paths:
            if not path.startswith("/") or "/api/" in path:
                raise ValueError("Refusing path: " + path)
        out = []
        for i in range(0, len(paths), at_once):
            if urlparse(self.page.url).netloc != self.host:
                raise RuntimeError("The browser tab is not on Canvas. Log in first, then retry.")
            for path, r in zip(paths[i:i + at_once], self.page.evaluate(FETCH_MANY_JS, paths[i:i + at_once])):
                if urlparse(r["url"]).netloc != self.host or "/login" in urlparse(r["url"]).path:
                    raise RuntimeError("Not logged in to Canvas (redirected to sign-in).")
                if r["status"] != 200:
                    raise RuntimeError(f"{path}: HTTP {r['status']}")
                out.append(r["text"])
            if i + at_once < len(paths):
                self.pause()
        return out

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


def clean_scope(raw):
    """What the page sent, as {"codes": [...], "terms": [...]}: trimmed, no blanks, sizes capped."""
    max_terms, max_len = SCOPE_MAX
    out = {}
    for key in ("codes", "terms"):
        vals = raw.get(key) if isinstance(raw, dict) else None
        vals = [str(t).strip()[:max_len] for t in (vals if isinstance(vals, list) else [])[:max_terms]]
        out[key] = [t for t in vals if t]
    return out


RE_YEAR = re.compile(r"(?<!\d)20\d{4}(?!\d)")


def course_code(name):
    """The code part of a course name: what follows the year up to the title, so the title's words
    never match. '202627-BIOS101 - Cells' -> '-BIOS101'; '(VITAL) - 202021-LIFE714 - X' -> '-LIFE714'."""
    m = RE_YEAR.search(name or "")
    return (name or "")[m.end():].split(" - ")[0] if m else (name or "").split(" - ")[0]


def in_scope(course, scope):
    """Code filter: any term inside the course code. Term filter: any term (dashes ignored, so 202627 and
    2026-27 are the same) inside the year in the name or the term column. An empty filter lets everything by."""
    name = course.get("name", "")
    code = course_code(name).lower()
    when = (" ".join(RE_YEAR.findall(name)) + " " + course.get("term", "")).replace("-", "").lower()
    return (not scope["codes"] or any(t.lower() in code for t in scope["codes"])) \
        and (not scope["terms"] or any(t.replace("-", "").lower() in when for t in scope["terms"]))


def scope_text(scope):
    parts = []
    if scope["codes"]:
        parts.append("code " + " or ".join(scope["codes"]))
    if scope["terms"]:
        parts.append("term " + " or ".join(scope["terms"]))
    return " and ".join(parts) or "all courses"


def load_scope():
    try:
        scope = clean_scope(json.loads(SCOPE_FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        scope = clean_scope(None)
    with LOCK:
        SCOPE.update(scope)


def set_scope(raw):
    scope = clean_scope(raw)
    with LOCK:
        SCOPE.update(scope)
        COURSES["version"] += 1          # every open sidebar notices and reloads its list
    DATA.mkdir(exist_ok=True)
    SCOPE_FILE.write_text(json.dumps(scope), encoding="utf-8")
    log("Scope: " + scope_text(scope))


def account_links(links):
    """[{id, name}] from the (href, text) pairs of the rendered /accounts page: one per account."""
    out, seen = [], set()
    for href, text in links:
        m = re.match(r"^/accounts/(\d+)/?$", href or "")
        name = " ".join((text or "").split())
        if m and name and m.group(1) not in seen:
            seen.add(m.group(1))
            out.append({"id": m.group(1), "name": name})
    return out


def discover_accounts(rd):
    """The accounts you administer. Canvas draws that list with JavaScript, so let it render in a
    spare tab and read the links it shows (an ordinary page; no /api/ request from here)."""
    tab = rd.page.context.new_page()
    try:
        tab.goto(rd.base + "/accounts", wait_until="domcontentloaded")
        try:
            tab.wait_for_selector('#content a[href^="/accounts/"]', timeout=20000)
        except Exception:
            return []                      # not an admin anywhere
        return account_links(tab.eval_on_selector_all(
            '#content a[href^="/accounts/"]',
            "els => els.map(e => [e.getAttribute('href'), e.textContent])"))
    finally:
        tab.close()


def load_courses():
    """Start-up: the last list we read, so the switcher works before Canvas is asked."""
    try:
        d = json.loads(COURSES_FILE.read_text(encoding="utf-8"))
        with LOCK:
            COURSES.update(list=d["list"], updated=d["updated"], version=int(time.time()) if d["list"] else 0,   # new each run, so open sidebars reload
                           accounts=d.get("accounts"), admin=d.get("admin") or [],
                           admin_for=d.get("admin_for") or "")
    except (OSError, ValueError, KeyError, TypeError):
        pass


def courses_payload():
    """What the sidebar sees: the courses inside the saved scope, plus how many there are in all."""
    with LOCK:
        p, scope = dict(COURSES), {k: list(v) for k, v in SCOPE.items()}
    mine = {c["id"] for c in p["list"]}
    extra = [c for c in p.pop("admin") if c["id"] not in mine]      # admin courses you are not enrolled on
    p["admin"], p["list"] = len(extra), p["list"] + extra
    p["total"] = len(p["list"])
    p["scope"] = scope
    if scope["codes"] or scope["terms"]:
        p["list"] = [c for c in p["list"] if in_scope(c, scope)]
    return p


RE_NINE = re.compile(r"(?<!\d)\d{9}(?!\d)")
JS_PEOPLE_ROWS = """() => [...document.querySelectorAll('#content tbody tr')].map(tr => {
  const c = [...tr.children].map(td => td.innerText.replace(/\\s+/g, ' ').trim());
  const a = [...tr.querySelectorAll('a')].find(x => /\\/users\\/\\d+$/.test(x.getAttribute('href') || ''));
  return {id: a ? a.getAttribute('href').split('/').pop() : '', name: c[1] || '', login: c[2] || '',
          sis: c[3] || '', section: c[4] || '', role: c[5] || ''};
})"""


def student_rows(rows):
    """[{id, name, sis, number, section}] for the students among the rows of a People page.
    number is the 9-digit part of the SIS user ID (else of the login ID); '' if there is none."""
    out, seen = [], set()
    for r in rows:
        if not r.get("id") or r["id"] in seen or "student" not in (r.get("role") or "").lower():
            continue
        seen.add(r["id"])
        m = RE_NINE.search(r.get("sis") or "") or RE_NINE.search(r.get("login") or "")
        out.append({"id": r["id"], "name": " ".join((r.get("name") or "").split()),
                    "sis": r.get("sis") or "", "number": m.group(0) if m else "",
                    "section": r.get("section") or ""})
    return out


def build_index(courses):
    """{canvas user id: {name, sis, number, courses: [course id, ...]}} from {course id: [student, ...]}."""
    idx = {}
    for cid, studs in courses.items():
        for st in studs:
            e = idx.setdefault(st["id"], {"id": st["id"], "name": st["name"], "sis": st["sis"],
                                          "number": st["number"], "courses": []})
            e["number"] = e["number"] or st["number"]
            e["courses"].append(cid)
    return idx


def find_students(index, query, limit=30):
    """Students whose number contains the digits typed, or whose name contains every word typed."""
    q = (query or "").strip().lower()
    if not q:
        return []
    digits = q.replace(" ", "")
    words = q.split()
    hits = []
    for e in index.values():
        if digits.isdigit():
            if digits in e["number"]:
                hits.append((0 if e["number"].startswith(digits) else 1, e["name"].lower(), e))
        elif all(w in e["name"].lower() for w in words):
            first = e["name"].lower().startswith(words[0])
            hits.append((0 if first else 1, e["name"].lower(), e))
    hits.sort(key=lambda h: h[:2])
    return [h[2] for h in hits[:limit]]


def students_payload(query=""):
    """What the Students tab shows: matches for the query, and how much has been read so far."""
    with LOCK:
        index, n_courses = STUDENTS["by_id"], len(STUDENTS["courses"])
        p = {"people": len(index), "read_courses": n_courses, "updated": STUDENTS["updated"],
             "reading": STUDENTS["reading"], "note": STUDENTS["note"], "version": STUDENTS["version"]}
        hits = find_students(index, query)
    p["hits"] = [{"id": e["id"], "name": e["name"], "number": e["number"], "courses": len(e["courses"])} for e in hits]
    return p


def student_detail(sid):
    """One student: their courses (in the limit) and every override that names them in the last sweep."""
    sid = str(sid)
    with LOCK:
        e = STUDENTS["by_id"].get(sid)
        known = {c["id"]: c for c in COURSES["list"] + COURSES["admin"]}
        sections = {cid: next((s["section"] for s in v["students"] if s["id"] == sid), "")
                    for cid, v in STUDENTS["courses"].items() if cid in (e or {}).get("courses", [])}
    if not e:
        return None
    courses = [{"id": cid, "name": known.get(cid, {}).get("name", f"Course {cid}"),
                "term": known.get(cid, {}).get("term", ""), "section": sections.get(cid, "")}
               for cid in e["courses"]]
    extensions, swept = [], RESULTS.exists()
    if swept:
        with RESULTS.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["student_canvas_id"] == sid:
                    extensions.append({k: r[k] for k in ("course_id", "assignment_id", "course_name", "assignment_title",
                                                          "base_due", "due",
                                                          "due_days", "lock_days", "shared_with", "is_extension")})
    return {"id": sid, "name": e["name"], "number": e["number"], "sis": e["sis"], "courses": courses,
            "extensions": extensions, "swept": swept}


def load_students():
    try:
        d = json.loads(STUDENTS_FILE.read_text(encoding="utf-8"))
        with LOCK:
            STUDENTS.update(courses=d["courses"], updated=d["updated"],
                            by_id=build_index({c: v["students"] for c, v in d["courses"].items()}),
                            version=int(time.time()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass


def save_students():
    with LOCK:
        d = {"updated": STUDENTS["updated"], "courses": STUDENTS["courses"]}
    DATA.mkdir(exist_ok=True)
    STUDENTS_FILE.write_text(json.dumps(d), encoding="utf-8")


def read_course_students(rd, tab, cid):
    """The students of one course. Canvas draws the People page with JavaScript, 50 at a time as you
    scroll, so render it in a spare tab and scroll to the end (no /api/ request from here)."""
    tab.goto(f"{rd.base}/courses/{cid}/users", wait_until="domcontentloaded")
    try:
        tab.wait_for_selector("#content tbody tr", timeout=10000)
    except Exception:
        return []
    rows = 0
    for _ in range(STUDENT_MAX_SCROLLS):
        tab.mouse.wheel(0, 30000)
        tab.wait_for_timeout(900)
        n = tab.eval_on_selector_all("#content tbody tr", "e => e.length")
        if n == rows:
            tab.wait_for_timeout(1200)                      # one more look: the next 50 may be slow
            if tab.eval_on_selector_all("#content tbody tr", "e => e.length") == rows:
                break
        rows = n
    return student_rows(tab.evaluate(JS_PEOPLE_ROWS))


def read_students(rd):
    """Read the students of every course inside the saved limit into data/students.json (courses read
    in the last day are skipped, so a stopped run carries on where it left off)."""
    try:
        with LOCK:
            limited = bool(SCOPE["codes"] or SCOPE["terms"])
        if not limited:
            return log("Set a limit first (Courses tab), so only the courses you care about are read.")
        courses = courses_payload()["list"]
        with LOCK:
            todo = [c for c in courses if not (STUDENTS["courses"].get(c["id"]) and time.time() - STUDENTS["courses"][c["id"]]["read"] < STUDENTS_MAX_AGE)]
        log(f"Reading the students of {len(todo)} courses ({len(courses) - len(todo)} read in the last day are skipped).")
        log("Method: each course's People page is rendered in a spare tab and scrolled to the end (50 people a load).")
        progress_start("Reading students", len(todo))
        tab, done = rd.page.context.new_page(), 0
        try:
            for i, course in enumerate(todo, 1):
                if STOP.is_set():
                    return log("Stopped. What was read is kept.")
                with LOCK:
                    STUDENTS["note"] = f"{i}/{len(todo)} {course['name'][:34]}"
                rd.pause()
                log(f"[{i}/{len(todo)}] {course['name'][:60]}: reading the People page...")
                t0 = time.time()
                try:
                    studs = read_course_students(rd, tab, course["id"])
                except Exception as e:
                    log(f"    skipped: {e}")
                    progress_done()
                    continue
                with LOCK:
                    STUDENTS["courses"][course["id"]] = {"read": time.time(), "students": studs}
                    STUDENTS["by_id"] = build_index({c: v["students"] for c, v in STUDENTS["courses"].items()})
                    STUDENTS.update(updated=time.time(), version=STUDENTS["version"] + 1)
                done += 1
                if done % 5 == 0:
                    save_students()
                progress_done()
                log(f"    {len(studs)} students ({sum(bool(x['number']) for x in studs)} with a 9-digit number) in {time.time() - t0:.0f} s")
        finally:
            tab.close()
        save_students()
        with LOCK:
            people = len(STUDENTS["by_id"])
        log(f"Done. {done} courses read; {people} different students in all.")
    finally:
        with LOCK:
            STUDENTS.update(reading=False, note="")
        progress_end()


def save_courses():
    with LOCK:
        d = {k: COURSES[k] for k in ("updated", "list", "accounts", "admin", "admin_for")}
    DATA.mkdir(exist_ok=True)
    COURSES_FILE.write_text(json.dumps(d), encoding="utf-8")


def want_courses(force=False):
    """True (once) if a refresh should be queued now."""
    with LOCK:
        stale = force or not COURSES["list"] or time.time() - COURSES["updated"] > COURSES_MAX_AGE
        if not stale or COURSES["refreshing"] or BUSY.is_set():
            return False
        COURSES["refreshing"], COURSES["manual"] = True, bool(force)
        return True


JS_ADMIN_ROWS = """() => [...document.querySelectorAll('#content tr')].map(tr => {
  const a = [...tr.querySelectorAll('a')].find(x => /^\\/courses\\/\\d+$/.test(x.getAttribute('href') || ''));
  if (!a) return null;
  const c = [...tr.children].map(td => td.innerText.replace(/\\s+/g, ' ').trim());
  return {href: a.getAttribute('href'), name: a.textContent.trim(), status: c[0] || '', sis: c[2] || '', term: c[3] || ''};
}).filter(Boolean)"""
JS_ADMIN_NEXT = """() => { const b = [...document.querySelectorAll('#content button')].find(x => /next page/i.test(x.textContent));
  if (!b || b.disabled || b.getAttribute('aria-disabled') === 'true') return false; b.click(); return true; }"""


def admin_courses(rows):
    """Course dicts, shaped like the ones from /courses, from the rows of an admin account's course list."""
    out = []
    for r in rows:
        m = re.match(r"^/courses/(\d+)$", r.get("href") or "")
        name = " ".join((r.get("name") or "").split())
        if m and name:
            term = r.get("term") or ""
            out.append({"id": m.group(1), "name": name, "nick": "", "term": term, "role": "Admin",
                        "pub": (r.get("status") or "").lower().startswith("published"),
                        "section": "admin", "year": course_year(name, term)})
    return out


def admin_search(rd, tab, acct, word, found):
    """Let Canvas's own course search for `word` in one account and read every page of its answer."""
    tab.goto(f"{rd.base}/accounts/{acct['id']}?search_term={quote(word)}", wait_until="domcontentloaded")
    try:
        tab.wait_for_selector('#content tr a[href^="/courses/"]', timeout=10000)
    except Exception:
        return                                   # nothing matches in this account
    for page in range(ADMIN_MAX_PAGES):
        if STOP.is_set():
            return
        rows = tab.evaluate(JS_ADMIN_ROWS)
        found.update({c["id"]: c for c in admin_courses(rows)})
        with LOCK:
            COURSES["note"] = f"{acct['name']}: {word}, page {page + 1} ({len(found)} courses)"
        if not rows or not tab.evaluate(JS_ADMIN_NEXT):
            return
        try:
            tab.wait_for_function(
                """first => { const a = document.querySelector('#content tr a[href^="/courses/"]');
                              return a && a.getAttribute('href') !== first; }""",
                arg=rows[0]["href"], timeout=6000)
        except Exception:
            return                               # the page did not change: that was the last one
        rd.pause()


def find_admin_courses(rd):
    """The courses of your admin accounts that match the saved limit, including ones you are not
    enrolled on. Canvas draws those lists with JavaScript, so each search runs in a spare tab on
    Canvas's own admin page and we read what it shows (no /api/ request from here)."""
    try:
        with LOCK:
            scope, accounts = {k: list(v) for k, v in SCOPE.items()}, list(COURSES["accounts"] or [])
        # search by term when there is one (a year picks out far fewer courses than a code word like
        # LIFE, which also sits in titles); the code filter is applied to what comes back
        words = list(dict.fromkeys(t.replace("-", "") for t in scope["terms"])) or scope["codes"]
        if not words:
            return log("Set a limit first (Code or Term), so only the courses you care about are searched for.")
        if not accounts:
            return log("No admin accounts known yet: press Refresh to look them up.")
        log(f"Searching {len(accounts)} admin account(s) for: {scope_text(scope)}.")
        found, tab = {}, rd.page.context.new_page()
        progress_start("Finding admin courses", len(accounts) * len(words), "searches")
        try:
            for acct in accounts:
                for word in words:
                    if STOP.is_set():
                        return log("Stopped.")
                    before, t0 = len(found), time.time()
                    log(f"Searching {acct['name']} for {word}...")
                    admin_search(rd, tab, acct, word, found)
                    progress_done()
                    log(f"    {len(found) - before} courses read in {time.time() - t0:.0f} s")
                    rd.pause()
        finally:
            tab.close()
        keep = [c for c in found.values() if in_scope(c, scope)]
        with LOCK:
            mine = {c["id"] for c in COURSES["list"]}
            COURSES.update(admin=keep, admin_for=scope_text(scope), version=COURSES["version"] + 1)
        save_courses()
        log(f"{len(keep)} courses match the limit ({sum(c['id'] not in mine for c in keep)} not on your own list).")
    finally:
        with LOCK:
            COURSES.update(finding=False, note="")
        progress_end()


def refresh_courses(rd):
    """Read the ordinary /courses page and keep name, term and role for each course."""
    try:
        log("Reading your course list...")
        courses = parse_courses(rd.get(PATH_COURSES))
        if not courses:
            return log("No courses found on that page: has its layout changed?")
        with LOCK:
            accounts, look = COURSES["accounts"], COURSES["manual"] or COURSES["accounts"] is None
        if look:
            try:
                accounts = discover_accounts(rd)
                log(f"{len(accounts)} admin account(s) found.")
            except Exception as e:
                log(f"Could not read your admin accounts: {e}")
        with LOCK:
            COURSES.update(list=courses, updated=time.time(), accounts=accounts, version=COURSES["version"] + 1)
        save_courses()
        cur = sum(c["section"] == "current" for c in courses)
        log(f"{len(courses)} courses ({cur} current, {len(courses) - cur} past).")
    finally:
        with LOCK:
            COURSES["refreshing"] = False


JS_ASSIGNMENT_LINKS = """() => [...document.querySelectorAll('a[href*="/assignments/"]')].map(a => {
  const row = a.closest('.ig-row, li.assignment, li');
  const t = row && row.querySelector('.assignment-date-due time[datetime]');
  return [a.getAttribute('href'), a.textContent.trim(), /multiple/i.test(row ? row.innerText : ''),
          !!(row && row.querySelector('.icon-quiz')), t ? t.getAttribute('datetime') : '']; })"""
RE_ASSIGNMENT_HREF = re.compile(r"/courses/\d+/assignments/(\d+)$")                # a plain assignment link, relative or full
RE_NEW_QUIZ = re.compile(r"/courses/\d+/assignments/(\d+)/edit\?quiz_lti")           # New Quizzes are quizzes: out of scope


def list_assignments(rd, tab, cid):
    """{assignment id: {title, multi, due}} for a course, quizzes left out; multi: Canvas shows "Multiple Dates" on it (it has overrides);
    due: its own due date (ISO, UTC) or "". Canvas draws that list with JavaScript, so let it render
    on the ordinary /assignments page in a spare tab and read the links (no /api/ request from here)."""
    env = extract_env(rd.get(PATH_ASSIGNMENTS.format(c=cid))) or {}
    if env.get("HAS_ASSIGNMENTS") is False:
        return {}                                   # Canvas says there are none: skip the wait
    tab.goto(f"{rd.base}{PATH_ASSIGNMENTS.format(c=cid)}", wait_until="domcontentloaded")
    try:
        tab.wait_for_selector(".ig-row", timeout=10000)       # not the first assignment link: that can be a hidden Syllabus link
    except Exception:
        return {}
    # the rows draw first and their dates ("Multiple Dates") a moment later: wait until the list stops changing
    size = -1
    for _ in range(20):
        now = tab.evaluate("() => [...document.querySelectorAll('.ig-row, li.assignment')].reduce((n, r) => n + r.innerText.length, 0)")
        if now == size and now > 0:
            break
        size = now
        tab.wait_for_timeout(500)
    links = tab.evaluate(JS_ASSIGNMENT_LINKS)
    quizzes = {m.group(1) for href, _, _, _, _ in links for m in [RE_NEW_QUIZ.search(href or "")] if m}
    quizzes |= {m.group(1) for href, _, _, quiz, _ in links if quiz for m in [RE_ASSIGNMENT_HREF.search(href or "")] if m}
    found = {}
    for href, text, multi, _, due in links:
        m = RE_ASSIGNMENT_HREF.search(href or "")
        if m and m.group(1) not in quizzes:
            old = found.get(m.group(1), {"title": "", "multi": False, "due": ""})
            found[m.group(1)] = {"title": max(old["title"], " ".join(text.split()), key=len),
                                 "multi": old["multi"] or multi, "due": old["due"] or due}
    return found


def deadline_rows(found):
    """The assignments of one course that have a deadline (a due date, or several), as stored."""
    return sorted(({"id": a, "title": i["title"], "due": i.get("due", ""), "multi": i["multi"]}
                   for a, i in found.items() if i.get("due") or i["multi"]), key=lambda r: (r["due"] or "~", r["title"]))


def store_assignments(cid, found):
    with LOCK:
        ASSIGN["courses"][cid] = {"read": time.time(), "assignments": deadline_rows(found)}
        ASSIGN.update(updated=time.time(), version=ASSIGN["version"] + 1)


def load_assignments():
    try:
        d = json.loads(ASSIGN_FILE.read_text(encoding="utf-8"))
        with LOCK:
            ASSIGN.update(courses=d["courses"], updated=d["updated"], version=int(time.time()))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass


def save_assignments():
    with LOCK:
        d = {"updated": ASSIGN["updated"], "courses": ASSIGN["courses"]}
    DATA.mkdir(exist_ok=True)
    ASSIGN_FILE.write_text(json.dumps(d), encoding="utf-8")


def find_assignments(query="", limit=ASSIGN_HITS, now=None):
    """Assignments with deadlines in the courses inside the limit whose title or course name has every word of the query:
    coming deadlines first (soonest first), then past ones (latest first), then those with several dates and none of their own."""
    words = query.lower().split()
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    courses = {c["id"]: c["name"] for c in courses_payload()["list"]}
    with LOCK:
        stored = {cid: v["assignments"] for cid, v in ASSIGN["courses"].items() if cid in courses}
    total, upcoming, past, rest = 0, [], [], []
    for cid, items in stored.items():
        for a in items:
            total += 1
            if all(w in (a["title"] + " " + courses[cid]).lower() for w in words):
                h = {"course_id": cid, "course_name": courses[cid], "id": a["id"], "title": a["title"],
                     "due": a["due"], "multi": a["multi"]}
                (rest if not a["due"] else upcoming if a["due"][:16] >= now else past).append(h)
    upcoming.sort(key=lambda h: (h["due"], h["title"]))
    past.sort(key=lambda h: (h["due"], h["title"]), reverse=True)
    matches = upcoming + past + rest
    return {"hits": matches[:limit], "matches": len(matches), "assignments": total, "read_courses": len(stored)}


def assignments_payload(query=""):
    p = find_assignments(query)
    with LOCK:
        p.update(updated=ASSIGN["updated"], reading=ASSIGN["reading"], note=ASSIGN["note"], version=ASSIGN["version"])
    return p


def read_assignments(rd):
    """The deadlines of every course inside the saved limit into data/assignments.json (courses read in the last day are
    skipped, so a stopped run carries on where it left off). The rendered /assignments page only: no /api/ request."""
    try:
        with LOCK:
            limited = bool(SCOPE["codes"] or SCOPE["terms"])
        if not limited:
            return log("Set a limit first (Courses tab), so only the courses you care about are read.")
        courses = courses_payload()["list"]
        with LOCK:                                      # an empty read is tried again
            todo = [c for c in courses if not (ASSIGN["courses"].get(c["id"], {}).get("assignments") and time.time() - ASSIGN["courses"][c["id"]]["read"] < ASSIGN_MAX_AGE)]
        log(f"Reading the assignments of {len(todo)} courses ({len(courses) - len(todo)} read in the last day are skipped).")
        log("Method: each course's Assignments page is rendered in a spare tab; quizzes are left out; a due date or 'Multiple Dates' counts as a deadline.")
        progress_start("Reading assignments", len(todo))
        tab, done = rd.page.context.new_page(), 0
        try:
            for i, course in enumerate(todo, 1):
                if STOP.is_set():
                    return log("Stopped. What was read is kept.")
                with LOCK:
                    ASSIGN["note"] = f"{i}/{len(todo)} {course['name'][:34]}"
                rd.pause()
                log(f"[{i}/{len(todo)}] {course['name'][:60]}: reading the Assignments page...")
                t0 = time.time()
                try:
                    found = list_assignments(rd, tab, course["id"])
                except Exception as e:
                    log(f"    skipped: {e}")
                    progress_done()
                    continue
                store_assignments(course["id"], found)
                done += 1
                if done % 5 == 0:
                    save_assignments()
                progress_done()
                log(f"    {len(found)} assignments (quizzes left out), {len(deadline_rows(found))} with a deadline, "
                    f"{sum(1 for a in found.values() if a['multi'])} with multiple dates, in {time.time() - t0:.0f} s")
        finally:
            tab.close()
        save_assignments()
        with LOCK:
            total = sum(len(v["assignments"]) for v in ASSIGN["courses"].values())
        log(f"Done. {done} courses read; {total} assignments with a deadline in all.")
    finally:
        with LOCK:
            ASSIGN.update(reading=False, note="")
        progress_end()


def sweep(rd):
    """Individual-student overrides in every course inside the saved limit (your own and admin ones),
    one row per student, each set against the assignment's own dates."""
    rows, tab = [], None
    try:
        with LOCK:
            limited = bool(SCOPE["codes"] or SCOPE["terms"])
        if not limited:
            return log("Set a limit first (Courses tab), so only the courses you care about are swept.")
        courses = courses_payload()["list"]
        log(f"Sweeping {len(courses)} courses inside your limit ({scope_text(SCOPE)}).")
        log("Method: read each course's Assignments page, then open the edit page of every assignment marked "
            f"'Multiple Dates' ({EDIT_AT_ONCE} at a time) and read its overrides. Read-only: nothing is changed in Canvas.")
        progress_start("Sweep", len(courses))
        tab = rd.page.context.new_page()
        done = 0
        for i, course in enumerate(courses, 1):
            if STOP.is_set():
                return log("Stopped.")
            rd.pause()
            before, t0 = len(rows), time.time()
            log(f"[{i}/{len(courses)}] {course['name'][:60]}")
            try:
                assignments = list_assignments(rd, tab, course["id"])
                store_assignments(course["id"], assignments)          # the same read feeds the Assignments tab
                todo = {a: i for a, i in assignments.items() if i["multi"] or not ONLY_MULTIPLE_DATES}
                log(f"    {len(assignments)} assignments (quizzes left out), {len(todo)} marked Multiple Dates"
                    + (f": reading {len(todo)} edit page{'s' if len(todo) != 1 else ''}" if todo else ""))
                for j in range(0, len(todo), EDIT_AT_ONCE * 2):
                    if STOP.is_set():
                        return log("Stopped.")
                    batch = list(todo)[j:j + EDIT_AT_ONCE * 2]
                    pages = rd.get_many(PATH_EDIT.format(c=course["id"], a=a) for a in batch)
                    for aid, html in zip(batch, pages):
                        new = extension_rows(course, aid, todo[aid]["title"], extract_env(html) or {})
                        rows += new
                        for line in override_notes(todo[aid]["title"], new):
                            log(line)
                    rd.pause()
            except (RuntimeError, ValueError) as e:
                log(f"    skipped: {e}")
                progress_done()
                continue
            done += 1
            progress_done()
            n_ov = len({r["override_id"] for r in rows[before:]})
            log(f"    done in {time.time() - t0:.0f} s: {n_ov} override{'' if n_ov == 1 else 's'} naming students, "
                f"{len(rows) - before} student rows")
        ext = sum(1 for r in rows if r["is_extension"])
        log(f"Done. {done} courses read; {len(rows)} student rows ({ext} later than the assignment's own dates).")
    finally:
        progress_end()
        if tab:
            tab.close()
        save_assignments()
        if rows:
            DATA.mkdir(exist_ok=True)
            with RESULTS.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, COLUMNS)
                w.writeheader()
                w.writerows(rows)
            log(f"Saved {RESULTS}")


def plan_steps(arg):
    """The ticked steps of a sync, in the order they run. The sweep reads every course's assignment list anyway,
    so ticking both Assignments and Extensions reads those pages once."""
    want = {k for k in arg if isinstance(k, str)} if isinstance(arg, list) else set()
    keys = [k for k, _ in SYNC_STEPS if k in want]
    if "extensions" in keys and "assignments" in keys:
        keys.remove("assignments")
    return keys


def _flag(d, **kw):
    with LOCK:
        d.update(kw)


def run_sync(rd):
    """Run the steps in SYNC["keys"] one after another; Stop ends the whole run."""
    keys, names = list(SYNC["keys"]), dict(SYNC_STEPS)
    steps = {"courses": lambda: (_flag(COURSES, refreshing=True, manual=True), refresh_courses(rd)),
             "admin": lambda: (_flag(COURSES, finding=True), find_admin_courses(rd)),
             "assignments": lambda: (_flag(ASSIGN, reading=True), read_assignments(rd)),
             "extensions": lambda: sweep(rd),
             "students": lambda: (_flag(STUDENTS, reading=True), read_students(rd))}
    t0 = time.time()
    try:
        log("Sync: " + ", ".join(names[k] for k in keys) + ".")
        for n, key in enumerate(keys, 1):
            if STOP.is_set():
                return log("Stopped.")
            _flag(SYNC, step=n, started=time.time())
            log(f"Step {n} of {len(keys)}: {names[key]}")
            try:
                steps[key]()
            except Exception as e:
                log(f"Error in {names[key]}: {e}")
        elapsed = time.time() - t0
        log(f"Sync finished in {elapsed / 60:.0f} min." if elapsed >= 90 else f"Sync finished in {elapsed:.0f} s.")
    finally:
        _flag(SYNC, step=0, keys=[])


# ---- control panel: drawn on Canvas pages inside the audit window ---------------
# panel.js is injected into every page load; it only draws itself in the top frame of
# the Canvas host. It talks to this program through one Playwright binding
# (window.__audit), which refuses any caller that is not the top frame of that host.
PANEL_FILE = Path(__file__).parent / "panel.js"   # the sidebar: edit it, and --dev swaps it in live

COMMANDS = ("probe", "run")


# Pages on Canvas run third-party scripts, and a Playwright binding is visible to all of them. So every
# call must also carry a secret made fresh on each run, which only the sidebar's own code holds.
TOKEN = secrets.token_hex(16)


def token_ok(given):
    return isinstance(given, str) and secrets.compare_digest(given.encode(), TOKEN.encode())


def trusted_frame(frame_url, is_top, host):
    """Only the top frame of the Canvas host may drive the program."""
    return bool(is_top) and urlparse(frame_url or "").netloc == host


def render_panel(host, font=b"", sketch=b"", source=None, token=None, inter=(b"", b"")):
    """The panel script for one Canvas host, with the fonts (Cormorant for display, Inter 400 and 500 for lists) and sketch inlined as data."""
    js = PANEL_FILE.read_text(encoding="utf-8") if source is None else source
    return (js.replace("__HOST__", json.dumps(host))
            .replace("__TOKEN__", json.dumps(TOKEN if token is None else token))
            .replace("__FONT__", base64.b64encode(font).decode())
            .replace("__INTER400__", base64.b64encode(inter[0]).decode())
            .replace("__INTER500__", base64.b64encode(inter[1]).decode())
            .replace("__SKETCH__", base64.b64encode(sketch).decode()))


def read_asset(name):
    p = ASSETS / name
    return p.read_bytes() if p.exists() else b""


def swap_panel(ctx, host):
    """Register the current panel for future page loads and swap it into open Canvas tabs."""
    js = render_panel(host, read_asset("cormorant-garamond-latin.woff2"), read_asset("lighthouse.webp"),
                      inter=(read_asset("inter-latin-400-normal.woff2"), read_asset("inter-latin-500-normal.woff2")))
    ctx.add_init_script(js)
    live = js.strip().rstrip(";")
    for pg in ctx.pages:
        try:
            if urlparse(pg.url).netloc == host:
                pg.evaluate(live)
        except Exception as e:
            log(f"Could not refresh a tab: {e}")


def install_panel(ctx, base):
    host = urlparse(base).netloc

    def gate(source, token=None, op=None, arg=None):
        frame = source["frame"]
        if not trusted_frame(frame.url, frame.parent_frame is None, host) or not token_ok(token):
            return None
        if op == "poll":
            try:
                start = max(0, int(arg or 0))
            except (TypeError, ValueError):
                start = 0
            with LOCK:
                lines, nxt = LOG[start:], len(LOG)
                cv, refreshing = COURSES["version"], COURSES["refreshing"]
                finding, note = COURSES["finding"], COURSES["note"]
                reading, snote, sv = STUDENTS["reading"], STUDENTS["note"], STUDENTS["version"]
                areading, anote, av = ASSIGN["reading"], ASSIGN["note"], ASSIGN["version"]
                prog = progress_snapshot()
            return {"lines": lines, "next": nxt, "busy": BUSY.is_set(), "csv": RESULTS.exists(),
                    "cv": cv, "refreshing": refreshing, "finding": finding, "note": note,
                    "reading": reading, "snote": snote, "sv": sv, "areading": areading, "anote": anote, "av": av, "progress": prog}
        if op in ("courses", "refresh"):
            if want_courses(force=(op == "refresh")):
                CMDS.put(("courses", source["page"]))
            return courses_payload()
        if op == "scope":
            set_scope(arg)
            return courses_payload()
        if op == "students":
            return students_payload(arg if isinstance(arg, str) else "")
        if op == "student":
            return student_detail(arg)
        if op == "students_read":
            with LOCK:
                start = not STUDENTS["reading"] and not ASSIGN["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if start:
                    STUDENTS["reading"] = True
            if start:
                CMDS.put(("students", source["page"]))
            else:
                log("Busy: wait for the current task or press Stop.")
            return students_payload()
        if op == "sync":
            keys = plan_steps(arg)
            with LOCK:
                free = not STUDENTS["reading"] and not ASSIGN["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if keys and free:
                    SYNC.update(keys=keys, step=0)
            if not keys:
                log("Nothing ticked: choose what to sync first.")
            elif not free:
                log("Busy: wait for the current task or press Stop.")
            else:
                CMDS.put(("sync", source["page"]))
            return None
        if op == "assignments":
            return assignments_payload(arg if isinstance(arg, str) else "")
        if op == "assignments_read":
            with LOCK:
                start = not STUDENTS["reading"] and not ASSIGN["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if start:
                    ASSIGN["reading"] = True
            if start:
                CMDS.put(("assignments", source["page"]))
            else:
                log("Busy: wait for the current task or press Stop.")
            return assignments_payload()
        if op == "admin":
            with LOCK:
                start = not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if start:
                    COURSES["finding"] = True
            if start:
                CMDS.put(("admin", source["page"]))
            else:
                log("Busy: wait for the current task or press Stop.")
            return courses_payload()
        if op in COMMANDS:
            if BUSY.is_set():
                log("Busy: wait for the current task or press Stop.")
            else:
                CMDS.put((op, source["page"]))
        elif op == "stop":
            STOP.set()
        elif op == "clear":
            RESULTS.unlink(missing_ok=True)
            log("Results cleared.")
        elif op == "csv":
            return RESULTS.read_text(encoding="utf-8") if RESULTS.exists() else None
        return None

    ctx.expose_binding("__audit", gate)       # before the script that calls it
    swap_panel(ctx, host)


# ---- development mode (--dev) --------------------------------------------------
# Chrome runs as its own program with the audit profile, so restarting this program
# leaves the window and its Canvas login alone. Chrome then listens for this program
# on 127.0.0.1:DEV_PORT: any program on this computer could use that port to drive the
# browser (and your Canvas session). That is why it is only ever on with --dev.
RESTART = 75
CHROME_FLAGS = []        # extra Chrome flags (tests add --headless=new)
CHROME_PATHS = (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                r"%LocalAppData%\Google\Chrome\Application\chrome.exe")


def parse_args(argv):
    """(canvas_url, dev) or None. --dev is never the default."""
    args = [a for a in argv if a != "--dev"]
    if len(args) != 1 or not args[0].startswith("https://"):
        return None
    return args[0].rstrip("/"), len(args) != len(argv)


def cdp_url():
    return f"http://127.0.0.1:{DEV_PORT}"


def cdp_up():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never via a proxy
        with opener.open(cdp_url() + "/json/version", timeout=1) as r:
            return r.status == 200
    except OSError:
        return False


def start_dev_chrome(base):
    exe = next((p for p in map(os.path.expandvars, CHROME_PATHS) if os.path.exists(p)), None)
    exe = exe or shutil.which("chrome")
    if not exe:
        raise RuntimeError("Chrome not found.")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([exe, f"--remote-debugging-port={DEV_PORT}", f"--user-data-dir={PROFILE}",
                      "--no-first-run", "--no-default-browser-check", *CHROME_FLAGS, base],
                     creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if cdp_up():
            return
        time.sleep(0.5)
    raise RuntimeError("Chrome did not open its debugging port. If a Lighthouse window is already "
                       "open from a run without --dev, close it and try again.")


def stamps(paths):
    return {str(p): p.stat().st_mtime_ns for p in paths if p.exists()}


def supervise():
    """Run the program as a child; restart it when it asks to (audit.py changed)."""
    me = Path(__file__).resolve()
    cmd = [sys.executable, str(me), *sys.argv[1:]]
    env = dict(os.environ, AUDIT_CHILD="1")
    while True:
        code = subprocess.call(cmd, env=env)
        if code == RESTART:
            print("audit.py changed: restarting...", flush=True)
            continue
        if code == 0:
            return 0
        print(f"Stopped with an error (exit {code}). Fix audit.py and save to retry.", flush=True)
        seen = stamps([me])
        while stamps([me]) == seen:
            time.sleep(1)


def main():
    parsed = parse_args(sys.argv[1:])
    if not parsed:
        sys.exit(__doc__)
    base, dev = parsed
    if dev and not os.environ.get("AUDIT_CHILD"):
        sys.exit(supervise())
    host = urlparse(base).netloc
    from playwright.sync_api import sync_playwright

    PROFILE.mkdir(parents=True, exist_ok=True)
    load_courses()
    load_scope()
    load_students()
    load_assignments()
    if dev:    # lets a local test script talk to the sidebar's binding; dev mode already opens the debug port
        (DATA / "dev_token").write_text(TOKEN, encoding="utf-8")
    with sync_playwright() as p:
        if dev:
            if not cdp_up():
                start_dev_chrome(base)
            browser = p.chromium.connect_over_cdp(cdp_url())
            ctx = browser.contexts[0]
            log("Dev mode: attached to Chrome. The sidebar updates when panel.js is saved, "
                "and audit.py restarts itself when it changes.")
        else:
            opts = dict(user_data_dir=str(PROFILE), headless=False, no_viewport=True)
            try:
                ctx = p.chromium.launch_persistent_context(channel="chrome", **opts)
            except Exception as e:  # no installed Chrome: fall back to Playwright's Chromium
                log(f"Could not start installed Chrome ({e}); using bundled Chromium.")
                ctx = p.chromium.launch_persistent_context(**opts)
        install_panel(ctx, base)
        if not dev or not any(urlparse(pg.url).netloc == host for pg in ctx.pages):
            (ctx.pages[0] if ctx.pages else ctx.new_page()).goto(base)
        log("Log in to Canvas in the browser window; the Lighthouse sidebar appears on Canvas pages.")

        front = lambda: [PANEL_FILE, *sorted(ASSETS.glob("*"))]
        seen_front, seen_back, ticks = stamps(front()), stamps([Path(__file__)]), 0
        try:
            while True:
                try:
                    cmd, tab = CMDS.get_nowait()
                except queue.Empty:
                    if not ctx.pages:
                        raise RuntimeError("no window")
                    ctx.pages[0].wait_for_timeout(300)   # also keeps the browser connection serviced
                    ticks += 1
                    if dev and ticks % 3 == 0:
                        now = stamps(front())
                        if now != seen_front:
                            seen_front = now
                            swap_panel(ctx, host)
                            log("Sidebar updated.")
                        if stamps([Path(__file__)]) != seen_back:
                            sys.exit(RESTART)
                    continue
                STOP.clear()
                BUSY.set()
                try:
                    {"probe": probe, "run": sweep, "courses": refresh_courses,
                     "admin": find_admin_courses, "students": read_students, "assignments": read_assignments,
                     "sync": run_sync}[cmd](Reader(tab, base))
                except Exception as e:
                    log(f"Error: {e}")
                finally:
                    BUSY.clear()
        except Exception:
            log("Browser window closed. Exiting.")


if __name__ == "__main__":
    main()
