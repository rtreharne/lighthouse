# Lighthouse (Canvas extension audit): working notes for Claude

A standalone tool for teachers to audit (and later apply) individual assignment extensions across their Canvas courses. **Independent of the Lighthouse LTI app**: no shared code, architecture or data. Do not import from or refer to it.

One exception, requested by the owner on 2026-12-18: this tool takes the LTI app's *look*. `assets/` holds copies of its Cormorant Garamond font (SIL OFL, licence in `assets/OFL.txt`) and its lighthouse sketch (resized), and the panel follows its palette (ink `#1a1a1a`, muted `#8a8a8a`, line `#e6e6e6`, paper white), letterspaced wordmark and hairline rule. Assets only: still no code, architecture or data shared.

## Ground rules

- **Read-only for now.** No writes to Canvas until the owner says so, and then only with dry-run, explicit confirmation, and a record of prior state.
- **No Canvas API.** The program never requests `/api/` itself (`Reader.get` refuses it). It reads ordinary UI pages and the `ENV` object embedded in them. The Canvas front end may call its own API; that is fine.
- **Local only.** No web app, no server at all (the control panel is injected into the audit window; the owner chose this over a `127.0.0.1` control page on 2026-12-18), no telemetry, no uploads. The panel's one Playwright binding (`window.__audit`) must keep refusing any caller that is not the top frame of the Canvas host (`trusted_frame`), and panel text must stay `textContent` (log lines contain course names). Everything stays on the machine (`data/`, git-ignored). Support-plan data is special-category (health/disability) under UK GDPR: keep it local, log what changed rather than why.
- **Super slim.** One dependency (Playwright). Plain Python, no framework, no build step. Ask before adding anything.
- **Assignments only.** Quizzes are out of scope; ignore them.
- British English.

## Context

- Runs on a university managed Windows desktop (MWS) with Chrome. Chrome extensions can't be loaded there, so the tool is a local Python program driving its own Chrome window (own profile in `data/profile/`) via Playwright with `channel="chrome"` (falls back to bundled Chromium).
- The user logs in to Canvas themselves in that window: Microsoft SSO with MFA. Whether SSO accepts the automated window is unverified.
- Teachers run it per course; it sweeps all of the teacher's courses whose SIS ID matches `BIOSX-20YZ` (X 101..399, Y start year, Z = Y + 1; read as `BIOS101-202627`, **format unconfirmed**).
- Targets: `https://canvas.uniwebdev.co.uk` (dev), then `https://canvas.liverpool.ac.uk`.

## Course switcher

