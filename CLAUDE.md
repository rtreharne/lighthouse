# Lighthouse: working notes for Claude

Lighthouse is an LTI 1.3 tool for Canvas. Staff launch it; it reads Canvas live through the staff member's own OAuth2 token (an API Developer Key with enforced scopes) and shows it in plain, monochrome pages. It stores no course data. This file records what the owner has asked for and decided, so new work can be checked against it.

## Ground rules

- **Super slim.** Few dependencies, small image, minimal code. Ask before adding anything outside the scope below.
- Monochrome, lots of whitespace. Font: Cormorant Garamond (self-hosted, `tool/static/tool/fonts/`). Landing page: the lighthouse image, the wordmark, a rule, a one-line footer. No taglines for now.
- British English everywhere.
- Stack: Django + Postgres, gunicorn + WhiteNoise, `python:3.12-alpine`. Local run: `docker compose up --build` on port 8016.
- LTI core is copied from Aletheia (github.com/rtreharne/aletheia) and slimmed: no AGS, NRPS or deep linking.

## Decisions (v1)

| | |
|---|---|
| Users | Staff only: teacher, TA, designer (course roles). Students and observers refused. Account navigation: account admins only. |
| Placements | Course navigation, assignment menu, account navigation |
| Canvas API | OAuth2 per user via a Canvas API Developer Key with enforced scopes. GET only. |
| Storage | Platforms, deployments, encrypted per-user refresh tokens. **No course data stored**; everything is fetched live. |
| v1 product | Plain viewer |
| Registration | LTI Dynamic Registration at `/lti/register/canvas`. The API Developer Key is created by hand and its client id/secret entered in Django admin on the Platform. |
| Anonymity | Show exactly what Canvas returns to the user's token. Hidden names show as "Anonymous"; never unmask through other endpoints. |
| Dev | `https://lighthouse.uniwebdev.co.uk` (tunnel → localhost:8016) against `https://canvas.uniwebdev.co.uk` (owner is admin). Later: `https://canvas.liverpool.ac.uk` (their Canvas team must approve the keys). |

## Flow

1. Launch (any placement) → validate id_token → staff check → session records platform, Canvas user, course/assignment/account ids.
2. No token for (platform, Canvas user) → "Authorise" opens a new tab (signed 15-minute handoff; not single-use, because the identity check below makes replay harmless) → Canvas OAuth2 (`scope` = every scope below) → callback → the `user.id` Canvas returns with the token must match the launching Canvas user, else revoke and reject → store encrypted refresh + access tokens. The frame polls `/p/<id>/connection/` and reloads once connected.
3. Later launches use the token; refresh on expiry; revoked → re-authorise.
4. One Canvas client: allow-listed paths only (the scope list below), Link-header paging, rate-limit back-off (`X-Rate-Limit-Remaining`), 401 → re-authorise, 403 → plain "Canvas doesn't let your account see this".

## Enforced scopes (also the list for Liverpool's Canvas team)

| Data | GET endpoint |
|---|---|
| Course | `/api/v1/courses/:id` |
| Assignments | `/api/v1/courses/:course_id/assignments`, `/api/v1/courses/:course_id/assignments/:id` |
| Submissions, comments, rubric assessments | `/api/v1/courses/:course_id/assignments/:assignment_id/submissions`, `/api/v1/courses/:course_id/assignments/:assignment_id/submissions/:user_id` (`include[]=submission_comments,rubric_assessment,user`) |
| Rubrics + rubric associations | `/api/v1/courses/:course_id/rubrics`, `/api/v1/courses/:course_id/rubrics/:id` (`include[]=associations`) |
| Grader names | `/api/v1/courses/:course_id/users` (teachers/TAs); comment authors come with comments |
| Group sets, groups, members | `/api/v1/courses/:course_id/group_categories`, `/api/v1/group_categories/:group_category_id/groups`, `/api/v1/groups/:group_id/users` |
| Account navigation | `/api/v1/accounts/:account_id/courses` |

The exact strings live in `tool/canvas.py` (`SCOPES`); the client refuses any path not matching them. No identity scope is needed: the token response names the user.

LTI custom fields requested: `canvas_course_id=$Canvas.course.id`, `canvas_assignment_id=$Canvas.assignment.id`, `canvas_account_id=$Canvas.account.id`, `canvas_user_id=$Canvas.user.id`, `canvas_api_domain=$Canvas.api.domain`.

## Pages

- **Course:** assignments (due, points, rubric yes/no, submission counts); tab for group sets.
- **Assignment** (assignment-menu launch lands here): per submission: student, state, score, grader, comment count; expand → rubric assessment against criteria + comment thread.
- **Group set:** groups → members.
- **Account:** searchable course list → course view.

## Assumptions (confirm with owner)

- "rubric_assignments" = rubric associations (which rubric on which assignment) plus rubric assessments.
- "grader_names": resolve `grader_id` from the course's staff list. Not enrolled (e.g. admins) → "Grader #id"; negative ids (auto-grading) → "Auto-graded".
- Account-level: if an admin's token can't reach a course, show Canvas's permission message.

## Stages

