# Extension audit: working notes for Claude

A standalone tool for teachers to audit (and later apply) individual assignment extensions across their Canvas courses. **Independent of the Lighthouse LTI app**: no shared code, architecture or data. Do not import from or refer to it.

## Ground rules

- **Read-only for now.** No writes to Canvas until the owner says so, and then only with dry-run, explicit confirmation, and a record of prior state.
- **No Canvas API.** The program never requests `/api/` itself (`Reader.get` refuses it). It reads ordinary UI pages and the `ENV` object embedded in them. The Canvas front end may call its own API; that is fine.
- **Local only.** No web app, no server beyond a control page on `127.0.0.1`, no telemetry, no uploads. Everything stays on the machine (`data/`, git-ignored). Support-plan data is special-category (health/disability) under UK GDPR: keep it local, log what changed rather than why.
- **Super slim.** One dependency (Playwright). Plain Python, no framework, no build step. Ask before adding anything.
- **Assignments only.** Quizzes are out of scope; ignore them.
- British English.

## Context

- Runs on a university managed Windows desktop (MWS) with Chrome. Chrome extensions can't be loaded there, so the tool is a local Python program driving its own Chrome window (own profile in `data/profile/`) via Playwright with `channel="chrome"` (falls back to bundled Chromium).
- The user logs in to Canvas themselves in that window: Microsoft SSO with MFA. Whether SSO accepts the automated window is unverified.
- Teachers run it per course; it sweeps all of the teacher's courses whose SIS ID matches `BIOSX-20YZ` (X 101..399, Y start year, Z = Y + 1; read as `BIOS101-202627`, **format unconfirmed**).
- Targets: `https://canvas.uniwebdev.co.uk` (dev), then `https://canvas.liverpool.ac.uk`.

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

- `audit.py`: everything (settings, parsing, browser work, control page).
- `test_audit.py`: `python -m unittest`, no browser needed.
- `data/`: results and browser profile; git-ignored; delete `data/profile/` to log out.

## Status

- 2026-12-18: project created; phase 1 code and unit tests written on a Linux dev box, not yet run on Windows or against Canvas.
