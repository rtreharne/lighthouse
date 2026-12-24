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
import io
import json
import os
import math
import queue
import random
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote, urlparse

_LIB = Path(__file__).parent / "lib"        # the installer bundle puts Playwright here (see tools/setup_bundle.py)
if _LIB.is_dir():
    sys.path.insert(0, str(_LIB))

# ---- settings (change here) --------------------------------------------------
START_YEAR = 26          # first year of the pair: 26 = 2026/27. None = any year.
PAUSE_MS = 600
EDIT_AT_ONCE = 3        # assignment edit pages fetched at the same time
ONLY_MULTIPLE_DATES = True   # open only the edit pages of assignments Canvas marks "Multiple Dates" (see CLAUDE.md)           # gap between page loads
ASSETS = Path(__file__).parent / "assets"
DEV_PORT = 9222          # --dev only: Chrome's debugging port, on 127.0.0.1
DATA = Path(__file__).parent / "data"
PROFILE = DATA / "profile"
SETTINGS_FILE = DATA / "settings.json"                # the Canvas address chosen in Settings; kept by Forget everything
SITE_FILE = DATA / "site.txt"                         # which Canvas site the files at the top of data/ belong to
SITES = DATA / "sites"                                # the files of the other sites, put away here while this one is in use
KEEP = {"profile", "sites", "settings.json", "site.txt", "dev_token", "lighthouse.log"}     # never moved or forgotten as site data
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
EXT_FILE = DATA / "extensions.json"                   # {"exempt": {assignment_id: true|false}}: the owner's own exemptions (local)
DEFAULT_DAYS = 7                                      # the default extension, in days; changed in Admin (settings.json)
ASSIGN_MAX_AGE = 24 * 3600                          # a course read within a day is not read again
ASSIGN_HITS = 60
SUBS_DIR = DATA / "submissions"                      # one JSON file per assignment (students, grades, rubric marks, comments)
MOD_DIR = DATA / "moderation"                        # per assignment: the drawn sample, ticks and notes (local, git-ignored)
SUBS_INDEX = SUBS_DIR / "index.json"                 # a small summary of each, so the panel need not open every file
SUBS = {"index": {}, "version": 0, "reading": False, "note": ""}
SUBS_MAX_AGE = 24 * 3600                             # an assignment read within a day is not read again by a sweep
SUBS_HITS = 80
SUBS_SKIP_ANONYMOUS = True                           # anonymously marked assignments are not de-anonymised
ONE = {"course": "", "assignment": ""}               # the assignment a single read was asked for
STUDENT_MAX_SCROLLS = 60          # People page scrolls per course (50 people each)
STUDENTS_MAX_AGE = 24 * 3600      # a course read more recently than this is not read again
STUDENTS_READ_V = 2               # bump when the People reader changes: courses read by an older reader are read again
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
              ("extensions", "Extensions"), ("submissions", "Submissions"), ("students", "Students"))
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


# Owner's decision, 2026-12-19: submissions (grades, rubric marks, comments) are only practical to read through Canvas's own
# GraphQL endpoint, so this program may send *read-only queries* there, from the list below and nothing else (no REST /api/
# paths, no mutations). check_query and the tests enforce it. Reader.get still refuses every /api/ path.
GRAPHQL_PATH = "/api/graphql"
GRAPHQL_JS = """async ([path, query, variables]) => {
  const tok = decodeURIComponent((document.cookie.split('; ').find(c => c.startsWith('_csrf_token=')) || '').split('=').slice(1).join('='));
  const r = await fetch(path, {method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRF-Token': tok},
    body: JSON.stringify({query, variables})});
  let body = null;
  try { body = await r.json(); } catch (e) {}
  return {status: r.status, url: r.url, body};
}"""
SUBS_PAGE = 50                                   # submissions per request (comments and rubric marks ride along)
QUERIES = {
    "assignment": """query($id: ID!) { assignment(id: $id) { _id name anonymizeStudents anonymousGrading
        moderatedGrading { enabled } hasRubric pointsPossible gradesPublished
        rubric { title pointsPossible criteria { _id description points } } } }""",
    "submissions": """query($id: ID!, $n: Int!, $c: String) { assignment(id: $id) {
        submissionsConnection(first: $n, after: $c, filter: {states: [submitted, graded, pending_review]}) {
          pageInfo { hasNextPage endCursor }
          nodes { _id attempt grade score gradedAt submittedAt late missing excused state gradingStatus
            user { _id name sisId loginId }
            commentsConnection(first: 50) { nodes { comment createdAt draft author { name } } }
            rubricAssessmentsConnection(first: 10) { nodes { score assessor { name }
              assessmentRatings { points comments description criterion { _id description points } } } } } } } }""",
}


def check_query(query):
    """Only a plain read-only query may go out."""
    if not re.match(r"\s*query\b", query) or re.search(r"\b(mutation|subscription)\b", query, re.I):
        raise ValueError("Refusing: only read-only queries may be sent.")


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

    def graphql(self, name, variables=None):
        """Run one of the read-only queries in QUERIES (by name) through Canvas's own GraphQL endpoint, from inside the
        Canvas page so it uses your session. Nothing else can be sent: the text comes from QUERIES, never from the caller."""
        query = QUERIES[name]                      # KeyError for anything not on the list
        check_query(query)
        if urlparse(self.page.url).netloc != self.host:
            raise RuntimeError("The browser tab is not on Canvas. Log in first, then retry.")
        r = self.page.evaluate(GRAPHQL_JS, [GRAPHQL_PATH, query, variables or {}])
        if r["status"] in (401, 403) or "/login" in (r.get("url") or ""):
            raise RuntimeError("Not logged in to Canvas, or not allowed to read this.")
        if r["status"] != 200 or not isinstance(r["body"], dict):
            raise RuntimeError(f"GraphQL {name}: HTTP {r['status']}")
        errors = r["body"].get("errors")
        if errors:
            raise RuntimeError(f"GraphQL {name}: " + str((errors[0] or {}).get("message", "error"))[:120])
        return r["body"].get("data") or {}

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


# ---- year groups (owner's request, 2026-12-24) --------------------------------------------------------------------
# The year group comes from the course code: BIOS1xx / LIFE1xx is Year 1, 2xx Year 2, 3xx Year 3, 4xx and up Masters.
# A student's year is the year of the courses they are enrolled on in the current term (the limit's term, else the newest
# term seen). It is a view filter, not part of the limit: Sync keeps reading everything inside the limit.
YEARS = (("1", "Year 1"), ("2", "Year 2"), ("3", "Year 3"), ("m", "Masters"))
VIEW = {"year": ""}
VIEW_FILE = DATA / "view.json"
RE_LEVEL = re.compile(r"[A-Za-z]{3,6}(\d)\d{2}(?!\d)")
_YEAR_CACHE = {"key": None, "map": {}}


def year_group(name):
    """'1', '2', '3' or 'm' from the course code (first digit of the number), '' when there is none."""
    m = RE_LEVEL.search(course_code(name))
    d = int(m.group(1)) if m else 0
    return "" if d == 0 else str(d) if d <= 3 else "m"


def year_label(y):
    return dict(YEARS).get(y, "")


def clean_year(v):
    v = str(v or "").strip().lower()
    return v if v in dict(YEARS) else ""


def load_view():
    try:
        y = clean_year(json.loads(VIEW_FILE.read_text(encoding="utf-8")).get("year"))
    except (OSError, ValueError, AttributeError):
        y = ""
    with LOCK:
        VIEW["year"] = y


def set_year(v):
    y = clean_year(v)
    with LOCK:
        VIEW["year"] = y
    DATA.mkdir(exist_ok=True)
    VIEW_FILE.write_text(json.dumps({"year": y}), encoding="utf-8")
    return y


def year_courses(courses, year=None):
    """The courses of one year group (the saved one by default); all of them when no year is chosen."""
    y = VIEW["year"] if year is None else year
    return [c for c in courses if year_group(c.get("name", "")) == y] if y else list(courses)


def student_years():
    """{canvas user id: {'1', ...}}: the year groups of the courses each student is enrolled on in the current term."""
    with LOCK:
        key = (STUDENTS["version"], tuple(SCOPE["terms"]), len(COURSES["list"]), len(COURSES["admin"]))
        if _YEAR_CACHE["key"] == key:
            return _YEAR_CACHE["map"]
        known = {c["id"]: c for c in COURSES["list"] + COURSES["admin"]}
        if SCOPE["terms"]:
            now = [t.replace("-", "").lower() for t in SCOPE["terms"]]
        else:
            seen = [t for c in known.values() for t in RE_YEAR.findall(c.get("name", ""))]
            now = [max(seen)] if seen else []
        cy = {}
        for cid, c in known.items():
            when = (" ".join(RE_YEAR.findall(c.get("name", ""))) + " " + c.get("term", "")).replace("-", "").lower()
            y = year_group(c.get("name", ""))
            if y and (not now or any(t in when for t in now)):
                cy[cid] = y
        out = {}
        for cid, v in STUDENTS["courses"].items():
            if cid in cy:
                for st in v.get("students") or []:
                    out.setdefault(st["id"], set()).add(cy[cid])
        _YEAR_CACHE.update(key=key, map=out)
        return out


def year_payload():
    with LOCK:
        y = VIEW["year"]
    return {"year": y, "years": [{"key": k, "label": l} for k, l in YEARS]}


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


