# Lighthouse

Lighthouse helps you work with your Canvas courses: find courses fast, list assignments with deadlines, read
submissions (grades, rubric marks, comments, markers), build a **moderation report** with a sample to check, and
find individual extensions. It is **read-only**: it never changes anything in Canvas.

It runs on your own computer, in a Chrome window of its own. You log in to Canvas yourself. Nothing is uploaded
anywhere; everything it learns stays in a `data` folder next to the program.

**Jump to:** [Windows](#install-on-windows-including-university-managed-computers) · [Linux](#install-on-linux) ·
[First run](#first-run) · [Problems](#if-something-goes-wrong) · [Updating and removing](#updating-removing-and-logging-out) ·
[What it does](#course-switcher) · [For the person who builds the download](#building-the-download-maintainers)

---

## Before you start

You need four things. Check them first and the install takes about two minutes.

| You need | How to check | If you don't have it |
|---|---|---|
| **Google Chrome** | Windows: press the Windows key, type `chrome`. Linux: type `google-chrome --version` in a terminal. | Install it from <https://www.google.com/chrome/>. On a university computer use Software Center / the app catalogue, or ask IT. |
| **The download** (a `.zip` for Windows, a `.tar.gz` for Linux) | See step 1 of your section below. | Ask the person who gave you this guide. |
| **Your Canvas address** | The web address you see in your browser when you are in Canvas, such as `https://canvas.liverpool.ac.uk` (use your own institution's). | Ask your Canvas administrator. The installer asks you to type it. |
| **Your Canvas login** | You can already sign in to Canvas in your normal browser. | You sign in yourself, in Lighthouse's own window, the first time. Lighthouse never sees your password. |

You do **not** need: admin rights, Python, an internet connection for the install itself (Windows), or any change to
your normal Chrome. Lighthouse does not install anything into your normal Chrome or its extensions.

---

## Install on Windows (including university managed computers)

### 1. Download the file

1. Open <https://github.com/rtreharne/lighthouse/releases/latest> in any browser.
2. Under **Assets**, click **`lighthouse-windows-x64.zip`**. It is about 56 MB.
3. When it has downloaded, find it in your **Downloads** folder.

### 2. Extract it (this step matters)

1. **Right-click** `lighthouse-windows-x64.zip` and choose **Extract All...**.
2. Click **Browse...** and choose a folder you own, such as **Documents**. Click **Select Folder**, then **Extract**.
3. A folder called `lighthouse` appears. Open it. You should see files called `INSTALL.bat`, `INSTALL.txt`,
   `audit.py` and folders called `python`, `wheels` and `assets`.

> Do **not** double-click things while still looking *inside* the zip: Windows lets you open a zip like a folder,
> but nothing will work from there. Always use **Extract All** first.
>
> Do **not** extract to `C:\Program Files` or a shared drive. Your own Documents folder is right.

### 3. Run the installer

1. In the `lighthouse` folder, **double-click `INSTALL.bat`**.
2. If Windows shows a blue **"Windows protected your PC"** box: click **More info**, then **Run anyway**. (It says
   this about any file from the internet. The program is not signed.)
3. A black window opens and prints lines such as *Installing Playwright from the wheels in this folder...*. Wait.
   It takes under a minute.
4. **It asks for your Canvas address.** Type it exactly as it appears in your browser when you are in Canvas, for
   example `https://canvas.liverpool.ac.uk`, and press **Enter**. (Anything after the `.uk` or `.com` is ignored,
   and the `https://` is added for you if you leave it out.) If you get it wrong it says so and asks again.
5. It is finished when you see:

   ```
   Playwright ok
   Playwright driver ok (Node v...)
   Found a browser: C:\Program Files\Google\Chrome\Application\chrome.exe
   Created ...\Desktop\Lighthouse.lnk
   Created ...\Start Menu\Programs\Lighthouse.lnk
   Done. Start Lighthouse from its shortcut (Desktop or Start menu)...
   ```

6. Press any key to close the window.

If the black window shows `No Chrome, Chromium or Edge found`, install Chrome (see *Before you start*). You do not
need to run the installer again.

If `INSTALL.bat` is blocked or does nothing: click the address bar of the `lighthouse` folder window, type `cmd`,
press **Enter**, and in the black window that opens type this and press **Enter**:

```
python\python.exe install.py
```

### 4. Start Lighthouse

Double-click **Lighthouse** on your Desktop, or press the Windows key, type `Lighthouse` and press **Enter**.
Now go to [First run](#first-run).

---

## Install on Linux

Tested on Ubuntu 24.04 (the install, the checks and the unit tests). A full desktop launch with Chrome has not been
tried on Linux yet, so tell the maintainer if a step here does not match what you see.

You need Python 3.9 or newer (Ubuntu and Fedora already have it) and a Chrome-family browser. In a terminal:

```
python3 --version
google-chrome --version
```

If `python3` is missing: `sudo apt install python3` (Debian/Ubuntu) or `sudo dnf install python3` (Fedora).
If there is no browser, install Google Chrome from <https://www.google.com/chrome/>. Chromium and Edge are also
picked up if Chrome is absent.

### 1. Download

Open <https://github.com/rtreharne/lighthouse/releases/latest> and download
**`lighthouse-linux-x64.tar.gz`** (about 59 MB), or, in a terminal:

```
cd ~
curl -L -O https://github.com/rtreharne/lighthouse/releases/latest/download/lighthouse-linux-x64.tar.gz
```

### 2. Extract and install

```
cd ~
tar xzf lighthouse-linux-x64.tar.gz
cd lighthouse
./install.sh
```

No `sudo` is needed. Partway through it **asks for your Canvas address**: type it as it appears in your browser
(for example `https://canvas.liverpool.ac.uk`) and press **Enter**. It finishes with `Done.` and writes a launcher
into your application menu. If it says
`Playwright's driver will not start ... libatomic`, run `sudo apt install libatomic1` (Debian/Ubuntu) and then
`./install.sh` again.

### 3. Start Lighthouse

Open your application menu and search for **Lighthouse**, or run `~/lighthouse/start-lighthouse.sh`.
Now go to [First run](#first-run).

---

## First run

1. **A Chrome window opens** and takes you to Canvas. This is Lighthouse's own window; your normal Chrome is not
   touched. It looks like ordinary Chrome.
2. **Sign in to Canvas** in that window, the way you normally do (your institution's single sign-in, and any
   multi-factor prompt). You only do this once: the window remembers you.
3. A slim **Lighthouse panel** appears down the right-hand side of every Canvas page, with a lighthouse picture.
   Click **Begin**.
4. Click **Limit** (next to **Refresh**) and narrow things to what you teach, so you do not wade through
   thousands of courses. For example **Code** `BIOS, LIFE` and **Term** `202627`, then **Apply**. Commas mean "or".
5. Use the tabs: **Courses** (search as you type, **Enter** to go there), **Students**, **Assignments**, **Admin**
   (only if you administer accounts) and **Sync**. In **Sync**, tick what you want to read (assignments,
   submissions, students) and press **Sync now**. It shows a log and a progress bar with an estimate of the time
   left, and can be stopped at any time.
6. Open an assignment on the **Assignments** tab, press **Read submissions**, then **Moderation report**.
7. The small diagonal-arrows button (⤢) at the top of the panel makes Lighthouse fill the whole window; press **Esc** to go back.

**To quit:** close the Lighthouse Chrome window. Only one Lighthouse window can run at a time.

**Your data** is in the `data` folder inside the `lighthouse` folder: courses, students, grades and your moderation
notes. It is confidential student data. Do not email it, upload it or put it in a shared folder.

---

## If something goes wrong

| What you see | What to do |
|---|---|
| `INSTALL.bat` says **`python\python.exe is missing`** | You ran it from inside the zip. Close it, **Extract All** first (step 2), then run it again. |
| The black window flashes and disappears | Open the `lighthouse` folder, click its address bar, type `cmd`, press Enter, then type `python\python.exe install.py` and press Enter. You can now read the message. |
| **"Windows protected your PC"** | Click **More info** then **Run anyway**. |
| The antivirus or IT policy blocks `python.exe` | Stop. Do not try to get round it. Ask IT whether the program may run, and show them this guide. |
| **`No Chrome, Chromium or Edge found`** | Install Google Chrome, then start Lighthouse (no need to re-run the install). |
| **`Playwright's driver will not start`** (Linux) | `sudo apt install libatomic1`, then `./install.sh` again. |
| You double-click the shortcut and nothing happens | Open `data\lighthouse.log` in the `lighthouse` folder (Notepad is fine). It says why. Also check no other Lighthouse window is already open, even a hidden one: close it and try again. |
| Chrome opens but there is **no panel** | The panel only appears on Canvas pages, after you have signed in. Sign in, or click the Canvas address. |
| Canvas asks you to sign in every time | Do not delete the `data\profile` folder; that is where the login is kept. |
| The panel says something is "busy" | A read is running. Wait, or press **Stop** on the **Sync** tab. |
| Courses are missing | Press **Refresh** on the **Courses** tab, and check your **Limit** (press **Show all** to remove it). |

If it is still stuck, send the maintainer the last lines of `data\lighthouse.log`. They contain counts and course
codes, never student names.

---

## Updating, removing and logging out

- **Update:** download the new zip or tarball, extract it to a **new** folder, install it, then copy your old
  `data` folder into the new `lighthouse` folder if you want to keep your courses and notes. Then delete the old folder.
- **Remove the shortcuts:** Windows: `python\python.exe install.py --remove` in the folder. Linux: `python3 install.py --remove`.
- **Remove Lighthouse completely:** do the step above, then delete the `lighthouse` folder. This also deletes
  your `data` folder, so copy anything you want to keep first.
- **Log Lighthouse out of Canvas:** close its window and delete the `data/profile` folder.
- **Change the Canvas site:** click the gear (⚙) at the top of the panel, type the new address under **Canvas site** and press **Switch site**.
  Lighthouse restarts on that site. Each site's data is kept separately, so nothing is mixed up. The address shown under
  LIGHTHOUSE in the panel is always the site in use. (You can also run the installer again with `--url`.)
- **Forget everything:** the same Settings page has a **Forget everything** button. It asks you to type `forget` before it will work. It deletes all the courses, students, grades and
  notes Lighthouse has stored, for every site, and keeps your Canvas address and login.

---

## Building the download (maintainers)

The files users download are made from this repository and are **not** stored in it. To make them (needs internet,
Python 3.9+ and `pip install playwright`; users never do this):

```
git clone https://github.com/rtreharne/lighthouse.git
cd lighthouse
python tools/build_bundle.py            # both; or add "windows" or "linux"
```

This writes `dist/lighthouse-windows-x64.zip` (the official embeddable Python 3.12 from python.org, checked against a
pinned SHA-256, plus the Playwright wheels, the app and `install.py`) and `dist/lighthouse-linux-x64.tar.gz` (the
Playwright wheels for Python 3.10 to 3.13 and the app; any other Python falls back to PyPI). Publish both as assets of a
GitHub release so the links above work. `INSTALL.bat`, `install.sh`, `INSTALL.txt` and `install.py` live in `tools/`.
Nothing from `data/` is ever bundled. The installer asks for the Canvas address (any Canvas site works; there is no default). Options: `--url`, `--no-shortcuts`, `--remove`.

**Running from source instead** (developers; needs Python 3.9+):

```
py -m venv .venv
.venv\Scripts\pip install playwright
.venv\Scripts\python audit.py https://canvas.liverpool.ac.uk
```

(Linux: `python3 -m venv .venv && .venv/bin/pip install playwright && .venv/bin/python audit.py https://canvas.liverpool.ac.uk`.)
`install-shortcuts.ps1` makes the Windows shortcuts for a source checkout. See *Development* below for `--dev`.

---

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

## Start from an icon

The installer makes a **Lighthouse** shortcut on the Desktop and in the Start menu (Windows search finds it), or an
application-menu entry on Linux. It starts the normal program, not `--dev`, with no console window; what it would have
printed goes to `data/lighthouse.log` (replaced each run). Close the Lighthouse Chrome window to quit. Only one
Lighthouse window can use the profile at a time, so close a `--dev` window before using the icon. From a source
checkout, `install-shortcuts.ps1` does the same job (`-Remove`, `-Url`). The icon is `assets/lighthouse.ico`, drawn
by `make_icon.py`. To pin it to the taskbar, right-click the shortcut or the running window and choose Pin.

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


## Submissions

Open an assignment on the Assignments tab and press **Read submissions**: grade, marker, rubric marks and comments for every student, searchable, with two CSV downloads (summary, and one row per rubric criterion). The **Submissions** tick box on the Sync tab does the same for every assignment with a deadline in your limit (anonymously marked ones are skipped). This uses Canvas's own read-only GraphQL queries from the signed-in page; nothing is written to Canvas. Results are plain JSON files in `data/submissions/`, which stay on this machine.

On an assignment's page, **Moderation report** shows mean, median and spread, fails against the undergraduate (40) or postgraduate (50) pass mark, submissions still unmarked, incomplete rubrics, and each marker's marks side by side on horizontal boxplots (hover or tab to a row for its figures).

The report also draws a **moderation sample**: every fail plus 10% of each mark band (UG: 40-50, 50-60, 60-70, 70+; PG: 50-60, 60-70, 70+; rounded up, at least one per band). It is a full-width table with the student (a link straight to SpeedGrader), number, mark, band, marker, a **Rubric** link, a **Checked?** tick box and a **Notes** box. The draw is kept so it does not change when you reopen the report (**Draw a new sample** redraws it), and ticks and notes are saved locally in `data/moderation/`; nothing is written to Canvas. Hovering a Rubric link (or a name under Outstanding marking or Rubric problems) shows a slim preview of the marks and first comment; clicking opens the student's page, which lists every rubric criterion, highlights any with no mark, links to SpeedGrader, and has **Back to report** returning to where you were.
