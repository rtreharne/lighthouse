# Lighthouse (Canvas extension audit): working notes for Claude

A standalone tool for teachers to audit (and later apply) individual assignment extensions across their Canvas courses. **Independent of the Lighthouse LTI app**: no shared code, architecture or data. Do not import from or refer to it.

One exception, requested by the owner on 2026-12-18: this tool takes the LTI app's *look*. `assets/` holds copies of its Cormorant Garamond font (SIL OFL, licence in `assets/OFL.txt`) and its lighthouse sketch (resized), and the panel follows its palette (ink `#1a1a1a`, muted `#8a8a8a`, line `#e6e6e6`, paper white), letterspaced wordmark and hairline rule. Assets only: still no code, architecture or data shared.

Owner's request, 2026-12-19: Inter (Latin 400 and 500 woff2 from `@fontsource/inter`, SIL OFL, licence in `assets/OFL-Inter.txt`) is the partner font for the dense parts (list rows, details, meta and progress lines); Cormorant stays for the wordmark, titles, tabs and search. Inlined as base64 like Cormorant (`__INTER400__`, `__INTER500__`).

## Ground rules

- **Read-only for now.** No writes to Canvas until the owner says so, and then only with dry-run, explicit confirmation, and a record of prior state.
- **No Canvas API.** The program never requests `/api/` itself (`Reader.get` refuses it). It reads ordinary UI pages and the `ENV` object embedded in them. The Canvas front end may call its own API; that is fine.
  - **One exception, owner's decision 2026-12-19: read-only GraphQL for submissions.** Grades, rubric marks, comments and markers are only practical to read through Canvas's own `/api/graphql`, so `Reader.graphql(name, variables)` may POST the queries listed in `QUERIES` (and nothing else: the text never comes from a caller, `check_query` refuses anything but a plain `query`, no mutations, no REST `/api/` paths; `Reader.get` still refuses those). A test enforces it. Anonymously marked assignments are skipped (`SUBS_SKIP_ANONYMOUS`) so names are never put back on them. Do not widen the list or add other API use without asking.
- **Local only.** No web app, no server at all (the control panel is injected into the audit window; the owner chose this over a `127.0.0.1` control page on 2026-12-18), no telemetry, no uploads. The panel's one Playwright binding (`window.__audit`) must keep refusing any caller that is not the top frame of the Canvas host (`trusted_frame`), and panel text must stay `textContent` (log lines contain course names). Everything stays on the machine (`data/`, git-ignored). Support-plan data is special-category (health/disability) under UK GDPR: keep it local, log what changed rather than why.
- **Super slim.** One dependency (Playwright). Plain Python, no framework, no build step. Ask before adding anything.
- **Assignments only.** Quizzes are out of scope; ignore them.
- British English.

## Context

- Runs on a university managed Windows desktop (MWS) with Chrome. Chrome extensions can't be loaded there, so the tool is a local Python program driving its own Chrome window (own profile in `data/profile/`) via Playwright with `channel="chrome"` (falls back to bundled Chromium).
- The user logs in to Canvas themselves in that window: Microsoft SSO with MFA. Whether SSO accepts the automated window is unverified.
- The owner is an admin. The sweep covers the courses inside the saved limit (own and admin ones); it no longer filters on SIS ID (that old idea is kept only in `match_sis`, used by Probe).
- Targets: `https://canvas.uniwebdev.co.uk` (dev), then `https://canvas.liverpool.ac.uk`.

## Course switcher

