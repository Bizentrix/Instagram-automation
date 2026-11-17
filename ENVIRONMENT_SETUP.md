# SocialSync — Environment & Integrations

All settings live in **`backend/.env`** (copy `.env.example` from the project root). The backend reads only this file.

---

## 1. Settings reference

### Core

| Variable | Meaning |
|---|---|
| `SECRET_KEY` | Long random string. Required when `DEBUG=False`. `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `DEBUG` | `True` for local development, `False` for production |
| `ALLOWED_HOSTS` | Domains people open the app on, comma separated |
| `FRONTEND_URL` | Address of the web app (used in password-reset emails) |
| `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | Only when app and API are on different domains |
| `FERNET_KEY` | Encrypts saved Instagram/Facebook tokens. `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `ALLOW_PUBLIC_SIGNUP` | `False` (default): only admins create users. `True` re-enables the public sign-up API |
| `JWT_ACCESS_HOURS` | Login session length in hours (default 12; refresh token 30 days) |

### Database and background jobs

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | `postgresql://user:password@localhost:5432/socialsync_db` |
| `USE_SQLITE` | `True` for a quick try-out without PostgreSQL |
| `CELERY_ALWAYS_EAGER` | `True` (default): the built-in scheduler runs jobs inside the server. `False`: use Redis + Celery worker + Beat |
| `REDIS_URL` | Only with `CELERY_ALWAYS_EAGER=False` |
| `LOCAL_SCHEDULER` | `auto` / `True` / `False` — the built-in scheduler |
| `AUTO_TUNNEL` | `True` (default): start a free Cloudflare tunnel on a PC so Meta can reach it. `False` to turn off |

### AI

| Variable | Meaning |
|---|---|
| `GEMINI_API_KEY` | Free key from [Google AI Studio](https://aistudio.google.com/apikey). Without it a built-in fallback writes captions from your description |

### Meta (Instagram + Facebook)

| Variable | Meaning |
|---|---|
| `META_APP_ID`, `META_APP_SECRET` | From your Meta app → Settings → Basic. Empty = **Demo Mode** |
| `META_REDIRECT_URI` | `https://localhost:5173/social-accounts` (add the same URL in the Meta app) |
| `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET` | Optional Instagram Login (no Facebook Page needed) |
| `META_PUBLIC_MEDIA_BASE_URL` | Public https address Meta downloads media from. Leave empty on a PC — the auto tunnel fills it |
| `META_ENABLE_POST_DELETE` | `True` adds `instagram_manage_contents` (delete Instagram posts from SocialSync) |
| `META_ENABLE_MESSAGING` | `True` adds `instagram_manage_messages` + `pages_messaging` (Auto DM) |
| `PUBLIC_BASE_URL` | Public address of the backend for webhooks and link tracking (auto tunnel fills it) |
| `META_WEBHOOK_VERIFY_TOKEN` | Any secret word; the same word goes in Meta app → Webhooks |
| `AUTOMATION_ACCOUNT_MAX_ACTIONS_PER_HOUR` | Anti-spam ceiling per account (default 50) |

### Email and storage

| Variable | Meaning |
|---|---|
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | Password-reset emails. Empty `EMAIL_HOST` prints emails in the backend window |
| `MEDIA_STORAGE_BACKEND` | `local` (default), `s3` or `cloudinary` |
| `AWS_*`, `CLOUDINARY_URL` | Credentials for S3 / Cloudinary |

---

## 2. Meta app setup

1. Create a **Business** app at [developers.facebook.com](https://developers.facebook.com/).
2. Add **Instagram** and **Facebook Login for Business**. Put the App ID and secret in `backend/.env`.
3. Add the redirect URL `https://localhost:5173/social-accounts` (and your production address).
4. Permissions SocialSync asks for:

| Feature | Permissions |
|---|---|
| Connect, publish, insights, comments | `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`, `instagram_manage_insights`, `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `pages_manage_engagement`, `business_management` |
| Delete Instagram posts | `instagram_manage_contents` (`META_ENABLE_POST_DELETE=True`) |
| Auto DM | `instagram_manage_messages`, `pages_messaging` (`META_ENABLE_MESSAGING=True`) |
| Real Instagram location tags | *Page Public Metadata Access* (App Review) |

5. After adding permissions, connect the account again with **Manage All Accounts → Connect channel** (Reconnect only refreshes the old permissions).
6. Until App Review is approved (app in Development mode), only people with a role on the Meta app can connect, and Auto DM can only message app roles / Instagram Testers.

### Auto DM notes

- Meta sends instant comment webhooks only to apps that are **Live** with **Advanced Access**. SocialSync therefore also reads the comments of every flow's posts **every 30 seconds** (`apps/automation/poller.py`) — flows work either way.
- Test from a **different** Instagram account; an account can never DM itself. The account must be public.

---

## 3. Public https address (auto tunnel)

Instagram downloads photos/videos from a public https URL and webhooks need one too. On a PC the backend starts a free Cloudflare "quick tunnel" by itself (downloading `cloudflared` into `backend/bin/` once) and writes the address to `backend/tunnel_url.txt`. Webhook registration status is written to `backend/webhook_status.txt`.
Manual alternative: `cloudflared tunnel --url http://localhost:8000` and put the address in `META_PUBLIC_MEDIA_BASE_URL` / `PUBLIC_BASE_URL`.

---

## 4. Background jobs

| Job | Every | Built-in scheduler | Celery Beat |
|---|---|---|---|
| Publish due scheduled posts | 60 s | ✓ | `process-due-scheduled-jobs` |
| Read comments on Auto DM flow posts | 30 s | ✓ | `dm-flow-comments` |
| Sync comments (+ auto replies) | 5 min | ✓ | `sync-social-comments` |
| Sync insights | 60 min | ✓ | `sync-social-insights` |
| Refresh tokens | 6 h | ✓ | `token-refresh-check` |
| Sync audience activity (best time) | 6 h | — (use *Sync Audience Data*) | `sync-audience-activity` |

With `CELERY_ALWAYS_EAGER=False` run Redis plus:

```powershell
celery -A config worker --loglevel=info -P solo
celery -A config beat --loglevel=info
```
