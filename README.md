# Extension audit

Read-only. Lists individual-student assignment overrides (extensions) across your
Canvas courses whose SIS ID matches `BIOSX-20YZ` (X 101-399, Z = Y + 1).

- Opens its own Chrome window (separate profile in `data/profile/`); you log in
  to Canvas yourself (SSO + MFA). Nothing is installed in your normal Chrome.
- Reads ordinary Canvas pages through that window. No `/api/` requests from this
  program, no writes to Canvas.
- No server beyond a control page on `127.0.0.1`. Results stay in `data/`.

## Windows (MWS)

```
py -m venv .venv
.venv\Scripts\pip install playwright
.venv\Scripts\python audit.py https://canvas.liverpool.ac.uk
```

It drives your installed Chrome, so no browser download. If Chrome can't be
started it falls back to Playwright's Chromium (`.venv\Scripts\playwright install chromium`).

Open http://127.0.0.1:8765/, log in to Canvas in the browser window, then:
**Probe current tab** (shows what a page exposes: keys only, no student data),
**Run sweep**, **Download CSV**, **Clear results**.

To log out completely, close the program and delete `data/profile/`.

Settings (year, pause, paths, selectors) are at the top of `audit.py`.
Tests: `python -m unittest` (needs no browser or Playwright).