- Courses come from the ordinary `/courses` page (server-rendered, no paging; `my_courses_table` and `past_enrollments_table`; verified 2026-12-18 on the owner's account: 1,156 rows). `parse_courses` is tested on a fixture shaped like those rows. Favourites are not used for ranking: Canvas stars nearly everything.
- **Admin courses** are not on that page. `/accounts/N` renders its course list with JavaScript from the API, so this program cannot read it without calling `/api/` (forbidden above). Instead: `discover_accounts` lets Canvas render `/accounts` in a spare tab and reads the links; the **Admin tab** (shown only when accounts were found) offers "search all courses in <account>" which navigates to Canvas's own `/accounts/N?search_term=...` (verified to pre-fill and run the search). A bare number jumps to `/courses/N`.
- Decided by the owner (2026-12-18): keep the no-API rule. Searching admin accounts *inside* the sidebar as you type would need `/api/v1/accounts/N/courses?search_term=` calls, so admin search stays a hand-off to Canvas's own page. Don't add API calls to speed it up.
- **Scope** (owner's request, 2026-12-18): a saved limit in `data/scope.json` with two filters, `codes` (substrings of the course code only: what follows the 6-digit year up to ` - `; see `course_code`) and `terms` (the year in the name or the term column, dashes ignored). Commas are OR; a course must pass both. Applied to the switcher list and to `sweep`'s course list. `courses_payload` filters server-side and reports `total`; `clean_scope` caps sizes and is all the binding's `scope` op trusts.
- **Admin courses by limit** (owner's request, 2026-12-18): `find_admin_courses` visits Canvas's own `/accounts/N?search_term=...` page for every admin account in a spare tab, clicks through its pager (15 a page, `Next page`) and reads the rows (`admin_courses`); no `/api/` request from this program. It searches by the term when the limit has one, else by the code words, then applies `in_scope`. Results live in `COURSES["admin"]` (saved in `data/courses.json`, role "Admin") and are merged into `courses_payload` minus courses already on the owner's list. It refuses to run without a limit, and honours Stop.
- Account IDs and names are read-only reference data kept in `data/courses.json`; unlike student data they aren't sensitive, but the file stays git-ignored with everything else in `data/`.

## Students (owner's request, 2026-12-18)

- Search by student across all courses in the limit: `read_students` renders `/courses/N/users` in a spare tab and scrolls to the end (50 rows a load), keeping Name, SIS ID, Role, Section and the Canvas user ID from the row link. `student_rows` keeps role Student only and takes the 9-digit student number from the SIS ID (else the login ID). Verified 2026-12-18: 530 and 545 students on two courses, 3 without a number; about 40 s per 500-student course.
- Index in `data/students.json` (git-ignored; resumable, courses read in the last day are skipped). Searching and the student page run server-side (`find_students`, `student_detail`); the page never holds the whole index. Extensions on a student's page come from the last `data/results.csv`.
- Support-plan matching (a local plan CSV plus a Canvas marker) is not built: the owner still has to say the plan file's columns and what marks a plan in Canvas.
- **Binding token.** A Playwright binding is visible to every script on a Canvas page (it loads third-party ones), and the data is now student names and numbers. So each run makes a random `TOKEN`; it is filled into `panel.js` (`__TOKEN__`), kept in its closure, and `gate` refuses any call without it (`token_ok`). In `--dev` the token is also written to `data/dev_token` so local test scripts can call the binding; dev mode already opens the debug port, which is the bigger hole.

## Submissions (owner's request, 2026-12-19)

- Per assignment: grade, score, dates, late/missing/excused, markers (rubric assessor names), every rubric mark (criterion, points, rating, comment) and comments. Read 50 submissions a request (~1 s each page; a 540-student assignment takes ~50 s). Stored as plain JSON, one file per assignment in `data/submissions/<id>.json` plus `index.json` (git-ignored; student data: grades and comments, keep local, log counts only). **No SQLite** (owner, 2026-12-19): keep JSON files.
- `read_assignment_submissions` (one), `read_submissions` (sweep: every assignment with a deadline in the limit; those read in the last day skipped; needs the Assignments list, which the Sync plan adds automatically). Panel: click an assignment on the Assignments tab to open its page (Read submissions, search students, student rubric/comments, two CSV downloads); Sync tick box "Submissions". Ops: `submissions`, `submission`, `student_subs`, `submissions_csv`, `submissions_read`.
- Verified live 2026-12-19 on LIFE707-202627 (150 submissions, 150 with rubric marks, 158 comments, 6 markers) and several BIOS assignments. Markers come from rubric assessors only; assignments graded without a rubric show no marker. The sweep across the whole limit is untried.

- **Moderation report** (owner's request, 2026-12-19; `moderation_report`, op `moderation`, button on the assignment page): marks as score / points possible. Mean, median, sd, range, fails against the UG (40) or PG (50) boundary (`PASS_MARKS`), outstanding marking (submitted, no score, not excused), rubric problems (a graded mark with no rubric, or fewer scored criteria than the rubric has), and a marker comparison on interactive horizontal boxplots (SVG, built with `setAttribute`/`textContent`). Marker = first rubric assessor; a marker is flagged when their mean is 5+ points (`DRIFT_PP`) from everyone else's with 5+ marks each (`MIN_MARKER`). One assignment at a time so far; a course-wide or multi-assignment report is not built. **Moderation sample** (owner's request, 2026-12-19; `moderation_sample`): all fails plus 10% of each band from the pass mark (`SAMPLE_EDGES`, `SAMPLE_FRACTION`, rounded up), drawn once and kept in `data/moderation/<assignment>.json` with the ticks and notes (ops `moderation_note`, `moderation_redraw`; notes may name students, so local only and never logged). Rows link to SpeedGrader (`/courses/N/gradebook/speed_grader?assignment_id=&student_id=`, a plain link, not an API call); the student page shows the whole rubric (`submission_detail` adds `criteria`) and flags unmarked criteria; a hover preview (`peekable`) shows the marks without leaving the report.

## Assignments tab (owner's request, 2026-12-18)

- Index of every assignment with a deadline (a due date, or "Multiple Dates"), quizzes excluded (`.icon-quiz` rows and New Quizzes), across the limited courses. `list_assignments` reads the rendered `/assignments` page (`.assignment-date-due time[datetime]`, ISO UTC), `read_assignments` stores it per course in `data/assignments.json` (git-ignored; no student data), `find_assignments` searches it server-side (title or course words; coming deadlines first). The sweep feeds the same index.
- Wait on `.ig-row`, not on the first `a[href*="/assignments/"]`: that can be a hidden Syllabus link and the wait then times out and returns nothing. An empty read is not cached.
- Opens assignments in a new tab (a plain link would reload the panel); from full page mode the panel drops back to the sidebar.

## Development mode

`python audit.py <url> --dev` (owner's request, 2026-12-18): Chrome is started as its own process with `--remote-debugging-port=9222` on the audit profile, and this program attaches over CDP instead of owning the browser. That lets the window and login outlive restarts; `panel.js` and `assets/` are hot-swapped, and a change to `audit.py` makes the child exit with code 75 so the supervisor restarts it. The open debugging port is a local attack surface (any local process can drive the browser and the Canvas session), so it must stay **off by default** (`parse_args` is tested for that) and never be enabled for the normal run. Don't add other flags that open ports.

## Canvas site, Settings and Forget everything (owner's request, 2026-12-19)

- The Canvas address is chosen in **Settings** (the gear in the panel bar), saved in `data/settings.json`, and wins over the address on the command line. The owner set it to the beta copy, `https://liverpool.beta.instructure.com`, before any writing feature exists, so nothing can touch the live site by accident. The bar always shows the host. `clean_canvas_url` validates (https only, no credentials or paths). Ops `settings`, `set_url`, `forget`; both refuse while a read is running; `forget` needs the exact confirmation string.
- **Each site's data is kept apart** (`switch_site`, run before anything loads): the files at the top of `data/` belong to the site in `data/site.txt`; another site's files wait in `data/sites/<host>/` and are swapped back when that site is used. Files from before this existed are taken to belong to the command-line address. `KEEP` lists what is never moved or forgotten (profile, sites, settings.json, site.txt, dev_token, lighthouse.log).
- **Forget everything** deletes all stored data for every site (including `data/sites/`), keeps the address and the browser profile (the login), then relaunches. A change of address also relaunches: in `--dev` the child exits 75 (Chrome stays open), otherwise the browser is closed and a new process started (`relaunch`).
- Verified live 2026-12-19: switched beta, example.com, beta with the data following each site; forget wiped everything and restarted; the live data was copied aside first and restored identical.
- Planned next, not built: extensions that write only the close date (`lock_at`), default 7 days set in admin, an assignment can be exempt from extensions and upcoming deadlines with no extension are exempt from the start, and a student with an entitlement gets it on all their assignments. This needs the read-only ground rule above rewritten first.

## Masterplan

1. **Phase 1: read-only audit** (rewritten and verified 2026-12-18 on two courses). Limited course list (own + admin) → `/assignments` rendered in a spare tab for the assignment links (the raw page has none; New Quizzes, `quiz_lti`, are dropped) → raw assignment edit page `ENV.ASSIGNMENT` and `ENV.ASSIGNMENT_OVERRIDES` (each override has `student_ids`, `students` [{id, name}], `due_at`, `unlock_at`, `lock_at`) → `extension_rows`: one row per student, set against the assignment's own dates → `data/results.csv`. Admin-only courses read the same way.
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
- `install-shortcuts.ps1`: Desktop and Start-menu shortcuts (`pythonw.exe audit.py <url>`, normal run, no `--dev`); the user runs it in their own terminal, as shortcuts under %APPDATA% should not be made from the app's sandbox. `make_icon.py` draws `assets/lighthouse.ico` (SVG rendered with Playwright, no new dependency). With no console, `main()` sends output to `data/lighthouse.log`.
- `tools/`: the installer bundles (owner's request, 2026-12-19). `build_bundle.py` (run by the maintainer) downloads the python.org embeddable Python (sha256 pinned in the script) and PyPI wheels into `build/` and writes `dist/lighthouse-windows-x64.zip` and `dist/lighthouse-linux-x64.tar.gz` (both git-ignored). `install.py` (shipped in the bundle; asks for the Canvas address, or takes `--url`; owner's decision 2026-12-19: no Liverpool default, the tool is for any Canvas site) installs the wheels offline into `lib/` (which `audit.py` puts on `sys.path`), clears the Mark of the Web, and makes shortcuts (PowerShell `-EncodedCommand`, so execution policy does not apply; Linux `.desktop`). Windows ships its own Python; Linux uses the system Python 3.9+ and wheels for 3.10-3.13. Linux is supported: `find_chrome` looks for Chrome, Chromium or Edge, and `start_dev_chrome` detaches properly on POSIX. Verified: Windows bundle installs and starts; Linux bundle installs and the unit tests pass under Ubuntu (WSL, no Chrome or display there, so a real Linux launch is untried). Do not test shortcuts from the app's sandbox (they land under %APPDATA%): use `--no-shortcuts`.
- `docs/`: the GitHub Pages landing page (rtreharne.github.io/lighthouse; Pages source main, /docs): the panel's look, install steps and download links to the latest GitHub release assets. Static, no scripts, nothing tracked.
- `data/`: results and browser profile; git-ignored; delete `data/profile/` to log out.

## Status

- 2026-12-18 (course switcher): Courses tab (fuzzy search over 1,156 courses, Alt+K, Enter to go, course-ID jump, admin-account search handoff) built and tried live in the dev window against real Canvas: 6 admin accounts found, searches and navigation work. Phase 2 questions answered along the way: `/courses` lists everything with no paging; SSO accepts the window.
- 2026-12-18 (latest): Lighthouse look (font, sketch, landing page) and `--dev` mode added; tested on a throwaway profile (Chrome survives restarts, live panel swap, one panel per page). Not yet used against real Canvas.
- 2026-12-18 (later): Chrome starts under Playwright on MWS and Microsoft SSO accepts the window (owner logged in to canvas.liverpool.ac.uk). Control page replaced by an in-window panel; unit tests and a fake-Canvas smoke test pass; not yet used on real Canvas.
- 2026-12-18 (assignments): Assignments tab built and tried on BIOS103/BIOS203 (6 with deadlines; quizzes excluded). Not yet read across the whole limit.
- 2026-12-18 (students): Students tab built (read People pages, live search by name or number, student page with courses and extensions); binding token added. Not yet run across the whole limit; plan matching still to do.
- 2026-12-18 (sweep speed): 177 s -> 15 s for the same two courses with identical rows. Canvas takes ~10-15 s server-side to draw most assignment edit pages (x-runtime; no throttling: rate-limit bucket stayed at 700), so the sweep (a) opens only the edit pages of assignments the rendered list marks "Multiple Dates" (`ONLY_MULTIPLE_DATES`; checked against a full read: 6 courses with content, 0 missed; set it False for a thorough but slow sweep) and (b) fetches them `EDIT_AT_ONCE`=3 at a time via `Reader.get_many` (GET only, same guards). The list must be allowed to finish drawing first or the marker is missing. Known blind spot: an assignment assigned *only* to overrides with a single date group may not say "Multiple Dates"; that is an assign-to setup with no base date to extend.
- 2026-12-18 (sweep): rewritten and run on BIOS103 and the admin-only BIOS203: 37 assignments in 177 s (about 5 s each: slow, a full limit would take hours), 4 individual overrides covering 69-93 students each, due dates unchanged and lock dates 7 or 14 days later: cohort-wide windows, not single-student extensions. No small (1-5 student) overrides seen yet. Student numbers (SIS user IDs) are not in the override data; People page still to read.
- 2026-12-18: project created; phase 1 code and unit tests written on a Linux dev box, not yet run on Windows or against Canvas.