def courses_view():
    """courses_payload for the sidebar: the same, narrowed to the chosen year group. Sync and the readers use courses_payload."""
    p = courses_payload()
    p["year"] = VIEW["year"]
    if VIEW["year"]:
        p["list"] = year_courses(p["list"])
    return p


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
  const st = tr.querySelector('.ic-status-label');      // "inactive", "pending invitation" and the like: not an active student
  return {id: a ? a.getAttribute('href').split('/').pop() : '', name: a ? a.innerText.replace(/\\s+/g, ' ').trim() : (c[1] || ''),
          login: c[2] || '', sis: c[3] || '', section: c[4] || '', role: c[5] || '', status: st ? st.innerText.replace(/\\s+/g, ' ').trim().slice(0, 40) : ''};
})"""


NAME_PARTICLES = {"van", "von", "de", "der", "den", "del", "della", "di", "da", "du", "le", "la", "el", "al", "bin", "ibn", "ter", "ten", "st", "mac", "o"}


def surname_first(name):
    """'Steven James Ditchfield (He/Him)' -> 'Ditchfield, Steven James'. The last word is taken as the surname, with any lower-case
    particle before it ('van der Berg'); a name that already has a comma, or a single word, is left alone. Pronouns in brackets are dropped.
    Canvas gives no separate surname on the People page, so a double-barrelled name written with a space is the one case this can get wrong."""
    n = " ".join(re.sub(r"\([^)]*\)", " ", name or "").split())
    if "," in n or " " not in n:
        return n
    words = n.split(" ")
    i = len(words) - 1
    while i > 1 and words[i - 1].lower().rstrip(".") in NAME_PARTICLES:
        i -= 1
    return " ".join(words[i:]) + ", " + " ".join(words[:i])


def student_rows(rows):
    """[{id, name, sis, number, section}] for the students among the rows of a People page.
    number is the 9-digit part of the SIS user ID (else of the login ID); '' if there is none."""
    out, seen = [], set()
    for r in rows:
        if not r.get("id") or r["id"] in seen or "student" not in (r.get("role") or "").lower():
            continue
        seen.add(r["id"])
        m = RE_NINE.search(r.get("sis") or "") or RE_NINE.search(r.get("login") or "")
        out.append({"id": r["id"], "name": surname_first(r.get("name") or ""),
                    "sis": r.get("sis") or "", "number": m.group(0) if m else "",
                    "section": r.get("section") or "", "status": r.get("status") or ""})
    return out


def extension_ids():
    """Canvas ids of students named on an extension in the last Sync (plus what Lighthouse has changed since), and those marked as having a plan."""
    rows = []
    if RESULTS.exists():
        with RESULTS.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f)]
    rows = apply_log_to_rows(rows, load_ext_log(), RESULTS.stat().st_mtime if RESULTS.exists() else 0, default_days())
    ids = set()
    for r in rows:
        try:
            later = float(r.get("lock_days") or 0) > 0
        except ValueError:
            later = False
        if later or r.get("is_extension") == "True":
            ids.add(str(r.get("student_canvas_id")))
    return ids | load_plans()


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


def find_students(index, query, limit=30, keep=None):
    """Students whose number contains the digits typed, or whose name contains every word typed (and pass `keep`, if given).
    An empty query lists everyone who passes `keep`, by surname."""
    q = (query or "").strip().lower()
    if not q:
        return sorted((e for e in index.values() if not keep or keep(e)), key=lambda e: (e["name"].lower(), e["id"]))[:limit]
    digits = q.replace(" ", "")
    words = q.split()
    hits = []
    for e in index.values():
        if keep and not keep(e):
            continue
        if digits.isdigit():
            if digits in e["number"]:
                hits.append((0 if e["number"].startswith(digits) else 1, e["name"].lower(), e))
        elif all(w in e["name"].lower() for w in words):
            first = e["name"].lower().startswith(words[0])
            hits.append((0 if first else 1, e["name"].lower(), e))
    hits.sort(key=lambda h: h[:2])
    return [h[2] for h in hits[:limit]]


def students_payload(query="", ext=""):
    """What the Students tab shows: matches for the query, and how much has been read so far."""
    with LOCK:
        index, n_courses = STUDENTS["by_id"], len(STUDENTS["courses"])
        p = {"people": len(index), "read_courses": n_courses, "updated": STUDENTS["updated"],
             "reading": STUDENTS["reading"], "note": STUDENTS["note"], "version": STUDENTS["version"]}
        y = VIEW["year"]
    sy = student_years()
    have = extension_ids() if ext in ("yes", "no") else set()
    def keep(e):
        return (not y or y in sy.get(e["id"], ())) and (ext not in ("yes", "no") or (e["id"] in have) == (ext == "yes"))
    with LOCK:
        hits = find_students(index, query, limit=1000, keep=keep)
    if y:
        p["people"] = sum(1 for e in index.values() if y in sy.get(e["id"], ()))
        p["year"] = y
    p["ext"] = ext if ext in ("yes", "no") else ""
    p["matches"] = len(hits)
    marked = load_plans()
    ids = extension_ids()
    p["hits"] = [{"id": e["id"], "name": e["name"], "number": e["number"], "courses": len(e["courses"]), "ext": e["id"] in ids, "plan": e["id"] in marked,
                  "years": ", ".join(year_label(k) for k, _ in YEARS if k in sy.get(e["id"], ()))} for e in hits]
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
                "term": known.get(cid, {}).get("term", ""), "section": sections.get(cid, ""),
                "group": year_label(year_group(known.get(cid, {}).get("name", "")))}
               for cid in e["courses"]]
    extensions, swept = [], RESULTS.exists()
    if swept:
        with RESULTS.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        rows = apply_log_to_rows(rows, load_ext_log(), RESULTS.stat().st_mtime, default_days())      # what Lighthouse has changed since the Sync counts too
        for r in rows:
            if str(r.get("student_canvas_id")) == sid:
                r.setdefault("course_name", known.get(str(r.get("course_id")), {}).get("name", ""))
                extensions.append({k: r.get(k, "") or "" for k in ("course_id", "assignment_id", "course_name", "assignment_title",
                                                                    "base_due", "due", "due_days", "lock_days", "shared_with", "is_extension")})
                if not extensions[-1]["course_name"]:
                    extensions[-1]["course_name"] = known.get(str(r.get("course_id")), {}).get("name", "")
    sy = student_years().get(sid, set())
    return {"id": sid, "name": e["name"], "number": e["number"], "sis": e["sis"], "courses": courses, "plan": sid in load_plans(), "excluded": sid in load_excluded(), "removable": len(student_extension_targets(sid)), "can_write": writes_allowed(SITE["host"]), "host": SITE["host"],
            "extensions": extensions, "swept": swept, "years": [year_label(k) for k, _ in YEARS if k in sy]}


def load_students():
    try:
        d = json.loads(STUDENTS_FILE.read_text(encoding="utf-8"))
        for v in d["courses"].values():                              # older reads kept the name as Canvas shows it
            for st in v["students"]:
                st["name"] = surname_first(st["name"])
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
    try:
        tab.mouse.move(600, 400)                            # over the content, not the header
    except Exception:
        pass
    for _ in range(STUDENT_MAX_SCROLLS):
        tab.mouse.wheel(0, 30000)
        # Canvas's drawer layout scrolls inside #drawer-layout-content, which a wheel can miss: scroll it directly too
        tab.evaluate("() => { for (const e of [document.scrollingElement, document.querySelector('#drawer-layout-content')]) if (e) e.scrollTop = e.scrollHeight; }")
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
            todo = [c for c in courses if not (STUDENTS["courses"].get(c["id"]) and STUDENTS["courses"][c["id"]].get("v") == STUDENTS_READ_V and time.time() - STUDENTS["courses"][c["id"]]["read"] < STUDENTS_MAX_AGE)]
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
                    STUDENTS["courses"][course["id"]] = {"read": time.time(), "v": STUDENTS_READ_V, "students": studs}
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
    courses = {c["id"]: c["name"] for c in year_courses(courses_payload()["list"])}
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


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    for attempt in range(8):                       # on Windows an antivirus or indexer can hold the new file for a moment
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 7:
                raise
            time.sleep(0.1 * (attempt + 1))


def load_submissions_index():
    try:
        d = json.loads(SUBS_INDEX.read_text(encoding="utf-8"))
        with LOCK:
            SUBS.update(index=d, version=int(time.time()))
    except (OSError, ValueError, TypeError):
        pass


def parse_submission(node):
    """One submission as stored: who, grade, who marked it (the rubric assessors), comments, rubric marks."""
    u = node.get("user") or {}
    sis = u.get("sisId") or ""
    m = RE_NINE.search(sis) or RE_NINE.search(u.get("loginId") or "")
    comments = [{"author": (c.get("author") or {}).get("name") or "", "at": c.get("createdAt") or "",
                 "draft": bool(c.get("draft")), "text": c.get("comment") or ""}
                for c in (node.get("commentsConnection") or {}).get("nodes") or []]
    marks, assessors = [], []
    for ra in (node.get("rubricAssessmentsConnection") or {}).get("nodes") or []:
        who = (ra.get("assessor") or {}).get("name") or ""
        if who and who not in assessors:
            assessors.append(who)
        for r in ra.get("assessmentRatings") or []:
            cr = r.get("criterion") or {}
            marks.append({"assessor": who, "assessment_score": ra.get("score"), "criterion": cr.get("description") or "",
                          "criterion_points": cr.get("points"), "points": r.get("points"),
                          "rating": r.get("description") or "", "comment": r.get("comments") or ""})
    return {"id": node.get("_id") or "", "user_id": u.get("_id") or "", "name": surname_first(u.get("name") or ""),
            "number": m.group(0) if m else "", "sis": sis, "attempt": node.get("attempt"),
            "grade": node.get("grade"), "score": node.get("score"), "graded_at": node.get("gradedAt") or "",
            "submitted_at": node.get("submittedAt") or "", "late": bool(node.get("late")), "missing": bool(node.get("missing")),
            "excused": bool(node.get("excused")), "state": node.get("state") or "", "grading_status": node.get("gradingStatus") or "",
            "assessors": assessors, "comments": comments, "marks": marks}


def submissions_summary(subs):
    return {"n": len(subs), "graded": sum(1 for x in subs if x["grade"] is not None),
            "with_rubric": sum(1 for x in subs if x["marks"]), "comments": sum(len(x["comments"]) for x in subs),
            "graders": len({a for x in subs for a in x["assessors"]})}


def read_assignment_submissions(rd, course, aid, title):
    """Read every submission of one assignment (grade, rubric marks, comments, assessor names) into
    data/submissions/<id>.json. Returns the summary, or None if stopped. Read-only queries only."""
    meta = (rd.graphql("assignment", {"id": aid}).get("assignment") or {})
    if not meta:
        raise RuntimeError("assignment not found")
    entry = {"course_id": course["id"], "course_name": course["name"], "title": title or meta.get("name") or "",
             "read_at": time.time(), "skipped": ""}
    if SUBS_SKIP_ANONYMOUS and (meta.get("anonymizeStudents") or meta.get("anonymousGrading")):
        entry.update(skipped="anonymous marking", n=0, graded=0, with_rubric=0, comments=0, graders=0)
    else:
        subs, cursor = [], None
        for _ in range(200):
            d = (rd.graphql("submissions", {"id": aid, "n": SUBS_PAGE, "c": cursor}).get("assignment") or {}).get("submissionsConnection") or {}
            subs += [parse_submission(n) for n in d.get("nodes") or []]
            page = d.get("pageInfo") or {}
            if not page.get("hasNextPage"):
                break
            if STOP.is_set():
                return None
            cursor = page.get("endCursor")
            rd.pause()
        entry.update(submissions_summary(subs))
        entry["moderated"] = bool((meta.get("moderatedGrading") or {}).get("enabled"))
        write_json(SUBS_DIR / f"{aid}.json", dict(entry, assignment_id=aid, points=meta.get("pointsPossible"),
                                                  rubric=meta.get("rubric"), submissions=subs))
    with LOCK:
        SUBS["index"][aid] = entry
        SUBS["version"] += 1
        snapshot = dict(SUBS["index"])
    write_json(SUBS_INDEX, snapshot)
    return entry


def submission_line(entry):
    if entry["skipped"]:
        return f"skipped ({entry['skipped']})"
    return (f"{entry['n']} submissions, {entry['graded']} graded, {entry['with_rubric']} with rubric marks, "
            f"{entry['comments']} comments, {entry['graders']} assessor name{'' if entry['graders'] == 1 else 's'}")


def read_one_submissions(rd):
    """The single assignment in ONE: all its submissions."""
    cid, aid = ONE["course"], ONE["assignment"]
    try:
        with LOCK:
            course = next((c for c in COURSES["list"] + COURSES["admin"] if c["id"] == cid), {"id": cid, "name": f"Course {cid}"})
            title = next((a["title"] for a in ASSIGN["courses"].get(cid, {}).get("assignments", []) if a["id"] == aid), "")
            SUBS["note"] = title[:40]
        log(f"Reading the submissions of \"{title[:60]}\" in {course['name'][:50]} (grades, rubric marks, comments)...")
        progress_start("Reading submissions", 1, "assignments")
        t0 = time.time()
        entry = read_assignment_submissions(rd, course, aid, title)
        if entry is None:
            return log("Stopped.")
        progress_done()
        log(f"    {submission_line(entry)}, in {time.time() - t0:.0f} s")
    except Exception as e:
        log(f"Error: {e}")
    finally:
        with LOCK:
            SUBS.update(reading=False, note="")
        progress_end()


def read_submissions(rd):
    """Sweep: the submissions of every assignment with a deadline in the courses inside the limit (from the Assignments
    list), skipping those read in the last day and anonymously marked ones. Needs the assignment list first."""
    try:
        with LOCK:
            limited = bool(SCOPE["codes"] or SCOPE["terms"])
        if not limited:
            return log("Set a limit first (Courses tab), so only the courses you care about are read.")
        courses = courses_payload()["list"]
        with LOCK:
            todo = [(c, a) for c in courses for a in ASSIGN["courses"].get(c["id"], {}).get("assignments", [])
                    if not (SUBS["index"].get(a["id"]) and time.time() - SUBS["index"][a["id"]]["read_at"] < SUBS_MAX_AGE)]
            unlisted = sum(1 for c in courses if c["id"] not in ASSIGN["courses"])
        log(f"Reading submissions for {len(todo)} assignments in {len({c['id'] for c, _ in todo})} courses "
            f"(assignments read in the last day are skipped).")
        if unlisted:
            log(f"    {unlisted} courses have no assignment list yet: read Assignments first to include them.")
        log("Method: read-only queries to Canvas's own GraphQL, 50 submissions at a time, with rubric marks and comments; "
            + ("anonymously marked assignments are skipped." if SUBS_SKIP_ANONYMOUS else "anonymous marking included."))
        progress_start("Reading submissions", len(todo), "assignments")
        done = skipped = total = 0
        for i, (course, a) in enumerate(todo, 1):
            if STOP.is_set():
                return log("Stopped. What was read is kept.")
            with LOCK:
                SUBS["note"] = f"{i}/{len(todo)} {a['title'][:34]}"
            rd.pause()
            t0 = time.time()
            try:
                entry = read_assignment_submissions(rd, course, a["id"], a["title"])
            except Exception as e:
                log(f"[{i}/{len(todo)}] {course['name'].split(' - ')[0]} \u00b7 {a['title'][:50]}: skipped: {e}")
                progress_done()
                continue
            if entry is None:
                return log("Stopped. What was read is kept.")
            progress_done()
            done += 1
            skipped += bool(entry["skipped"])
            total += entry["n"]
            log(f"[{i}/{len(todo)}] {course['name'].split(' - ')[0]} \u00b7 {a['title'][:50]}: {submission_line(entry)}, {time.time() - t0:.0f} s")
        log(f"Done. {done} assignments read ({skipped} skipped); {total} submissions in all.")
    finally:
        with LOCK:
            SUBS.update(reading=False, note="")
        progress_end()


_SUBS_CACHE = {}


def load_submissions_file(aid):
    """The stored file of one assignment (kept in memory until it is read again)."""
    with LOCK:
        entry = SUBS["index"].get(aid)
    if not entry or entry.get("skipped"):
        return None
    key = (aid, entry["read_at"])
    if _SUBS_CACHE.get("key") != key:
        try:
            d = json.loads((SUBS_DIR / f"{aid}.json").read_text(encoding="utf-8"))
            for x in d.get("submissions") or []:
                x["name"] = surname_first(x.get("name") or "")
            _SUBS_CACHE.update(key=key, data=d)
        except (OSError, ValueError):
            return None
    return _SUBS_CACHE["data"]


def grader_text(sub):
    return "; ".join(sub["assessors"])


def submissions_payload(arg):
    """For the assignment page: its summary and the submissions that match the query (name, number or grade)."""
    arg = arg if isinstance(arg, dict) else {}
    aid, words = str(arg.get("assignment_id") or ""), str(arg.get("query") or "").lower().split()
    with LOCK:
        entry = SUBS["index"].get(aid)
        reading, note, version = SUBS["reading"], SUBS["note"], SUBS["version"]
    p = {"entry": entry, "reading": reading, "note": note, "version": version, "hits": [], "matches": 0}
    data = load_submissions_file(aid) if entry else None
    if data:
        y, sy = VIEW["year"], student_years()
        subs = [x for x in data["submissions"] if all(w in f"{x['name']} {x['number']} {x['grade']} {grader_text(x)}".lower() for w in words)
                and (not y or y in sy.get(str(x.get("user_id") or ""), ()))]
        subs.sort(key=lambda x: (x["name"].lower(), x["id"]))
        p["matches"] = len(subs)
        p["hits"] = [{"id": x["id"], "name": x["name"], "number": x["number"], "grade": x["grade"], "score": x["score"],
                      "grader": grader_text(x), "comments": len(x["comments"]), "marks": len(x["marks"]),
                      "late": x["late"], "missing": x["missing"], "excused": x["excused"]} for x in subs[:SUBS_HITS]]
        p["points"], p["rubric"] = data.get("points"), (data.get("rubric") or {}).get("title") or ""
    return p


def submission_detail(arg):
    """One student's submission on one assignment: grade, assessors, every rubric mark and comment."""
    arg = arg if isinstance(arg, dict) else {}
    data = load_submissions_file(str(arg.get("assignment_id") or ""))
    found = next((x for x in (data or {}).get("submissions", []) if x["id"] == str(arg.get("id") or "")), None)
    if found is None:
        return None
    crit = ((data.get("rubric") or {}).get("criteria")) or []             # the whole rubric, so unmarked criteria can be shown
    return dict(found, criteria=[{"description": c.get("description"), "points": c.get("points")} for c in crit])