1. **Foundation:** Postgres, models (`Platform`, `Deployment`, `CanvasToken`), LTI core port, Dynamic Registration with three placements, staff-only role check, `/dev/launch/` (localhost only).
2. **OAuth2:** new-tab handoff, authorise, identity check, refresh, disconnect (revoke).
3. **Canvas client:** allow-list, paging, rate limits, error mapping; tests with recorded responses.
4. **Viewer pages:** course, assignment, group set.
5. **Account navigation.**
6. **Rollout:** uniwebdev setup, then a Liverpool handover note (scopes, why each, no data stored).

## Status

- Landing page done (2026-11-27).
- Stage 1 built (2026-11-27): Postgres in compose; models `Platform` (LTI key fields + `canvas_url`, `api_client_id`, encrypted `api_client_secret`) and `CanvasToken` (no separate `Deployment` model: `Platform.deployment_ids` text, as in Aletheia); LTI core in `tool/lti.py` (PyJWT only, no jwcrypto); Dynamic Registration with the three placements, `custom_parameters` incl. `placement`, course navigation `visibility: admins`, no LTI service scopes; staff-only launch (account navigation: admins only); session `staff[platform_id]` = user, name, courses, accounts; `staff_only` decorator (course in launched courses, or any account launch); placeholder pages; `/dev/launch/{course,assignment,account}/`; Django admin with write-only API secret; 17 tests.
- `canvas_url` is filled from `$Canvas.api.domain` on first launch (issuer is not the Canvas address on hosted Canvas).
- Tunnel: `lighthouse.uniwebdev.co.uk` → `http://127.0.0.1:8016` via a Cloudflare tunnel (`~/.cloudflared/lighthouse.yml`), same pattern as Aletheia's `aletheia-local-8014`. Owner creates it (needs their Cloudflare login).
- Course and assignment pages show the course name from the launch (`context.title`, kept in the session only) until the API takes over.
- Stage 2 built (2026-11-27): `tool/canvas.py` (SCOPES + allow-list, authorise URL, code exchange with identity check, refresh under `select_for_update`, revoke on disconnect, single-page GET with error mapping: 401 → re-authorise, 401 "insufficient scopes" → admin message, 403/404 → "Canvas doesn't let your account see this"); views `oauth_start`, `oauth_callback`, `connection_status`, `disconnect`; pages gate on `api_ready` (else "Not connected to Canvas yet") and on a token (else the Authorise page); course/assignment pages read their name from the API as proof. `manage.py set_api_key <platform_id> <client_id>` (secret on stdin). 29 tests.
- In-app settings (2026-11-27, owner's request): Canvas administrators (launch roles `institution/person#Administrator` or system admin; session `staff[...].admin`) set the API key's client ID + secret at `/p/<id>/settings/`, and see the same form on the "Not connected to Canvas yet" page, with the redirect URI and scope list. Teachers can't. A new client ID requires a secret and deletes existing tokens. The secret is write-only. "Settings" link in the top bar for admins. 34 tests.
- Open question: sub-account admins also arrive as Administrator, and the key is platform-wide. Restrict to root-account admins if that matters (e.g. Liverpool).
- uniwebdev connected (2026-11-27): API key client ID 10000000000020 on platform 2 (the key has every GET scope ticked; Lighthouse requests only its 12, and Canvas accepted them as written). Owner authorised; the course page reads the course from the API. Stages 1–2 verified end to end.
- Automatic key creation is possible (`POST /api/v1/accounts/:id/developer_keys` returns `api_key` to admins, plus a binding call to switch it On) with a temporary admin token. The owner chose manual setup for now.
- Next: stage 3 (paging, rate limits, recorded-response tests), then stage 4 pages.

## IT / security review: to do (raised 2026-11-27, owner deferred to the next session)

How university IT (e.g. Liverpool) would see it. Strengths: LTI 1.3 + Dynamic Registration, enforced read-only scopes plus the app's own allow-list, per-user tokens (Canvas permissions apply; switching the key off revokes everyone), no course data stored, staff only, small codebase.

Quick fixes, before or alongside stage 3:
- [ ] Keep OAuth `code`/`state` out of access logs (the callback URL is currently logged in full).
- [ ] Separate `ENCRYPTION_KEY` in production; delete tokens unused for 90 days; consider the key's "auto-expire tokens" option.
- [ ] Settings page for root-account admins only (sub-account admins currently pass); lock down or remove `/admin/` publicly.
- [ ] HSTS and a Content Security Policy (allow framing by the Canvas origin via `frame-ancestors`); basic rate limiting.
- [ ] `DEBUG=false` and gunicorn anywhere real (dev currently runs `runserver` with DEBUG through the tunnel).

Conversations, not code:
- [ ] Production hosting (UK/EU, patching, backups, monitoring, owner). Currently the owner's machine via a Cloudflare tunnel; Cloudflare (US) terminates TLS.
- [ ] Data protection impact assessment and privacy notice: student names, grades, comments and rubric marks pass through even though none is stored.
- [ ] Vendor security questionnaire (e.g. HECVAT), pen test, WCAG 2.2 AA accessibility statement.
- [ ] Governance: service owner, support cover, code ownership and location, the institution's LTI approval process.
- [ ] One-page summary for IT: what it reads, what it stores, where it runs, how to switch it off, who supports it.
