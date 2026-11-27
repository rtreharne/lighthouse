# Lighthouse

An LTI 1.3 tool for Canvas. Teaching staff launch it from a course, an assignment or their account; it reads Canvas live (assignments, submissions, rubrics, comments, graders, groups) with each person's own OAuth2 token, and stores no course data. See `CLAUDE.md` for decisions and stages.

## Run locally

```bash
docker compose up --build
```

Open <http://localhost:8016>. Without Canvas, use the development launches (localhost only, never through a tunnel; off with `DEV_LOGIN=false`):

- <http://localhost:8016/dev/launch/course/>
- <http://localhost:8016/dev/launch/assignment/>
- <http://localhost:8016/dev/launch/account/>

Tests:

```bash
docker compose run --rm --no-deps -e DATABASE_URL=sqlite:////tmp/test.db web python manage.py test tool
```

Admin login: `docker compose exec web python manage.py createsuperuser`, then <http://localhost:8016/admin/>.

## Connecting Canvas

Lighthouse needs a public HTTPS address (development: `https://lighthouse.uniwebdev.co.uk`, a Cloudflare tunnel to port 8016). `.env` sets `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `COOKIES_SECURE=true` for it.

**1. LTI key (Dynamic Registration).** In Canvas: **Admin → Developer Keys → + Developer Key → + LTI Registration**, enter `https://<host>/lti/register/canvas`, then turn the new key **On**. Lighthouse asks for:

| | |
|---|---|
| Placements | Course navigation (staff only), assignment menu, account navigation |
| Privacy | `public` (names, so staff see who they are) |
| Custom fields | `$Canvas.user.id`, `$Canvas.course.id`, `$Canvas.assignment.id`, `$Canvas.account.id`, `$Canvas.api.domain` |
| LTI services | none |

**2. API key (OAuth2).** In Canvas: **Admin → Developer Keys → + Developer Key → + API Key**. Redirect URI `https://<host>/oauth/callback/`, **Enforce Scopes** on, and tick only the GET scopes in `SCOPES` in `tool/canvas.py`. Save, turn it **On**, then store its client ID (the number in the Details column) and secret:

```bash
docker compose exec web python manage.py set_api_key <platform_id> <client_id>   # prompts for the secret
```

(or in `/admin/` → Platforms; the secret is stored encrypted). Each staff member then clicks **Authorise** once, in a new tab.

Manual LTI setup, if needed: login `https://<host>/lti/login/`, launch `https://<host>/lti/launch/`, keyset `https://<host>/lti/jwks/`.

## Production image

```bash
docker build -t lighthouse .
docker run -p 8000:8000 -v lighthouse-data:/data \
  -e SECRET_KEY=... -e DATABASE_URL=postgres://... -e ALLOWED_HOSTS=... -e CSRF_TRUSTED_ORIGINS=https://... -e COOKIES_SECURE=true \
  lighthouse
```

Runs migrations, creates the LTI keys in `/data/lti_keys` if missing (keep `/data` on a volume), then gunicorn as a non-root user.

## Layout

| Where | What |
|---|---|
| `lighthouse/` | Django project: settings (all from the environment), URLs, WSGI |
| `tool/lti.py` | OIDC login, id_token validation, roles, tool keys (from Aletheia, slimmed) |
| `tool/registration.py` | LTI Dynamic Registration: placements, custom fields |
| `tool/views.py` | Landing page, LTI endpoints, staff-only pages, dev launch |
| `tool/models.py` | `Platform` (LTI key + API key), `CanvasToken` (encrypted per-user OAuth2 tokens) |
| `tool/crypto.py`, `tool/middleware.py` | Encryption at rest; partitioned cookies for the Canvas iframe |