def student_submissions(sid):
    """A student's submissions across every assignment read so far (scans the stored files)."""
    sid, out = str(sid), []
    with LOCK:
        index = dict(SUBS["index"])
    for aid, entry in index.items():
        if entry.get("skipped"):
            continue
        data = load_submissions_file(aid)
        for x in (data or {}).get("submissions", []):
            if x["user_id"] == sid:
                out.append({"course_id": entry["course_id"], "course_name": entry["course_name"], "assignment_id": aid,
                            "title": entry["title"], "grade": x["grade"], "score": x["score"], "grader": grader_text(x),
                            "comments": len(x["comments"]), "marks": len(x["marks"]), "late": x["late"], "missing": x["missing"]})
    out.sort(key=lambda r: (r["course_name"], r["title"]))
    return out


PASS_MARKS = {"ug": 40.0, "pg": 50.0}                 # undergraduate and postgraduate pass boundaries (percent)
MIN_MARKER = 5                                       # a marker needs this many marks before they are compared
DRIFT_PP = 5.0                                       # a marker's mean this far (percentage points) from the others' is flagged


def box_stats(items):
    """items: [(percent, id, name)]. Five-number summary with 1.5 x IQR whiskers, mean, sd and the outliers."""
    items = sorted(items)
    v = [x[0] for x in items]
    if not v:
        return None
    q1, med, q3 = statistics.quantiles(v, n=4, method="inclusive") if len(v) > 1 else (v[0], v[0], v[0])
    iqr = q3 - q1
    inside = [x for x in v if q1 - 1.5 * iqr <= x <= q3 + 1.5 * iqr]
    return {"n": len(v), "mean": statistics.fmean(v), "median": med, "q1": q1, "q3": q3, "min": v[0], "max": v[-1],
            "sd": statistics.stdev(v) if len(v) > 1 else 0.0, "lo": min(inside), "hi": max(inside),
            "outliers": [{"pct": x[0], "id": x[1], "name": x[2]} for x in items if not (q1 - 1.5 * iqr <= x[0] <= q3 + 1.5 * iqr)]}


SAMPLE_FRACTION = 0.10                                # of each mark band, rounded up (at least one)
SAMPLE_EDGES = [50.0, 60.0, 70.0]                     # bands run from the pass mark: UG 40-50, 50-60, 60-70, 70+; PG 50-60, 60-70, 70+
NOTE_MAX = 2000


