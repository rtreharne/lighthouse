# Lighthouse

Read-only. Lists individual-student assignment overrides (extensions) across the courses
inside your saved limit (see Limit below), including admin courses you are not enrolled on.

- Opens its own Chrome window (separate profile in `data/profile/`); you log in
  to Canvas yourself (SSO + MFA). Nothing is installed in your normal Chrome.
- Reads ordinary Canvas pages through that window. No `/api/` requests from this
  program, no writes to Canvas.
- No server at all. The controls are a small panel drawn on Canvas pages in that
  window (bottom right; click its bar to fold it). Results stay in `data/`.

## Windows (MWS)

```
py -m venv .venv
.venv\Scripts\pip install playwright
.venv\Scripts\python audit.py https://canvas.liverpool.ac.uk
```

It drives your installed Chrome, so no browser download. If Chrome can't be
started it falls back to Playwright's Chromium (`.venv\Scripts\playwright install chromium`).

Log in to Canvas in the browser window; the panel appears on Canvas pages. Then:
**Probe this page** (shows what a page exposes: keys only, no student data),
**Run sweep** (needs a limit first), **Stop**, **Download CSV**, **Clear results**. Stay on the tab while
a sweep runs. It opens only assignments Canvas marks "Multiple Dates" (those with overrides),
three pages at a time: about 5 seconds a course. Closing the window ends the program.

The panel opens on a landing page; **Begin** shows the controls. Click its title bar
to fold it sideways. The typeface is Cormorant Garamond (SIL Open Font License,
`assets/OFL.txt`).

## Course switcher

The **Courses** tab searches every course on your `/courses` page (about 1,150 for one
teacher: current and past) as you type: every word must match, word starts rank first,
then the newest academic year. **↑/↓** move, **Enter** goes there (**Ctrl/Shift+Enter**
opens a new tab), **Esc** clears. **Alt+K** opens the sidebar at the search from any
Canvas page. A bare number (3+ digits) offers "Go to course N", which also works for
courses that are in nobody's list.

Admin courses aren't on your `/courses` page. The tool finds the accounts you administer
(it lets Canvas draw `/accounts` in a spare tab for a few seconds and reads the links). If
there are any, an **Admin** tab appears; if there are none, the tab is not shown at all.
It lists your accounts: type your words and choose one, and Canvas's own admin search opens
with them filled in (`/accounts/ID?search_term=...`); Canvas does the searching.

## Full page

The expand button (arrows, top right of the sidebar) makes Lighthouse fill the whole window, hiding the
Canvas page behind it; press it again, or Esc outside a text box, to go back to the sidebar. In full page
mode the Students tab shows the results on the left and the chosen student's page on the right.

## Log and progress

Every task (sweep, read students, read assignments, find admin courses) writes a timestamped log in the Sync tab:
what it is about to do, what each course gave (counts only, never student names) and how long it took. While
one runs, a progress bar under the tabs, on every tab, shows the share done, the rate (courses a minute) and an
estimate of the time left, worked out from the rate so far. Courses skipped because they were read in the last
day are not counted in the total, so the estimate stays honest.

## Assignments

The **Assignments** tab lists every assignment with a deadline in the courses inside your limit, quizzes left
out. Press **Read assignments** (it needs a limit first): each course's ordinary Assignments page is rendered in
a spare tab and its due dates are read. Then type part of a title or course to narrow the list; coming deadlines
come first (soonest first), then past ones, then assignments that only have several dates ("multiple dates").
Enter or a click opens the assignment in a new tab. A sweep (Sync tab) refreshes the same list as it goes. The
list is `data/assignments.json` (no student data, but still git-ignored). Courses read in the last day are skipped.

## Students

The **Students** tab finds a student across every course inside your limit. Press **Read students**
(it needs a limit first): for each course it renders the People page in a spare tab, scrolls to the
end and keeps each student's name, Canvas ID and 9-digit number (the digits inside their SIS ID).
Courses read in the last day are skipped, so Stop and carry on later without losing anything.
It is slow: about 40 seconds for a course of 500 students. Then type a name or a student number
(any part of it) to get matches; choose one for their courses and every extension that names them
in the last sweep (cohort-wide ones are marked "with N students"). Each extension's assignment title is a link to that
assignment in Canvas (ctrl-click opens it in a new tab). Support-plan matching comes next.
The index is `data/students.json`; it holds student names and numbers, so it stays on this machine
(git-ignored) and is never uploaded.

**Limit** (next to Refresh) narrows everything to the courses you care about, with two
separate filters. **Code** (`BIOS, LIFE`) matches the course code only, i.e. what follows the
year up to the title, so `BIOS101` counts but "Biosciences for life" in a title does not.
**Term** (`202627`, or `2026-27`) matches the year in the name or the term column. Commas
mean "or"; a course must pass both filters (either may be empty). It is saved in
`data/scope.json`, applies to the switcher and to **Run sweep** (which then only visits those
courses), and **Show all** removes it. Admin-account search is unaffected.

**Find admin courses** (in the Admin tab; it needs a limit set in Courses first) adds the courses of your
admin accounts that match the limit, including ones you are not enrolled on, to the
switcher (marked "Admin"). For each account it opens Canvas's own admin course search in a
spare tab, searching for the term (or the code words if there is no term), reads every page
of results and applies the limit. About 1.5 minutes for one academic year across six
accounts; the courses are kept in `data/courses.json`. Search again after changing the limit
or when new courses appear. Courses you are enrolled on are not duplicated.

The course list is read once, kept in `data/courses.json` (git-ignored) and refreshed
daily, or when you press **Refresh** (which also looks up your admin accounts again).

## Development (`--dev`)

```
.venv\Scripts\python audit.py https://canvas.liverpool.ac.uk --dev
```

Chrome runs as its own program with the audit profile, so the window and its Canvas
login survive restarts of this program. Save `panel.js` (or anything in `assets/`)
and the sidebar is swapped into your open tab, no reload. Save `audit.py` and the
program restarts itself, re-attaching to the same window. Close the Chrome window to
end it. If a window from a run *without* `--dev` is still open, close it first.

Trade-off: in this mode Chrome listens on `127.0.0.1:9222` for a debugger. Any program
on this computer could use that port to drive the browser, including your Canvas
session. It is off unless you pass `--dev`; don't leave a dev window open on a shared
machine.

To log out completely, close the program and delete `data/profile/`.

Settings (year, pause, paths, selectors) are at the top of `audit.py`.
Tests: `python -m unittest` (needs no browser or Playwright).