- Courses come from the ordinary `/courses` page (server-rendered, no paging; `my_courses_table` and `past_enrollments_table`; verified 2026-12-18 on the owner's account: 1,156 rows). `parse_courses` is tested on a fixture shaped like those rows. Favourites are not used for ranking: Canvas stars nearly everything.
- **Admin courses** are not on that page. `/accounts/N` renders its course list with JavaScript from the API, so this program cannot read it without calling `/api/` (forbidden above). Instead: `discover_accounts` lets Canvas render `/accounts` in a spare tab and reads the links; the switcher offers "search all courses in <account>" which navigates to Canvas's own `/accounts/N?search_term=...` (verified to pre-fill and run the search). A bare number jumps to `/courses/N`.
- Decided by the owner (2026-12-18): keep the no-API rule. Searching admin accounts *inside* the sidebar as you type would need `/api/v1/accounts/N/courses?search_term=` calls, so admin search stays a hand-off to Canvas's own page. Don't add API calls to speed it up.
- **Scope** (owner's request, 2026-12-18): a saved limit in `data/scope.json` with two filters, `codes` (substrings of the course code only: what follows the 6-digit year up to ` - `; see `course_code`) and `terms` (the year in the name or the term column, dashes ignored). Commas are OR; a course must pass both. Applied to the switcher list and to `sweep`'s course list. `courses_payload` filters server-side and reports `total`; `clean_scope` caps sizes and is all the binding's `scope` op trusts.
- **Admin courses by limit** (owner's request, 2026-12-18): `find_admin_courses` visits Canvas's own `/accounts/N?search_term=...` page for every admin account in a spare tab, clicks through its pager (15 a page, `Next page`) and reads the rows (`admin_courses`); no `/api/` request from this program. It searches by the term when the limit has one, else by the code words, then applies `in_scope`. Results live in `COURSES["admin"]` (saved in `data/courses.json`, role "Admin") and are merged into `courses_payload` minus courses already on the owner's list. It refuses to run without a limit, and honours Stop.
- Account IDs and names are read-only reference data kept in `data/courses.json`; unlike student data they aren't sensitive, but the file stays git-ignored with everything else in `data/`.

## Development mode

`python audit.py <url> --dev` (owner's request, 2026-12-18): Chrome is started as its own process with `--remote-debugging-port=9222` on the audit profile, and this program attaches over CDP instead of owning the browser. That lets the window and login outlive restarts; `panel.js` and `assets/` are hot-swapped, and a change to `audit.py` makes the child exit with code 75 so the supervisor restarts it. The open debugging port is a local attack surface (any local process can drive the browser and the Canvas session), so it must stay **off by default** (`parse_args` is tested for that) and never be enabled for the normal run. Don't add other flags that open ports.

## Masterplan

1. **Phase 1: read-only audit** (code written, untested against real Canvas).
   Course list → settings page SIS ID → syllabus page assignment links → assignment edit page `ENV.ASSIGNMENT_OVERRIDES`; keep individual-student overrides; CSV out.
2. **Phase 2: verify on real Canvas** (next). Run **Probe current tab** on a course settings page and an assignment edit page; fix selectors/paths in `audit.py` (top of file) to match. Confirm the SIS format and that the `/courses` page lists all the teacher's courses (paging? JS-rendered?).
3. **Phase 3: reporting.** Resolve student IDs to names/numbers from UI pages (People page); match overrides against a local plan file (CSV: student identifier, adjustment type, amount) to show missing, correct and conflicting extensions.
4. **Phase 4: apply extensions (only when the owner asks).** Drive the real edit form (add student override, Save); never build requests. Dry-run preview, confirmation, per-student result log, previous state recorded for undo.

## Open questions

- Exact SIS ID format with a real example.
- Plan file layout (student identifier: SIS user ID or email? adjustment: days or a fixed date?).
- Does Chrome on MWS start under Playwright, and does Microsoft SSO accept the window?
- Do the assumed page structures hold (`#course_sis_source_id`, syllabus links, `ENV.ASSIGNMENT_OVERRIDES`)?
- Section and group overrides are ignored; individual-student only. Confirm that's right.

## Layout

- `audit.py`: settings, parsing, browser work, the binding behind the panel, `--dev`.
- `panel.js`: the sidebar (HTML/CSS/JS in one file; `__HOST__`, `__FONT__`, `__SKETCH__` are filled in by `render_panel`).
- `assets/`: font, licence and sketch, inlined into the panel as base64 at start-up (no URLs, so Canvas's CSP has nothing to block).
- `test_audit.py`: `python -m unittest`, no browser needed.
- `data/`: results and browser profile; git-ignored; delete `data/profile/` to log out.

## Status

- 2026-12-18 (course switcher): Courses tab (fuzzy search over 1,156 courses, Alt+K, Enter to go, course-ID jump, admin-account search handoff) built and tried live in the dev window against real Canvas: 6 admin accounts found, searches and navigation work. Phase 2 questions answered along the way: `/courses` lists everything with no paging; SSO accepts the window.
- 2026-12-18 (latest): Lighthouse look (font, sketch, landing page) and `--dev` mode added; tested on a throwaway profile (Chrome survives restarts, live panel swap, one panel per page). Not yet used against real Canvas.
- 2026-12-18 (later): Chrome starts under Playwright on MWS and Microsoft SSO accepts the window (owner logged in to canvas.liverpool.ac.uk). Control page replaced by an in-window panel; unit tests and a fake-Canvas smoke test pass; not yet used on real Canvas.
- 2026-12-18: project created; phase 1 code and unit tests written on a Linux dev box, not yet run on Windows or against Canvas.