def load_review(aid):
    try:
        d = json.loads((MOD_DIR / f"{aid}.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def mark_bands(boundary):
    edges = [boundary] + [e for e in SAMPLE_EDGES if e > boundary] + [None]
    return [(lo, hi, f"{lo:g}\u2013{hi:g}" if hi is not None else f"{lo:g}+") for lo, hi in zip(edges, edges[1:])]


def save_review_note(arg):
    """Tick or write a note against one submission in the moderation sample. Stored locally; nothing goes to Canvas."""
    arg = arg if isinstance(arg, dict) else {}
    aid, sid = str(arg.get("assignment_id") or ""), str(arg.get("id") or "")
    if not (aid.isdigit() and sid.isdigit()):
        return None
    data = load_submissions_file(aid)
    if not any(x["id"] == sid for x in (data or {}).get("submissions", [])):
        return None
    d = load_review(aid)
    r = d.setdefault("review", {}).setdefault(sid, {"checked": False, "notes": ""})
    if "checked" in arg:
        r["checked"] = bool(arg["checked"])
    if "notes" in arg:
        r["notes"] = str(arg["notes"])[:NOTE_MAX]
    write_json(MOD_DIR / f"{aid}.json", d)
    return True


def redraw_sample(arg):
    arg = arg if isinstance(arg, dict) else {}
    aid, level = str(arg.get("assignment_id") or ""), arg.get("level")
    if not aid.isdigit() or level not in PASS_MARKS:
        return None
    d = load_review(aid)
    d.setdefault("samples", {}).pop(level, None)
    write_json(MOD_DIR / f"{aid}.json", d)
    return True


def moderation_sample(aid, level, rows, boundary, subs):
    """All fails plus 10% of each mark band (rounded up). The draw is kept, so it does not change when the report is reopened."""
    rev = load_review(aid)
    bands = mark_bands(boundary)
    by = {}
    for r in rows:
        by[r[1]] = r
    kept = (rev.get("samples") or {}).get(level)
    if kept is None:
        rng, kept = random.Random(f"{aid}-{level}-{time.time()}"), []
        for lo, hi, _ in bands:
            pool = sorted(r[1] for r in rows if r[0] >= lo and (hi is None or r[0] < hi))
            kept += rng.sample(pool, math.ceil(SAMPLE_FRACTION * len(pool))) if pool else []
        rev.setdefault("samples", {})[level] = kept
        write_json(MOD_DIR / f"{aid}.json", rev)
    chosen = {i for i in kept if i in by}
    fails = {r[1] for r in rows if r[0] < boundary}
    marks = rev.get("review") or {}
    out = []
    for i in fails | chosen:
        pct, _, name, who, x = by[i]
        band = "Fail" if i in fails else next(b[2] for b in bands if pct >= b[0] and (b[1] is None or pct < b[1]))
        m = marks.get(i) or {}
        out.append({"id": i, "user_id": x["user_id"], "name": name, "number": x["number"], "pct": pct, "score": x["score"], "band": band,
                    "marker": who, "checked": bool(m.get("checked")), "notes": m.get("notes") or ""})
    order = {"Fail": 0, **{b[2]: n + 1 for n, b in enumerate(bands)}}
    out.sort(key=lambda r: (order[r["band"]], r["pct"], r["name"]))
    return {"fraction": SAMPLE_FRACTION, "rows": out, "checked": sum(1 for r in out if r["checked"]),
            "bands": [{"label": "Fail (below %g)" % boundary, "n": len(fails), "picked": len(fails)}] +
                     [{"label": b[2], "n": sum(1 for r in rows if r[0] >= b[0] and (b[1] is None or r[0] < b[1])),
                       "picked": sum(1 for r in out if r["band"] == b[2])} for b in bands]}


# ---- extensions: who is entitled, which assignments are exempt, what a preview would add (read-only) ----------
# Reverse-engineered from the extensions already in Canvas (owner's decision, 2026-12-19): a student named on an
# override that closes an assignment later is entitled, for the number of days it moves the close date; an assignment
# with no such override is exempt unless the owner includes it; deadlines already past are never touched. Nothing
# here writes to Canvas.
def default_days():
    try:
        d = int(load_settings().get("default_days", DEFAULT_DAYS))
    except (TypeError, ValueError):
        d = DEFAULT_DAYS
    return d if 1 <= d <= 365 else DEFAULT_DAYS


def set_default_days(arg):
    try:
        d = int((arg or {}).get("days")) if isinstance(arg, dict) else int(arg)
    except (TypeError, ValueError):
        return {"error": "Enter a whole number of days."}
    if not 1 <= d <= 365:
        return {"error": "Choose between 1 and 365 days."}
    save_settings(dict(load_settings(), default_days=d))
    return {"days": d}


MIN_OVERRIDE = 3                      # an override naming fewer students than this is treated as ad hoc (owner's choice, 2026-12-24)


def min_override():
    try:
        n = int(load_settings().get("min_override", MIN_OVERRIDE))
    except (TypeError, ValueError):
        n = MIN_OVERRIDE
    return n if 1 <= n <= 50 else MIN_OVERRIDE


def set_min_override(arg):
    try:
        n = int((arg or {}).get("n")) if isinstance(arg, dict) else int(arg)
    except (TypeError, ValueError):
        return {"error": "Enter a whole number of students."}
    if not 1 <= n <= 50:
        return {"error": "Choose between 1 and 50 students."}
    save_settings(dict(load_settings(), min_override=n))
    return {"n": n}


PLANS_FILE = DATA / "plans.json"        # {"plans": {student_canvas_id: true}}: students the owner marked as having a support plan (special-category data: local only, never logged)


def _plans_file(key):
    try:
        d = json.loads(PLANS_FILE.read_text(encoding="utf-8")).get(key) or {}
        return {str(k) for k, v in d.items() if v} if isinstance(d, dict) else set()
    except (OSError, ValueError, AttributeError):
        return set()


def load_plans():
    return _plans_file("plans")


def load_excluded():
    """Students whose extensions the owner removed: Lighthouse no longer treats them as entitled or adds them anywhere (until marked again)."""
    return _plans_file("excluded")


def _save_plans(plans, excluded):
    write_json(PLANS_FILE, {"plans": {k: True for k in sorted(plans)}, "excluded": {k: True for k in sorted(excluded)}})


def set_plan(arg):
    """Mark a student as having a support plan (True) or not (False). Only a student Lighthouse has read from a People page."""
    arg = arg if isinstance(arg, dict) else {}
    sid = str(arg.get("id") or "")
    with LOCK:
        known = sid in STUDENTS["by_id"]
    if not sid.isdigit() or not known:
        return None
    plans, excluded = load_plans(), load_excluded()
    if arg.get("on"):
        plans.add(sid)
        excluded.discard(sid)                                    # marking again lifts a removal
    else:
        plans.discard(sid)
    _save_plans(plans, excluded)
    return {"id": sid, "plan": sid in plans, "n": len(plans)}


def set_excluded(sid, on):
    plans, excluded = load_plans(), load_excluded()
    plans.discard(sid)
    excluded.add(sid) if on else excluded.discard(sid)
    _save_plans(plans, excluded)


def load_exempt():
    try:
        d = json.loads(EXT_FILE.read_text(encoding="utf-8")).get("exempt") or {}
        return {str(k): bool(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def set_exempt(arg):
    """Mark an assignment exempt (True), included (False) or back to automatic (None)."""
    arg = arg if isinstance(arg, dict) else {}
    aid = str(arg.get("assignment_id") or "")
    if not aid.isdigit():
        return None
    ex = load_exempt()
    v = arg.get("exempt")
    if v is None:
        ex.pop(aid, None)
    else:
        ex[aid] = bool(v)
    write_json(EXT_FILE, {"exempt": ex})
    return {"exempt": ex.get(aid)}


def extension_plan_from(rows, courses, enrolled, exempt, days, now, min_n=1, plans=(), excluded=()):
    """rows: results.csv rows; courses: {cid: {"name", "assignments": [{id, title, due, multi}]}}; enrolled: {cid: [{id, name, number}]};
    exempt: manual choices {aid: bool}; now: 'YYYY-MM-DDTHH:MM' UTC. Returns the preview (see extensions_plan)."""
    # An override naming fewer than min_n students is ad hoc: it neither makes an assignment "included" nor, on its own, a student
    # entitled. A student on small overrides of two or more assignments still counts (that looks like a plan, not a one-off).
    named, named_any, moved_due = {}, {}, 0                    # aid -> {student ids} (bulk overrides only / any override)
    base_due, bulk_shifts, small_shifts, small_on = {}, {}, {}, {}
    for r in rows:
        try:
            lock_days = float(r.get("lock_days") or 0)
        except ValueError:
            lock_days = 0
        if lock_days <= 0:
            continue
        sid, aid = str(r["student_canvas_id"]), str(r["assignment_id"])
        try:
            size = int(r.get("shared_with") or 0) or 10 ** 6       # unknown size: treated as a bulk override
        except ValueError:
            size = 10 ** 6
        named_any.setdefault(aid, set()).add(sid)
        base_due.setdefault(aid, r.get("base_due") or "")
        if size >= min_n:
            named.setdefault(aid, set()).add(sid)
            bulk_shifts.setdefault(sid, []).append(round(lock_days))
        else:
            small_shifts.setdefault(sid, []).append(round(lock_days))
            small_on.setdefault(sid, set()).add(aid)
        if str(r.get("due_days") or "0") not in ("0", "0.0", ""):
            moved_due += 1
    shifts = {sid: list(ds) for sid, ds in bulk_shifts.items()}
    for sid, ds in small_shifts.items():
        if len(small_on[sid]) >= 2:                              # the repeat rule
            shifts.setdefault(sid, []).extend(ds)
    adhoc = sorted(sid for sid in small_shifts if sid not in shifts)
    entitled = {}
    for sid, ds in shifts.items():
        top = max(set(ds), key=lambda d: (ds.count(d), d))        # the number of days they most often get
        entitled[sid] = {"days": top, "n": len(ds)}
    plans = {str(x) for x in plans}
    for sid in plans:                                             # marked by the owner as having a support plan: entitled whatever the overrides say
        entitled.setdefault(sid, {"days": days, "n": 0})
    for sid in {str(x) for x in excluded}:                        # extensions removed by the owner: not entitled, nothing added
        entitled.pop(sid, None)
        plans.discard(sid)
    adhoc = [sid for sid in adhoc if sid not in plans and sid not in {str(x) for x in excluded}]
    people = {}
    for cid, lst in enrolled.items():
        for p in lst:
            people.setdefault(str(p["id"]), p)
    out_rows, pending = [], {}
    for cid, c in courses.items():
        here = {str(p["id"]) for p in enrolled.get(cid, []) if not p.get("status")} & set(entitled)     # not inactive or pending
        for a in c["assignments"]:
            aid, due = str(a["id"]), a.get("due") or base_due.get(str(a["id"]), "")
            past = bool(due) and due[:16] < now
            have = named.get(aid, set())                         # on a bulk override here: makes the assignment "included"
            have_any = named_any.get(aid, set())                 # already extended here by any override: not added again
            manual = exempt.get(aid)
            if past:
                state = "past"
            elif manual is True:
                state = "exempt (you)"
            elif manual is False:
                state = "included (you)"
            else:
                state = "included" if have else "exempt"
            add = sorted(here - have_any) if state.startswith("included") else []
            for sid in add:
                pending.setdefault(sid, []).append(aid)
            out_rows.append({"course_id": cid, "course": c["name"].split(" - ")[0], "id": aid, "title": a["title"], "due": due, "multi": bool(a.get("multi")),
                             "state": state, "manual": manual, "named": len(have), "entitled_here": len(here), "new_override": state.startswith("included") and not have,
                             "add": [{"id": sid, "name": people.get(sid, {}).get("name", ""), "number": people.get(sid, {}).get("number", "")} for sid in add[:60]],
                             "add_n": len(add), "add_all": [{"id": sid, "number": people.get(sid, {}).get("number", "")} for sid in add]})
    order = {"included": 0, "included (you)": 0, "exempt": 1, "exempt (you)": 1, "past": 2}
    out_rows.sort(key=lambda r: (order[r["state"]], -r["add_n"], r["course"], r["title"]))
    titles = {str(a["id"]): a["title"] for c in courses.values() for a in c["assignments"]}
    counted = {aid for aid, sids in named_any.items() if sids & set(entitled)}          # assignments that carry an extension for someone entitled
    where = {}
    for aid, sids in named_any.items():
        for sid in sids & set(entitled):
            where.setdefault(sid, []).append(aid)
    course_of = {str(a["id"]): cid for cid, c in courses.items() for a in c["assignments"]}
    in_course = {cid: {str(p["id"]) for p in lst if not p.get("status")} for cid, lst in enrolled.items()}
    def relevant(sid):                                            # extension-carrying assignments in courses this student is enrolled on
        return {a for a in counted if sid in in_course.get(course_of.get(a), ())}
    students = []
    for sid, e in entitled.items():
        rel = relevant(sid)
        mine = sorted(set(where.get(sid, [])) & rel)
        students.append({"id": sid, "name": people.get(sid, {}).get("name", ""), "number": people.get(sid, {}).get("number", ""), "days": e["days"],
                         "seen_on": e["n"], "enrolled_in": sum(1 for cid in courses if sid in {str(p["id"]) for p in enrolled.get(cid, [])}),
                         "to_add": len(pending.get(sid, [])), "of": len(rel), "plan": sid in plans,
                         "on": [titles.get(a, "Assignment " + a)[:44] for a in mine] if len(mine) < len(rel) and sid not in plans else []})   # only when missing from one they could have
    students.sort(key=lambda s: (-s["to_add"], len(s["on"]) == 0, s["seen_on"], s["name"] or "~"))      # those missing from some extensions first
    state_n = {k: sum(1 for r in out_rows if r["state"] == k) for k in order}
    ignored = [{"id": sid, "name": people.get(sid, {}).get("name", ""), "number": people.get(sid, {}).get("number", "")} for sid in adhoc]
    ignored.sort(key=lambda s: s["name"] or "~")
    return {"days": days, "min_override": min_n, "ext_assignments": len(counted), "plans": len(plans), "ignored": ignored[:100], "ignored_n": len(ignored), "entitled": len(entitled), "entitled_enrolled": sum(1 for s in students if s["enrolled_in"]), "students": students[:300],
            "assignments": out_rows[:400], "assignments_n": len(out_rows), "states": state_n, "additions": sum(r["add_n"] for r in out_rows),
            "new_overrides": sum(1 for r in out_rows if r["new_override"] and r["add_n"]), "moved_due": moved_due}


def apply_log_to_rows(rows, entries, read_at, days):
    """The last Sync's rows brought up to date with what Lighthouse has changed since: students an Apply added after the read count as
    named (a row at the default days), and students an Undo removed after the read, from an apply made before it, no longer do."""
    rows = list(rows)
    for e in entries:
        added = [str(i) for i in e.get("added") or []]
        aid, cid = str(e.get("assignment_id") or ""), str(e.get("course_id") or "")
        removed = [str(i) for i in e.get("removed") or []]
        if removed and aid and cid:
            if e.get("status") in ("applied", "mismatch", "saved") and e.get("when", 0) > read_at:
                rows = [r for r in rows if not (str(r.get("assignment_id")) == aid and str(r.get("student_canvas_id")) in set(removed))]
            elif e.get("status") == "undone" and e.get("undone_at", 0) > read_at >= e.get("when", 0):     # taken off before the read, put back after it
                rows += [{"course_id": cid, "assignment_id": aid, "student_canvas_id": sid, "lock_days": e.get("days") or days, "due_days": "0",
                          "shared_with": "", "base_due": (e.get("prior_dates") or {}).get("due_at") or "",
                          "assignment_title": e.get("title", ""), "is_extension": "True"} for sid in removed]
            continue
        if not (added and aid and cid):
            continue
        if e.get("status") in ("applied", "mismatch", "saved") and e.get("when", 0) > read_at:
            size = str(len(added)) if e.get("created") else ""          # a created override is as big as what it holds; an added-to one is the extensions override
            if not e.get("created"):                                    # the students already on that override before the apply belong to it too
                try:
                    added = added + [str(i) for i in e["prior"][e["override_index"]]["student_ids"] if str(i) not in added]
                except (KeyError, IndexError, TypeError):
                    pass
            mine = set(added)                                           # their older rows describe the override as it was before: replace them
            rows = [r for r in rows if not (str(r.get("assignment_id")) == aid and str(r.get("student_canvas_id")) in mine)]
            rows += [{"course_id": cid, "assignment_id": aid, "student_canvas_id": sid, "lock_days": e.get("days") or days, "due_days": "0",
                      "shared_with": size, "base_due": (e.get("prior_dates") or {}).get("due_at") or "",
                      "assignment_title": e.get("title", ""), "is_extension": "True"} for sid in added]
        elif e.get("status") == "undone" and e.get("undone_at", 0) > read_at >= e.get("when", 0):
            gone = set(added)
            rows = [r for r in rows if not (str(r.get("assignment_id")) == aid and str(r.get("student_canvas_id")) in gone)]
    return rows


def extension_plan(arg=None):
    """The preview from what the last Sync read (extensions, assignments and students) for the courses inside the limit. Read-only."""
    ids = {c["id"]: c for c in courses_payload()["list"]}
    y = VIEW["year"]
    sy = student_years() if y else {}
    shown = {c["id"] for c in year_courses(ids.values())}          # only these courses' assignments are planned
    with LOCK:
        asg = {cid: {"name": ids[cid]["name"], "assignments": list(v.get("assignments") or [])} for cid, v in ASSIGN["courses"].items() if cid in shown}
        enrolled = {cid: [s for s in (v.get("students") or []) if not y or y in sy.get(s["id"], ())] for cid, v in STUDENTS["courses"].items() if cid in shown}
        a_up, s_up = ASSIGN["updated"], STUDENTS["updated"]
    rows = []
    if RESULTS.exists():            # entitlement is read from every course in the limit, then narrowed to the year's students
        with RESULTS.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r.get("course_id") in ids]
    rows = apply_log_to_rows(rows, load_ext_log(), RESULTS.stat().st_mtime if RESULTS.exists() else 0, default_days())
    rows = [r for r in rows if r.get("course_id") in ids and (not y or y in sy.get(str(r.get("student_canvas_id")), ()))]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    plan = extension_plan_from(rows, asg, enrolled, load_exempt(), default_days(), now, min_override(),
                               {x for x in load_plans() if not y or y in sy.get(x, ())}, load_excluded())
    plan["read"] = {"extensions": RESULTS.stat().st_mtime if RESULTS.exists() else 0, "assignments": a_up, "students": s_up}
    plan["courses"] = len(asg)
    plan["year"] = y
    plan["host"] = SITE["host"]
    plan["can_write"] = writes_allowed(SITE["host"])
    return plan


# ---- extensions: the writer (the only code that changes Canvas; see CLAUDE.md for its rules) ----------------
WRITE_HOSTS = ("liverpool.beta.instructure.com",)      # sites the writer may change; the live site is not on the list until the owner says so
EXT_LOG = DATA / "extension_log.json"                  # ids, dates and counts only, never names or reasons
SITE = {"host": ""}                                      # the Canvas host in use, set at start-up
EXT_JOB = {"job": None, "result": None, "running": False, "progress": ""}
CARD_SEL = "[data-testid='item-assign-to-card']"
TAG_SEL = "[data-testid='assignee_selector_selected_option']"
DATE_KEYS = ("due_at", "lock_at", "unlock_at")


def writes_allowed(host):
    return host in WRITE_HOSTS


def override_state(env):
    """(overrides, assignment dates) as the edit page's ENV holds them: what is recorded before a write and compared after."""
    ov = [{"id": o.get("id"), "student_ids": sorted(str(i) for i in (o.get("student_ids") or [])), "unassign": bool(o.get("unassign_item")),
           **{k: o.get(k) for k in DATE_KEYS}} for o in env.get("ASSIGNMENT_OVERRIDES") or []]
    a = env.get("ASSIGNMENT") or {}
    return ov, {k: a.get(k) for k in DATE_KEYS}


def _later(base, over):
    days, later = shift(base, over)
    return later and days is not None          # a base close date must exist: the extension is measured from it


def pick_extension_override(env, min_n=1):
    """Index of the one individual-student override that closes later than the assignment does (the extensions override),
    or None when there is none or more than one (then nothing is written: the owner decides)."""
    a = env.get("ASSIGNMENT") or {}
    hits = [i for i, o in enumerate(env.get("ASSIGNMENT_OVERRIDES") or [])
            if len(o.get("student_ids") or []) >= min_n and not o.get("unassign_item") and _later(a.get("lock_at"), o.get("lock_at"))]
    return hits[0] if len(hits) == 1 else None


def check_after(prior, after, idx, added, removed=()):
    """What is wrong after a save, as a list: the target override must be the prior one plus exactly `added`, every date
    unchanged, every other override identical, the same number of overrides. Empty list = as intended."""
    (p_ov, p_a), (a_ov, a_a) = prior, after
    bad = []
    if len(p_ov) != len(a_ov):
        return ["the number of overrides changed"]
    if p_a != a_a:
        bad.append("the assignment's own dates changed")
    for i, (p, a) in enumerate(zip(p_ov, a_ov)):
        want = sorted((set(p["student_ids"]) | set(added)) - set(removed)) if i == idx else p["student_ids"]
        if a["student_ids"] != want:
            bad.append("the students on override %d are not as intended" % i)
        if {k: p[k] for k in DATE_KEYS} != {k: a[k] for k in DATE_KEYS} or p["unassign"] != a["unassign"] or p["id"] != a["id"]:
            bad.append("override %d changed its dates" % i)
    return bad


def _same_time(a, b):
    if not a or not b:
        return not a and not b
    try:
        return datetime.fromisoformat(a.replace("Z", "+00:00")) == datetime.fromisoformat(b.replace("Z", "+00:00"))
    except ValueError:
        return a == b


def check_created(prior, after, added, days):
    """What is wrong after a new extensions override was saved: exactly one new override, naming exactly `added`, with the assignment's
    own due and available-from dates and a close date `days` later (an hour either way for clock changes); nothing else changed."""
    (p_ov, p_a), (a_ov, a_a) = prior, after
    if len(a_ov) != len(p_ov) + 1:
        return ["the number of overrides is not one more than before"]
    bad = [] if p_a == a_a else ["the assignment's own dates changed"]
    old = {o["id"]: o for o in p_ov}
    new = [o for o in a_ov if o["id"] not in old]
    if len(new) != 1 or any(o != old[o["id"]] for o in a_ov if o["id"] in old):
        return bad + ["an existing override changed, or the new one could not be told apart"]
    n = new[0]
    if n["student_ids"] != sorted(str(i) for i in added):
        bad.append("the new override does not name exactly the students added")
    if not _same_time(n["due_at"], p_a["due_at"]) or not _same_time(n["unlock_at"], p_a["unlock_at"]):
        bad.append("the new override's due or available-from date differs from the assignment's")
    d, _ = shift(p_a["lock_at"], n["lock_at"])
    if d is None or abs(d - days) > 0.05:
        bad.append("the new override's close date is not %d days later" % days)
    return bad


def put_date(tab, box, text):
    box.click()
    box.press("Control+a")
    box.press_sequentially(text, delay=40)
    box.press("Tab")
    tab.wait_for_timeout(500)


def put_time(tab, box, text):
    box.click()
    box.press("Control+a")
    box.press_sequentially(text, delay=40)
    tab.wait_for_timeout(700)
    opt = [o for o in tab.locator("[role='option']").all() if o.inner_text().strip().startswith(text)]
    if opt:
        opt[0].click()
    else:
        box.press("Enter")
    tab.wait_for_timeout(500)


def pick_students(tab, card, todo, entry, res):
    """Type each student's number into the card's Assign To box and pick the match; counts what was added and skipped."""
    inp = card.locator("input[data-testid='assignee_selector']")
    for t in todo:
        if STOP.is_set():
            return False
        n0 = card.locator(TAG_SEL).count()
        inp.evaluate("e => e.scrollIntoView({block: 'start'})")     # the card grows with every tag: keep the box (and its dropdown) clear of a fixed banner at the bottom
        inp.click()
        inp.press_sequentially(t["number"], delay=60)
        opt = None
        for _ in range(16):                                  # the search can take several seconds to answer
            tab.wait_for_timeout(500)
            opt = next((o for o in tab.locator("[role='option']").all() if t["number"] in o.inner_text()), None)
            if opt is not None:
                break
        if opt is None:
            res["skipped"] += 1
            inp.fill("")
            continue
        try:
            opt.click(timeout=8000)
        except Exception:                                    # something fixed on the page covers the option: choose it with the keyboard instead
            inp.press("ArrowDown")
            inp.press("Enter")
        tab.wait_for_timeout(700)
        if card.locator(TAG_SEL).count() == n0 + 1:
            entry["added"].append(str(t["id"]))
        else:
            res["skipped"] += 1
    return True


def load_ext_log():
    try:
        d = json.loads(EXT_LOG.read_text(encoding="utf-8")).get("entries") or []
        return d if isinstance(d, list) else []
    except (OSError, ValueError, AttributeError):
        return []


def save_ext_log(entries):
    write_json(EXT_LOG, {"entries": entries[-200:]})


def ext_log_payload():
    return [{"id": e["id"], "when": e["when"], "title": e.get("title", ""), "course": e.get("course_id"), "assignment": e.get("assignment_id"),
             "added": len(e.get("added") or []), "removed": len(e.get("removed") or []), "status": e.get("status", "")} for e in reversed(load_ext_log())][:30]


def edit_form(tab, base, cid, aid):
    tab.goto(f"{base}/courses/{cid}/assignments/{aid}/edit", wait_until="domcontentloaded")
    tab.wait_for_selector(CARD_SEL, timeout=60000)
    tab.wait_for_timeout(3000)
    return extract_env(tab.content()) or {}


def save_form(tab):
    tab.locator("button[type=submit]", has_text="Save").first.click()
    tab.wait_for_url(lambda u: "/edit" not in u, timeout=180000)       # a large override can take a while to save
    tab.wait_for_timeout(2000)


def target_card(tab, env, idx):
    """The card of the override at idx: not an "Everyone" card, and the one whose number of tags is that override's number of students (refuse if unsure)."""
    n = len(env["ASSIGNMENT_OVERRIDES"][idx].get("student_ids") or [])
    cards = [c for c in tab.locator(CARD_SEL).all()
             if c.locator(TAG_SEL).count() == n and c.locator("input[data-testid='assignee_selector']").count()
             and "Everyone" not in c.inner_text()]        # the "Everyone" / "Everyone else" card also shows a tag
    return cards[0] if len(cards) == 1 else None


def apply_extension(rd, aid):
    """Add the students the preview names to the extensions override of one assignment, through the edit form (the Assign To box and Save).
    Read back afterwards; anything not as intended is reported and the entry is kept so it can be undone."""
    res = {"ok": False, "kind": "apply", "assignment": aid, "added": 0, "skipped": 0, "message": "", "halt": False}

    def done(msg, ok=False):
        res.update(ok=ok, message=msg, halt=msg.startswith(("saved, but", "stopped by an error", "stopped before", "the dates on the new card")))
        log("Extensions: " + msg)
        return res
    if not writes_allowed(rd.host):
        return done(f"writing is switched on only for {', '.join(WRITE_HOSTS)}, not {rd.host}.")
    plan = extension_plan()
    row = next((r for r in plan["assignments"] if r["id"] == aid), None)
    if not row or not row["state"].startswith("included") or not row["add_n"]:
        return done("the preview no longer shows anything to add to that assignment.")
    todo = [t for t in row["add_all"] if t["number"]]
    res["skipped"] = row["add_n"] - len(todo)
    log(f"Extensions: applying {len(todo)} student(s) to one assignment through its edit form (about {max(1, round(len(todo) * 3.2 / 60))} minute(s)). Stop works between students.")
    tab = rd.page.context.new_page()
    try:
        env = edit_form(tab, rd.base, row["course_id"], aid)
        idx = pick_extension_override(env, min_override())
        if row["new_override"]:
            if idx is not None:
                return done("an extensions override exists now; refresh the preview.")
            tab = create_extension(rd, tab, row, env, todo, res, done, plan["days"])
            return res
        if idx is None:
            return done("could not tell which override holds the extensions (none, or several).")
        prior = override_state(env)
        known = set(prior[0][idx]["student_ids"])
        todo = [t for t in todo if str(t["id"]) not in known]
        card = target_card(tab, env, idx)
        if card is None:
            return done("could not tell which card on the form is the extensions override.")
        entry = {"id": str(int(time.time() * 1000)), "when": time.time(), "title": row["title"], "course_id": row["course_id"], "assignment_id": aid,
                 "override_index": idx, "prior": prior[0], "prior_dates": prior[1], "added": [], "status": "planned"}
        entries = load_ext_log() + [entry]
        save_ext_log(entries)                                   # the prior state is on disk before anything is changed
        if not pick_students(tab, card, todo, entry, res):
            return done("stopped before saving; nothing was changed.")
        if not entry["added"]:
            entry["status"] = "nothing added"
            save_ext_log(entries)
            return done(f"none of the {len(todo)} students could be found in the form; nothing was changed.")
        save_form(tab)
        entry["status"] = "saved"
        save_ext_log(entries)
        tab.close()
        tab = rd.page.context.new_page()
        env2 = edit_form(tab, rd.base, row["course_id"], aid)
        bad = check_after(prior, override_state(env2), idx, entry["added"])
        entry["after"] = override_state(env2)[0]
        entry["status"] = "mismatch" if bad else "applied"
        save_ext_log(entries)
        res.update(added=len(entry["added"]), entry=entry["id"])
        if bad:
            return done("saved, but the page read back differently (" + "; ".join(bad) + "). Check it and undo if needed.")
        return done(f"added {len(entry['added'])} student(s), {res['skipped']} skipped (not found in the form or no number). Read back: as intended.", True)
    except Exception as e:
        return done(f"stopped by an error ({type(e).__name__}); check the assignment on Canvas.")
    finally:
        try:
            tab.close()
        except Exception:
            pass


def create_extension(rd, tab, row, env, todo, res, done, days):
    """No extensions override yet: add one card on the form (the students, the assignment's own due and available-from dates, the
    close date `days` later), save, read back. The assignment must have a close date to move."""
    aid, a = row["id"], env.get("ASSIGNMENT") or {}
    if not a.get("lock_at"):
        return done("this assignment has no close date to move later; nothing was changed.")
    cards = tab.locator(CARD_SEL)
    if cards.count() < 1 or "Everyone" not in cards.nth(0).inner_text():
        return done("the form's first card is not the 'Everyone' card; nothing was changed.")
    vals = cards.nth(0).evaluate("c => [...c.querySelectorAll('input')].slice(1).map(i => i.value)")
    if len(vals) != 6 or not vals[4] or not vals[5]:
        return done("could not read the assignment's dates from the form; nothing was changed.")
    prior = override_state(env)
    entry = {"id": str(int(time.time() * 1000)), "when": time.time(), "title": row["title"], "course_id": row["course_id"], "assignment_id": aid,
             "created": True, "days": days, "prior": prior[0], "prior_dates": prior[1], "added": [], "status": "planned"}
    entries = load_ext_log() + [entry]
    save_ext_log(entries)
    tab.locator("[data-testid='add-card']").click()
    tab.wait_for_timeout(2000)
    card = cards.nth(cards.count() - 1)
    if not pick_students(tab, card, todo, entry, res):
        return done("stopped before saving; nothing was changed.")
    if not entry["added"]:
        entry["status"] = "nothing added"
        save_ext_log(entries)
        return done(f"none of the {len(todo)} students could be found in the form; nothing was changed.")
    boxes = card.locator("input")
    due_d, due_t, un_d, un_t, lock_d, lock_t = vals
    if due_d:
        put_date(tab, boxes.nth(1), due_d)
        put_time(tab, boxes.nth(2), due_t)
    if un_d:
        put_date(tab, boxes.nth(3), un_d)
        put_time(tab, boxes.nth(4), un_t)
    new_close = datetime.strptime(lock_d, "%d %b %Y") + timedelta(days=days)
    put_date(tab, boxes.nth(5), f"{new_close.day} {new_close.strftime('%b %Y')}")
    put_time(tab, boxes.nth(6), lock_t)
    if card.locator("input").evaluate_all("e => e.slice(1).map(i => i.value)") != [due_d, due_t, un_d, un_t, f"{new_close.day} {new_close.strftime('%b %Y')}", lock_t]:
        return done("the dates on the new card did not take; nothing was saved.")
    save_form(tab)
    entry["status"] = "saved"
    save_ext_log(entries)
    tab.close()
    tab = rd.page.context.new_page()
    env2 = edit_form(tab, rd.base, row["course_id"], aid)
    after = override_state(env2)
    bad = check_created(prior, after, entry["added"], days)
    old_ids = {o["id"] for o in prior[0]}
    entry["override_id"] = next((o["id"] for o in after[0] if o["id"] not in old_ids), None)
    entry["after"] = after[0]
    entry["status"] = "mismatch" if bad else "applied"
    save_ext_log(entries)
    res.update(added=len(entry["added"]), entry=entry["id"])
    if bad:
        done("saved, but the page read back differently (" + "; ".join(bad) + "). Check it and undo if needed.")
    else:
        done(f"created an extensions override with {len(entry['added'])} student(s), closing {days} days later; {res['skipped']} skipped. Read back: as intended.", True)
    return tab


def undo_created(rd, entries, entry, res, done):
    """Take a created override away again (its trash button on the form) and read back that the page equals the recorded state."""
    tab = rd.page.context.new_page()
    try:
        env = edit_form(tab, rd.base, entry["course_id"], entry["assignment_id"])
        now = override_state(env)
        mine = [o for o in now[0] if o["id"] == entry.get("override_id")]
        if len(mine) != 1 or mine[0]["student_ids"] != sorted(entry["added"]):
            return done("that override has been changed since; remove it by hand on Canvas.")
        names = {str(s["id"]): s.get("name", "") for o in env["ASSIGNMENT_OVERRIDES"] if o.get("id") == entry["override_id"] for s in o.get("students") or [] if isinstance(s, dict)}
        cards = [c for c in tab.locator(CARD_SEL).all() if c.locator(TAG_SEL).count() == len(entry["added"]) and "Everyone" not in c.inner_text()]
        for sid in entry["added"]:
            cards = [c for c in cards if c.locator(TAG_SEL, has_text=names.get(sid) or "\x00").count() == 1]
        if len(cards) != 1:
            return done("could not tell which card is the created override; nothing was changed.")
        cards[0].locator("[data-testid='delete-card-button']").click()
        tab.wait_for_timeout(800)
        save_form(tab)
        tab.close()
        tab = rd.page.context.new_page()
        after = override_state(edit_form(tab, rd.base, entry["course_id"], entry["assignment_id"]))
        bad = [] if after == (entry["prior"], entry["prior_dates"]) else ["the page does not match the recorded prior state"]
        entry["status"] = "undo mismatch" if bad else "undone"
        entry["undone_at"] = time.time()
        save_ext_log(entries)
        res["added"] = len(entry["added"])
        return done("; ".join(bad) if bad else "removed the created override. Read back: matches the state before.", not bad)
    finally:
        try:
            tab.close()
        except Exception:
            pass


def undo_extension(rd, entry_id):
    """Take the students an apply added out of the override again and read back that it matches the recorded prior state."""
    res = {"ok": False, "kind": "undo", "added": 0, "skipped": 0, "message": "", "halt": False}

    def done(msg, ok=False):
        res.update(ok=ok, message=msg, halt=msg.startswith(("stopped by an error", "the page does not match", "could not pick out", "could not tell")))
        log("Extensions: " + msg)
        return res
    if not writes_allowed(rd.host):
        return done(f"writing is switched on only for {', '.join(WRITE_HOSTS)}, not {rd.host}.")
    entries = load_ext_log()
    entry = next((e for e in entries if e["id"] == str(entry_id)), None)
    if not entry or entry.get("status") not in ("applied", "mismatch", "saved") or not (entry.get("added") or entry.get("removed")):
        return done("there is nothing to undo for that entry.")
    if entry.get("removed"):
        return undo_removed(rd, entries, entry, res, done)
    if entry.get("created"):
        return undo_created(rd, entries, entry, res, done)
    tab = rd.page.context.new_page()
    try:
        env = edit_form(tab, rd.base, entry["course_id"], entry["assignment_id"])
        idx = entry["override_index"]
        now = override_state(env)
        if idx >= len(now[0]) or not set(entry["added"]) <= set(now[0][idx]["student_ids"]):
            return done("the students are not on that override any more; nothing to undo.")
        names = {str(s["id"]): s.get("name", "") for s in env["ASSIGNMENT_OVERRIDES"][idx].get("students") or [] if isinstance(s, dict)}
        card = target_card(tab, env, idx)
        if card is None:
            return done("could not tell which card on the form is the extensions override.")
        for sid in entry["added"]:
            tags = card.locator(TAG_SEL, has_text=names.get(sid) or "\x00")
            if tags.count() != 1:
                return done("could not pick out one of the added students on the form; nothing was changed.")
            tags.first.locator("button").first.click()
            tab.wait_for_timeout(500)
        save_form(tab)
        tab.close()
        tab = rd.page.context.new_page()
        env2 = edit_form(tab, rd.base, entry["course_id"], entry["assignment_id"])
        after = override_state(env2)
        bad = []
        if after[0] != entry["prior"] or after[1] != entry["prior_dates"]:
            bad = ["the page does not match the recorded prior state"]
        entry["status"] = "undo mismatch" if bad else "undone"
        entry["undone_at"] = time.time()
        save_ext_log(entries)
        res["added"] = len(entry["added"])
        return done("; ".join(bad) if bad else f"removed {len(entry['added'])} student(s). Read back: matches the state before.", not bad)
    except Exception as e:
        return done(f"stopped by an error ({type(e).__name__}); check the assignment on Canvas.")
    finally:
        try:
            tab.close()
        except Exception:
            pass


def student_extension_targets(sid):
    """Upcoming assignments (inside the limit) where this student is named on an extension, from the last Sync plus Lighthouse's own changes."""
    ids = {c["id"] for c in courses_payload()["list"]}
    rows = []
    if RESULTS.exists():
        with RESULTS.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r.get("course_id") in ids]
    rows = apply_log_to_rows(rows, load_ext_log(), RESULTS.stat().st_mtime if RESULTS.exists() else 0, default_days())
    mine = {(str(r["course_id"]), str(r["assignment_id"])) for r in rows if str(r.get("student_canvas_id")) == str(sid) and _num(r.get("lock_days")) > 0}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    out = []
    with LOCK:
        for cid, aid in sorted(mine):
            a = next((x for x in (ASSIGN["courses"].get(cid, {}).get("assignments") or []) if str(x["id"]) == aid), None)
            due = (a or {}).get("due") or ""
            if a and not (due and due[:16] < now):
                out.append({"course_id": cid, "assignment_id": aid, "title": a.get("title", "")})
    return out


def _num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def remove_extension(rd, target, sid):
    """Take one student off the extensions override of one upcoming assignment, through the edit form (the tag's remove button and Save).
    The override must keep at least one other student. Recorded first, read back after, undoable."""
    res = {"ok": False, "kind": "remove", "removed": 0, "message": "", "halt": False, "refused": False}

    def done(msg, ok=False, refused=False):
        res.update(ok=ok, message=msg, refused=refused,
                   halt=not ok and not refused)
        log("Extensions: " + msg)
        return res
    if not writes_allowed(rd.host):
        return done(f"writing is switched on only for {', '.join(WRITE_HOSTS)}, not {rd.host}.", refused=True)
    cid, aid = target["course_id"], target["assignment_id"]
    tab = rd.page.context.new_page()
    try:
        env = edit_form(tab, rd.base, cid, aid)
        a = env.get("ASSIGNMENT") or {}
        hits = [i for i, o in enumerate(env.get("ASSIGNMENT_OVERRIDES") or [])
                if sid in [str(x) for x in o.get("student_ids") or []] and not o.get("unassign_item") and _later(a.get("lock_at"), o.get("lock_at"))]
        if len(hits) != 1:
            return done("the student is not on exactly one extensions override of that assignment now; left alone.", refused=True)
        idx = hits[0]
        ov = env["ASSIGNMENT_OVERRIDES"][idx]
        if len(ov.get("student_ids") or []) < 2:
            return done("the student is the only one on that override; remove that override by hand in Canvas.", refused=True)
        name = next((x.get("name", "") for x in ov.get("students") or [] if isinstance(x, dict) and str(x.get("id")) == sid), "")
        card = target_card(tab, env, idx)
        if card is None or not name:
            return done("could not tell which card on the form is the extensions override.", refused=True)
        tags = card.locator(TAG_SEL, has_text=name)
        if tags.count() != 1:
            return done("could not pick out that student's tag on the form; nothing was changed.", refused=True)
        prior = override_state(env)
        entry = {"id": str(int(time.time() * 1000)), "when": time.time(), "title": target.get("title", ""), "course_id": cid, "assignment_id": aid,
                 "override_index": idx, "prior": prior[0], "prior_dates": prior[1], "added": [], "removed": [sid], "status": "planned"}
        entries = load_ext_log() + [entry]
        save_ext_log(entries)                                   # the prior state is on disk before anything is changed
        tags.first.locator("button").first.click()
        tab.wait_for_timeout(600)
        if card.locator(TAG_SEL).count() != len(ov.get("student_ids") or []) - 1:
            entry["status"] = "nothing changed"
            save_ext_log(entries)
            return done("the tag did not come off the form; nothing was changed.", refused=True)
        save_form(tab)
        entry["status"] = "saved"
        save_ext_log(entries)
        tab.close()
        tab = rd.page.context.new_page()
        env2 = edit_form(tab, rd.base, cid, aid)
        bad = check_after(prior, override_state(env2), idx, [], [sid])
        entry["after"] = override_state(env2)[0]
        entry["status"] = "mismatch" if bad else "applied"
        save_ext_log(entries)
        res["removed"] = 0 if bad else 1
        if bad:
            return done("saved, but the page read back differently (" + "; ".join(bad) + "). Check it and undo if needed.")
        return done("took the student off one assignment. Read back: as intended.", True)
    except Exception as e:
        return done(f"stopped by an error ({type(e).__name__}); check the assignment on Canvas.")
    finally:
        try:
            tab.close()
        except Exception:
            pass


def remove_student(rd, sid):
    """Remove one student's extensions from every upcoming assignment that names them, one at a time, stopping at the first mismatch, error
    or Stop; then stop Lighthouse treating them as entitled. Past assignments are never touched."""
    sid = str(sid)
    out = {"ok": True, "kind": "remove", "message": "", "assignments": 0, "done": 0, "refused": 0, "added": 0}
    if not writes_allowed(rd.host):
        out.update(ok=False, message=f"writing is switched on only for {', '.join(WRITE_HOSTS)}, not {rd.host}.")
        return out
    todo = student_extension_targets(sid)
    out["assignments"] = len(todo)
    log(f"Extensions: removing one student from {len(todo)} upcoming assignment(s), one at a time.")
    stopped = ""
    for i, t in enumerate(todo, 1):
        if STOP.is_set():
            stopped = f"stopped after {out['done']} of {len(todo)}"
            break
        with LOCK:
            EXT_JOB["progress"] = f"{i} of {len(todo)}"
        res = remove_extension(rd, t, sid)
        if res["ok"]:
            out["done"] += 1
        elif res["halt"]:
            stopped = f"stopped at assignment {i} of {len(todo)}: {res['message']}"
            break
        else:
            out["refused"] += 1
    if not stopped and not out["refused"]:
        set_excluded(sid, True)
    out["ok"] = not stopped
    out["message"] = (f"took the student off {out['done']} of {len(todo)} upcoming assignments"
                      + (f", {out['refused']} left alone (see the log)" if out["refused"] else "") + ("; " + stopped if stopped else "")
                      + ("" if stopped or out["refused"] else ". Lighthouse will not add them again unless you mark them as having extensions.") + " Each is in the Applied list.")
    log("Extensions: " + out["message"])
    return out


def undo_removed(rd, entries, entry, res, done):
    """Put a student back on the override a removal took them off, and read back that the page matches the recorded prior state."""
    sid = str(entry["removed"][0])
    with LOCK:
        number = (STUDENTS["by_id"].get(sid) or {}).get("number", "")
    if not number:
        return done("could not tell which student to put back (no student number on file); nothing was changed.")
    tab = rd.page.context.new_page()
    try:
        env = edit_form(tab, rd.base, entry["course_id"], entry["assignment_id"])
        idx = entry["override_index"]
        now = override_state(env)
        want = [i for i in entry["prior"][idx]["student_ids"] if i != sid] if idx < len(entry["prior"]) else None
        if want is None or idx >= len(now[0]) or now[0][idx]["student_ids"] != sorted(want):
            return done("the override has been changed since; nothing to undo.")
        card = target_card(tab, env, idx)
        if card is None:
            return done("could not tell which card on the form is the extensions override.")
        scratch = {"added": []}
        if not pick_students(tab, card, [{"id": sid, "number": number}], scratch, res) or scratch["added"] != [sid]:
            return done("could not find the student in the form; nothing was changed.")
        save_form(tab)
        tab.close()
        tab = rd.page.context.new_page()
        after = override_state(edit_form(tab, rd.base, entry["course_id"], entry["assignment_id"]))
        bad = [] if (after[0] == entry["prior"] and after[1] == entry["prior_dates"]) else ["the page does not match the recorded prior state"]
        entry["status"] = "undo mismatch" if bad else "undone"
        entry["undone_at"] = time.time()
        save_ext_log(entries)
        if not bad:
            set_excluded(sid, False)
        return done("; ".join(bad) if bad else "put the student back. Read back: matches the state before.", not bad)
    except Exception as e:
        return done(f"stopped by an error ({type(e).__name__}); check the assignment on Canvas.")
    finally:
        try:
            tab.close()
        except Exception:
            pass


def apply_all(rd):
    """Apply every assignment the preview marks for adding, one at a time, each exactly as a single Apply does. Stops at the first
    mismatch, error or Stop; assignments that are simply refused (no close date, several overrides...) are reported and skipped."""
    plan = extension_plan()
    todo = [r for r in plan["assignments"] if r["state"].startswith("included") and r["add_n"]]
    out = {"ok": True, "kind": "all", "added": 0, "skipped": 0, "message": "", "assignments": len(todo), "done": 0, "refused": 0}
    if not writes_allowed(rd.host):
        out.update(ok=False, message=f"writing is switched on only for {', '.join(WRITE_HOSTS)}, not {rd.host}.")
        return out
    log(f"Extensions: applying to {len(todo)} assignments, one at a time.")
    stopped = ""
    for i, r in enumerate(todo, 1):
        if STOP.is_set():
            stopped = f"stopped after {out['done']} of {len(todo)}"
            break
        with LOCK:
            EXT_JOB["progress"] = f"{i} of {len(todo)}"
        res = apply_extension(rd, r["id"])
        out["added"] += res["added"]
        out["skipped"] += res["skipped"]
        if res["ok"]:
            out["done"] += 1
        elif res["halt"]:
            out["ok"] = False
            stopped = f"stopped at assignment {i} of {len(todo)}: {res['message']}"
            break
        else:
            out["refused"] += 1
    out["ok"] = out["ok"] and not stopped
    out["message"] = (f"applied to {out['done']} of {len(todo)} assignments, {out['added']} student(s) added, {out['skipped']} skipped"
                      + (f", {out['refused']} refused" if out["refused"] else "") + ("; " + stopped if stopped else "") + ". Each is in the Applied list.")
    log("Extensions: " + out["message"])
    return out


UNDOABLE = ("applied", "mismatch", "saved")


def undo_all(rd):
    """Undo every entry of the Applied list that can be undone, newest first (so two applies on one assignment come off in the right
    order), each exactly as a single Undo. Stops at the first one that does not read back as the recorded state, or on Stop;
    entries that were changed by hand since are reported and skipped."""
    todo = [e for e in reversed(load_ext_log()) if e.get("status") in UNDOABLE and (e.get("added") or e.get("removed"))]
    out = {"ok": True, "kind": "all", "added": 0, "skipped": 0, "message": "", "assignments": len(todo), "done": 0, "refused": 0}
    if not writes_allowed(rd.host):
        out.update(ok=False, message=f"writing is switched on only for {', '.join(WRITE_HOSTS)}, not {rd.host}.")
        return out
    log(f"Extensions: undoing {len(todo)} entries, newest first.")
    stopped = ""
    for i, e in enumerate(todo, 1):
        if STOP.is_set():
            stopped = f"stopped after {out['done']} of {len(todo)}"
            break
        with LOCK:
            EXT_JOB["progress"] = f"{i} of {len(todo)}"
        res = undo_extension(rd, e["id"])
        out["added"] += res["added"]
        if res["ok"]:
            out["done"] += 1
        elif res["halt"]:
            stopped = f"stopped at entry {i} of {len(todo)}: {res['message']}"
            break
        else:
            out["refused"] += 1
    out["ok"] = not stopped
    out["message"] = (f"undone {out['done']} of {len(todo)} entries, {out['added']} student(s) taken off" + (f", {out['refused']} left alone" if out["refused"] else "")
                      + ("; " + stopped if stopped else "") + ".")
    log("Extensions: " + out["message"])
    return out


def run_ext_job(rd):
    job = EXT_JOB["job"] or {}
    try:
        if job.get("kind") == "apply":
            res = apply_extension(rd, job["assignment"])
        elif job.get("kind") == "all":
            res = apply_all(rd)
        elif job.get("kind") == "undo_all":
            res = undo_all(rd)
        elif job.get("kind") == "remove":
            res = remove_student(rd, job["student"])
        else:
            res = undo_extension(rd, job.get("entry"))
    finally:
        with LOCK:
            EXT_JOB.update(running=False, progress="")
    with LOCK:
        EXT_JOB["result"] = res


def moderation_report(arg):
    """For one read assignment: mark statistics, fails against the UG or PG boundary, submissions still to be marked,
    incomplete rubrics and a comparison of markers. Marks are score / points possible, as a percentage."""
    arg = arg if isinstance(arg, dict) else {}
    aid = str(arg.get("assignment_id") or "")
    data = load_submissions_file(aid)
    if not data:
        return None
    level = "pg" if arg.get("level") == "pg" else "ug"
    boundary = PASS_MARKS[level]
    points = data.get("points") or 0
    criteria = len(((data.get("rubric") or {}).get("criteria")) or [])
    subs = data["submissions"]
    rows = []                                         # graded: (percent, id, name, marker, submission)
    for x in subs:
        if x["score"] is None or x["excused"] or not points:
            continue
        rows.append((100.0 * x["score"] / points, x["id"], x["name"], (x["assessors"] or ["Marker not recorded"])[0], x))
    overall = box_stats([r[:3] for r in rows])
    fails = [r for r in rows if r[0] < boundary]
    out = {"title": data["title"], "course_name": data["course_name"], "points": points, "level": level, "boundary": boundary,
           "submissions": len(subs), "graded": len(rows), "stats": overall, "fails": len(fails),
           "fail_pct": 100.0 * len(fails) / len(rows) if rows else 0.0,
           "no_points": not points}
    waiting = [x for x in subs if x["score"] is None and x["grade"] is None and not x["excused"] and x["submitted_at"]]
    out["outstanding"] = {"n": len(waiting), "late": sum(1 for x in waiting if x["late"]),
                          "list": [{"id": x["id"], "name": x["name"], "number": x["number"], "submitted": x["submitted_at"]}
                                   for x in sorted(waiting, key=lambda x: x["submitted_at"])[:100]]}
    problems = []
    if criteria:
        for x in subs:
            if x["score"] is None or x["excused"]:
                continue
            by = {}
            for m in x["marks"]:
                by.setdefault(m["assessor"], {})[m["criterion"]] = m["points"]
            if not by:
                problems.append((x, "no rubric completed", (x["assessors"] or [""])[0]))
                continue
            for who, got in by.items():
                done = sum(1 for p in got.values() if p is not None)
                if done < criteria:
                    problems.append((x, f"{done} of {criteria} criteria scored", who))
    out["rubric"] = {"criteria": criteria, "n": len(problems),
                     "list": [{"id": x["id"], "name": x["name"], "number": x["number"], "grade": x["grade"], "marker": who, "problem": why}
                              for x, why, who in problems[:100]]}
    groups = {}
    for r in rows:
        groups.setdefault(r[3], []).append(r[:3])
    markers = []
    for who, items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        b = box_stats(items)
        rest = [r[0] for r in rows if r[3] != who]
        b["name"] = who
        b["fails"] = sum(1 for i in items if i[0] < boundary)
        b["drift"] = (b["mean"] - statistics.fmean(rest)) if rest else None
        b["flag"] = bool(b["drift"] is not None and b["n"] >= MIN_MARKER and len(rest) >= MIN_MARKER and abs(b["drift"]) >= DRIFT_PP)
        markers.append(b)
    out["markers"] = markers
    out["sample"] = moderation_sample(aid, level, rows, boundary, subs)
    return out


SUBS_COLUMNS = ["course_id", "course_name", "assignment_id", "assignment_title", "student_name", "student_number", "user_id",
                "attempt", "state", "grade", "score", "graded_at", "submitted_at", "late", "missing", "excused",
                "grader", "rubric", "comments"]
MARKS_COLUMNS = ["course_id", "course_name", "assignment_id", "assignment_title", "student_name", "student_number", "user_id",
                 "grade", "assessor", "assessment_score", "criterion", "criterion_points", "points", "rating", "comment"]


def submissions_csv(arg):
    """CSV text for one assignment (or every one read): kind 'summary' (a row per submission) or 'marks' (a row per rubric criterion)."""
    arg = arg if isinstance(arg, dict) else {}
    kind = "marks" if arg.get("kind") == "marks" else "summary"
    aid = str(arg.get("assignment_id") or "")
    with LOCK:
        ids = [aid] if aid else [k for k, v in SUBS["index"].items() if not v.get("skipped")]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(MARKS_COLUMNS if kind == "marks" else SUBS_COLUMNS)
    rows = 0
    for a in ids:
        data = load_submissions_file(a)
        for x in (data or {}).get("submissions", []):
            head = [data["course_id"], data["course_name"], a, data["title"], x["name"], x["number"], x["user_id"]]
            if kind == "marks":
                for m in x["marks"]:
                    w.writerow(head + [x["grade"], m["assessor"], m["assessment_score"], m["criterion"], m["criterion_points"],
                                       m["points"], m["rating"], m["comment"]])
                    rows += 1
            else:
                rubric = " | ".join(f"{m['criterion']}: {m['points']}/{m['criterion_points']}" + (f" ({m['rating']})" if m["rating"] else "")
                                    + (f" - {m['comment']}" if m["comment"] else "") for m in x["marks"])
                comments = " | ".join(f"{c['author']}: {c['text']}" for c in x["comments"])
                w.writerow(head + [x["attempt"], x["state"], x["grade"], x["score"], x["graded_at"], x["submitted_at"],
                                   x["late"], x["missing"], x["excused"], grader_text(x), rubric, comments])
                rows += 1
    return out.getvalue() if rows else None


def plan_steps(arg):
    """The ticked steps of a sync, in the order they run. The sweep reads every course's assignment list anyway,
    so ticking both Assignments and Extensions reads those pages once."""
    want = {k for k in arg if isinstance(k, str)} if isinstance(arg, list) else set()
    keys = [k for k, _ in SYNC_STEPS if k in want]
    if "extensions" in keys and "assignments" in keys:
        keys.remove("assignments")
    if "submissions" in keys and "extensions" not in keys and "assignments" not in keys:
        keys.insert(keys.index("submissions"), "assignments")      # submissions are read for the assignments on that list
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
             "submissions": lambda: (_flag(SUBS, reading=True), read_submissions(rd)),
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
                subr, subn, subv = SUBS["reading"], SUBS["note"], SUBS["version"]
                prog = progress_snapshot()
            return {"lines": lines, "next": nxt, "busy": BUSY.is_set(), "csv": RESULTS.exists(),
                    "cv": cv, "refreshing": refreshing, "finding": finding, "note": note,
                    "reading": reading, "snote": snote, "sv": sv, "areading": areading, "anote": anote, "av": av,
                    "subr": subr, "subn": subn, "subv": subv, "progress": prog}
        if op in ("courses", "refresh"):
            if want_courses(force=(op == "refresh")):
                CMDS.put(("courses", source["page"]))
            return courses_view()
        if op == "scope":
            set_scope(arg)
            return courses_view()
        if op == "view":
            if isinstance(arg, dict) and "year" in arg:
                set_year(arg["year"])
            return year_payload()
        if op == "students":
            if isinstance(arg, dict):
                return students_payload(str(arg.get("q") or ""), str(arg.get("ext") or ""))
            return students_payload(arg if isinstance(arg, str) else "")
        if op == "student":
            return student_detail(arg)
        if op == "students_read":
            with LOCK:
                start = not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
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
                free = not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if keys and free:
                    SYNC.update(keys=keys, step=0)
            if not keys:
                log("Nothing ticked: choose what to sync first.")
            elif not free:
                log("Busy: wait for the current task or press Stop.")
            else:
                CMDS.put(("sync", source["page"]))
            return None
        if op == "submissions":
            return submissions_payload(arg)
        if op == "moderation":
            return moderation_report(arg)
        if op == "submission":
            return submission_detail(arg)
        if op == "ext_plan":
            return extension_plan(arg)
        if op == "ext_log":
            return {"entries": ext_log_payload(), "running": EXT_JOB["running"], "result": EXT_JOB["result"], "progress": EXT_JOB["progress"]}
        if op in ("ext_apply_all", "ext_undo_all"):
            if not isinstance(arg, dict) or arg.get("confirm") != ("apply all" if op == "ext_apply_all" else "undo all"):
                return {"ok": False, "message": "Not confirmed."}
            with LOCK:
                free = not EXT_JOB["running"] and not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if free:
                    EXT_JOB.update(running=True, result=None, progress="", job={"kind": "all" if op == "ext_apply_all" else "undo_all"})
            if not free:
                return {"ok": False, "message": "Busy: wait for the current task or press Stop."}
            CMDS.put(("ext_job", source["page"]))
            return {"ok": True, "started": True}
        if op in ("ext_apply", "ext_undo"):
            arg = arg if isinstance(arg, dict) else {}
            key = str(arg.get("assignment_id") or "") if op == "ext_apply" else str(arg.get("entry") or "")
            if not key.isdigit() or (op == "ext_apply" and arg.get("confirm") != "apply") or (op == "ext_undo" and arg.get("confirm") != "undo"):
                return {"ok": False, "message": "Not confirmed."}
            with LOCK:
                free = not EXT_JOB["running"] and not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if free:
                    EXT_JOB.update(running=True, result=None, job={"kind": "apply", "assignment": key} if op == "ext_apply" else {"kind": "undo", "entry": key})
            if not free:
                return {"ok": False, "message": "Busy: wait for the current task or press Stop."}
            CMDS.put(("ext_job", source["page"]))
            return {"ok": True, "started": True}
        if op == "ext_remove":
            arg = arg if isinstance(arg, dict) else {}
            sid = str(arg.get("student") or "")
            with LOCK:
                known = sid in STUDENTS["by_id"]
            if not sid.isdigit() or not known or arg.get("confirm") != "remove":
                return {"ok": False, "message": "Not confirmed."}
            with LOCK:
                free = not EXT_JOB["running"] and not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if free:
                    EXT_JOB.update(running=True, result=None, job={"kind": "remove", "student": sid})
            if not free:
                return {"ok": False, "message": "Busy: wait for the current task or press Stop."}
            CMDS.put(("ext_job", source["page"]))
            return {"ok": True, "started": True}
        if op == "plan":
            return set_plan(arg)
        if op == "ext_exempt":
            return set_exempt(arg)
        if op == "ext_days":
            return set_default_days(arg) if arg is not None else {"days": default_days()}
        if op == "ext_min":
            return set_min_override(arg) if arg is not None else {"n": min_override()}
        if op == "moderation_note":
            return save_review_note(arg)
        if op == "moderation_redraw":
            return redraw_sample(arg)
        if op == "student_subs":
            return student_submissions(arg)
        if op == "submissions_csv":
            return submissions_csv(arg)
        if op == "submissions_read":
            ids = (str(arg.get("course_id") or ""), str(arg.get("assignment_id") or "")) if isinstance(arg, dict) else ("", "")
            if not all(x.isdigit() for x in ids):
                return None
            with LOCK:
                free = not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
                if free:
                    SUBS["reading"] = True
                    ONE.update(course=ids[0], assignment=ids[1])
            if free:
                CMDS.put(("submission_one", source["page"]))
            else:
                log("Busy: wait for the current task or press Stop.")
            return submissions_payload(arg)
        if op == "assignments":
            return assignments_payload(arg if isinstance(arg, str) else "")
        if op == "assignments_read":
            with LOCK:
                start = not STUDENTS["reading"] and not ASSIGN["reading"] and not SUBS["reading"] and not COURSES["finding"] and not COURSES["refreshing"] and not BUSY.is_set()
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
            return courses_view()
        if op in COMMANDS:
            if BUSY.is_set():
                log("Busy: wait for the current task or press Stop.")
            else:
                CMDS.put((op, source["page"]))
        elif op == "stop":
            STOP.set()
        elif op == "settings":
            return {"url": base, "host": host, "from_args": urlparse(ARGS_BASE[0]).netloc if ARGS_BASE else host}
        elif op in ("set_url", "forget"):
            with LOCK:
                busy = (STUDENTS["reading"] or ASSIGN["reading"] or SUBS["reading"] or COURSES["finding"] or COURSES["refreshing"] or BUSY.is_set())
            if busy:
                return {"error": "Busy: wait for the current task or press Stop on the Sync tab first."}
            if op == "set_url":
                new = clean_canvas_url((arg or {}).get("url") if isinstance(arg, dict) else None)
                if not new:
                    return {"error": "That is not a web address. It should look like https://canvas.example.ac.uk"}
                if new == base:
                    return {"error": "Lighthouse is already using " + new}
                save_settings(dict(load_settings(), url=new))
                log(f"Canvas address changed to {new}. Restarting...")
                CMDS.put(("relaunch", source["page"]))
                return {"ok": True, "url": new}
            if arg != "forget everything":
                return {"error": "Not confirmed."}
            n = forget_everything()
            log(f"Forgot everything ({n} items). Restarting...")
            CMDS.put(("relaunch", source["page"]))
            return {"ok": True}
        elif op == "clear":
            RESULTS.unlink(missing_ok=True)
            log("Results cleared.")
        elif op == "csv":
            return RESULTS.read_text(encoding="utf-8") if RESULTS.exists() else None
        return None

    ctx.expose_binding("__audit", gate)       # before the script that calls it
    swap_panel(ctx, host)


# ---- which Canvas site (owner's request, 2026-12-19) ---------------------------------------------------------
# The address can be changed in Settings, so a test copy of Canvas (for example liverpool.beta.instructure.com)
# can be used without any risk to the live site. Each site's data is kept apart: the files at the top of data/
# belong to the site named in data/site.txt, and the others wait in data/sites/<host>/.
def clean_canvas_url(text):
    """'canvas.example.ac.uk', 'https://Canvas.Example.ac.uk/courses/5' -> 'https://canvas.example.ac.uk'; None if not an https address."""
    text = (text or "").strip().strip("\"'") if isinstance(text, str) else ""
    if not text:
        return None
    if "://" not in text:
        text = "https://" + text
    u = urlparse(text)
    if u.scheme != "https" or not u.hostname or "." not in u.hostname or re.search(r"[\s/\\@]", u.netloc):
        return None
    return "https://" + u.netloc.lower()


def load_settings():
    try:
        d = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(d):
    write_json(SETTINGS_FILE, d)


def site_dir(host):
    return SITES / re.sub(r"[^a-z0-9.-]", "_", host.lower())


def switch_site(host, assumed):
    """Before anything is loaded: if the files in data/ belong to another site, put them away and bring back this site's.
    Files from before sites were tracked are taken to belong to `assumed` (the address the program was started with)."""
    DATA.mkdir(exist_ok=True)
    mine = [p for p in DATA.iterdir() if p.name not in KEEP]
    try:
        current = SITE_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        current = ""
    current = current or (assumed if mine else host)
    if current != host:
        away = site_dir(current)
        for p in mine:
            away.mkdir(parents=True, exist_ok=True)
            target = away / p.name
            if target.exists():                         # should not happen; never overwrite
                target = away / (p.name + ".older")
            shutil.move(str(p), str(target))
        back = site_dir(host)
        if back.is_dir():
            for p in list(back.iterdir()):
                shutil.move(str(p), str(DATA / p.name))
            back.rmdir()
        log(f"Canvas site is now {host}; the data of {current} is kept apart.")
    SITE_FILE.write_text(host, encoding="utf-8")


def forget_everything():
    """Delete everything Lighthouse has learned, for every site: courses, students, grades, notes, results, logs of work.
    Kept: your Canvas address (Settings), the browser profile (your Canvas login) and the running log."""
    n = 0
    for p in list(DATA.iterdir()):
        if p.name in KEEP and p.name != "sites":
            continue
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink()
        n += 1
    return n


def base_after_restart():
    return clean_canvas_url(load_settings().get("url")) or ARGS_BASE[0]


def relaunch(base):
    """Start this program again on `base` (after the old one has closed its browser window)."""
    detach = ({"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
              if os.name == "nt" else {"start_new_session": True})
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), base], cwd=str(Path(__file__).resolve().parent), close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detach)


# ---- development mode (--dev) --------------------------------------------------
# Chrome runs as its own program with the audit profile, so restarting this program
# leaves the window and its Canvas login alone. Chrome then listens for this program
# on 127.0.0.1:DEV_PORT: any program on this computer could use that port to drive the
# browser (and your Canvas session). That is why it is only ever on with --dev.
RESTART = 75
ARGS_BASE = []           # the address the program was started with (Settings may override it)
CHROME_FLAGS = []        # extra Chrome flags (tests add --headless=new)
CHROME_PATHS = (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
                "/opt/google/chrome/chrome")
CHROME_NAMES = ("chrome", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge")   # Linux and macOS


def find_chrome():
    """Path of an installed Chrome-family browser, or None."""
    exe = next((p for p in map(os.path.expandvars, CHROME_PATHS) if os.path.exists(p)), None)
    return exe or next(filter(None, map(shutil.which, CHROME_NAMES)), None)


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
    exe = find_chrome()
    if not exe:
        raise RuntimeError("Chrome not found.")
    detach = ({"creationflags": getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
              if os.name == "nt" else {"start_new_session": True})
    subprocess.Popen([exe, f"--remote-debugging-port={DEV_PORT}", f"--user-data-dir={PROFILE}",
                      "--no-first-run", "--no-default-browser-check", *CHROME_FLAGS, base],
                     **detach, close_fds=True,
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
    if sys.stdout is None or sys.stderr is None:     # started from the icon, with no console: keep what it says in a file
        DATA.mkdir(exist_ok=True)
        f = open(DATA / "lighthouse.log", "w", encoding="utf-8", buffering=1)
        sys.stdout, sys.stderr = sys.stdout or f, sys.stderr or f
    parsed = parse_args(sys.argv[1:])
    if not parsed:
        sys.exit(__doc__)
    base, dev = parsed
    if dev and not os.environ.get("AUDIT_CHILD"):
        sys.exit(supervise())
    ARGS_BASE.append(base)
    base = clean_canvas_url(load_settings().get("url")) or base          # an address chosen in Settings wins over the one on the command line
    host = urlparse(base).netloc
    SITE["host"] = host
    switch_site(host, urlparse(ARGS_BASE[0]).netloc)
    from playwright.sync_api import sync_playwright

    PROFILE.mkdir(parents=True, exist_ok=True)
    load_courses()
    load_scope()
    load_view()
    load_students()
    load_assignments()
    load_submissions_index()
    if dev:    # lets a local test script talk to the sidebar's binding; dev mode already opens the debug port
        (DATA / "dev_token").write_text(TOKEN, encoding="utf-8")
    again = False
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
            ctx = None
            try:
                ctx = p.chromium.launch_persistent_context(channel="chrome", **opts)
            except Exception as e:
                exe = find_chrome()       # Chromium or Edge from the system (Linux), or Chrome somewhere unusual
                if exe:
                    try:
                        ctx = p.chromium.launch_persistent_context(executable_path=exe, **opts)
                    except Exception as e2:
                        log(f"Could not start {exe} ({e2}).")
                else:
                    log(f"Could not start installed Chrome ({e}).")
            if ctx is None:   # last resort: Playwright's own Chromium (needs `playwright install chromium`)
                log("Using Playwright's bundled Chromium.")
                ctx = p.chromium.launch_persistent_context(**opts)
        install_panel(ctx, base)
        if not dev or not any(urlparse(pg.url).netloc == host for pg in ctx.pages):
            (ctx.pages[0] if ctx.pages else ctx.new_page()).goto(base)
        log("Log in to Canvas in the browser window; the Lighthouse sidebar appears on Canvas pages.")

        front = lambda: [PANEL_FILE, *sorted(ASSETS.glob("*"))]
        seen_front, seen_back, ticks, again = stamps(front()), stamps([Path(__file__)]), 0, False
        no_tab_since = 0
        try:
            while True:
                try:
                    cmd, tab = CMDS.get_nowait()
                except queue.Empty:
                    live = [pg for pg in ctx.pages if not pg.is_closed()]
                    if not live:
                        # dev mode owns no browser: Chrome may be between tabs, so give it two minutes to show one again
                        if not dev or (ctx.browser is not None and not ctx.browser.is_connected()):
                            raise RuntimeError("no window")
                        no_tab_since = no_tab_since or time.time()
                        if time.time() - no_tab_since > 120:
                            raise RuntimeError("no window for two minutes")
                        time.sleep(0.5)
                        continue
                    no_tab_since = 0
                    try:
                        live[0].wait_for_timeout(300)   # also keeps the browser connection serviced
                    except Exception:
                        # that tab closed or navigated under us (a spare tab from a read, say): quit only if the browser itself is gone
                        if not dev and not [pg for pg in ctx.pages if not pg.is_closed()]:
                            raise
                        if dev and ctx.browser is not None and not ctx.browser.is_connected():
                            raise
                        time.sleep(0.3)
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
                if cmd == "relaunch":
                    again = True
                    break
                STOP.clear()
                BUSY.set()
                try:
                    {"probe": probe, "run": sweep, "courses": refresh_courses,
                     "admin": find_admin_courses, "students": read_students, "assignments": read_assignments,
                     "sync": run_sync, "submission_one": read_one_submissions, "ext_job": run_ext_job}[cmd](Reader(tab, base))
                except Exception as e:
                    log(f"Error: {e}")
                finally:
                    BUSY.clear()
        except Exception as e:
            why = f"{type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else 'no detail'}"
            if dev and cdp_up():
                # Chrome is still running: only our connection to it dropped, so reconnect (the supervisor restarts this program)
                log(f"Lost the connection to Chrome ({why}); Chrome is still open, reconnecting.")
                time.sleep(2)
                sys.exit(RESTART)
            log(f"Browser window closed ({why}). Exiting.")
        if again and not dev:
            try:
                ctx.close()
            except Exception:
                pass
    if again:
        if dev:
            sys.exit(RESTART)             # the supervisor starts it again, reading the new address; Chrome stays open
        time.sleep(1.5)                   # let Chrome let go of its profile folder
        relaunch(base_after_restart())


if __name__ == "__main__":
    main()
