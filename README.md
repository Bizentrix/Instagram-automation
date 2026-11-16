# SocialSync

A Buffer-style web app for **Instagram and Facebook**: connect several accounts, upload posts and Reels with AI captions, schedule at your audience's peak time, track analytics, get AI suggestions, download reports, and auto-reply / auto-DM people who comment.

**Stack:** Django 5 + DRF (API) · React 19 + Vite + Tailwind (web app) · PostgreSQL · Google Gemini (AI) · Meta Graph API v25

---

## What it does — the 7 workflows

| # | Workflow | Where in the app |
|---|----------|------------------|
| 1 | Connect many Instagram accounts and Facebook Pages — click **Instagram** or **Facebook**, log in, pick accounts | Manage All Accounts → *Connect channel* · each account has its own page under **Channels** in the sidebar |
| 2 | Drag & drop a photo or video (feed post or Reel); AI writes 3 captions **about that picture/video**, plus your most-used hashtags, emoji and location | **Create Post** |
| 3 | Schedule: *Post now*, *Best time*, *Add to queue* or *Pick a time*. You get a confirmation that says when your audience peaks and whether your time hits it | Create Post step 4 · **Publish** (calendar, delete) |
| 4 | Post analytics: reach, likes, comments, saves, top posts, format comparison | **Insights** → Summary / Post Analytics |
| 5 | AI analysis & suggestions: what works, what to fix, what to post next, best time heat-map | **Insights** → AI Insights / Best Time to Post |
| 6 | Reports: PDF and Excel, per account or all accounts | **Insights** → Reports |
| 7 | Auto comment: an optional **first comment** posted automatically after publishing, keyword auto-replies, AI replies, spam hiding — and **Auto DM** flows (comment "LINK" → public reply → DM with a button → link) | **Create Post** (First comment) · **Community** → Automation · **Auto DM** |

Without Meta keys the app runs in **Demo Mode** with sample accounts, so every workflow can be tried right away.

---

## Run it on your computer (Windows)

**Needs:** Python 3.12+, Node.js 20+, PostgreSQL 16+.

### 1. Database
Create an empty PostgreSQL database called `socialsync_db` (pgAdmin or `createdb socialsync_db`).
If PostgreSQL is stopped, start it: `Start-Service postgresql-x64-18` (PowerShell as admin).

### 2. Backend (API on port 8000)
```powershell
cd backend
python -m venv ..\backend_venv
..\backend_venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example .env        # then edit .env (database password, keys)
python manage.py migrate
python seed_data.py              # demo workspace + login (first time only)
python manage.py runserver 8000
```
Open the app and click **Create account** (or log in with the demo user from `seed_data.py`: **sarah.jenkins@lumina-studio.io** / **SocialSync@2026**).
Forgot your password? Use **Forgot password?** on the login page — without an email server the reset link is printed in the backend window.

Scheduled posts publish automatically every minute while the backend is running — no Redis or Celery needed (`CELERY_ALWAYS_EAGER=True`).

### 3. Web app (port 5173)
```powershell
cd frontend
npm install
npm run dev:https      # https://localhost:5173  (needed for Meta login)
```

---

## Run in production (one server for app + API)

1. In `backend/.env` set `DEBUG=False`, a long random `SECRET_KEY`, `ALLOWED_HOSTS=your-domain,localhost`, `FRONTEND_URL=https://your-domain`, the PostgreSQL `DATABASE_URL`, and `EMAIL_*` so password-reset / invite emails are delivered.
2. Double-click **`start_production.bat`** (Windows). It installs dependencies, builds the web app, migrates the database and starts the **Waitress** server on port 8000. Linux: `pip install -r backend/requirements.txt && (cd frontend && npm ci && npm run build) && cd backend && python manage.py migrate && python manage.py collectstatic --noinput && waitress-serve --port=8000 config.wsgi:application`.
3. Put HTTPS in front (Cloudflare Tunnel, IIS/Nginx reverse proxy or a cloud load balancer) and point Meta's redirect URL / webhooks at that https address.
4. Keep the server running: scheduled posts publish every minute while it runs. For heavy use, set `CELERY_ALWAYS_EAGER=False` and run a Redis-backed Celery worker + beat instead.

---

## Turn on the real integrations

| Feature | What to put in `backend/.env` | Notes |
|---------|-------------------------------|-------|
| AI captions from the photo | `GEMINI_API_KEY` | Free key at aistudio.google.com/apikey |
| Real Instagram / Facebook | `META_APP_ID`, `META_APP_SECRET`, `META_REDIRECT_URI=https://localhost:5173/social-accounts` | Add the same redirect URL in Meta app → Facebook Login for Business → Settings. Only people with a role on the Meta app can connect until Meta App Review is approved. |
| Publishing images/videos to Meta | `META_PUBLIC_MEDIA_BASE_URL` | Meta must download your media from a public https URL (a tunnel or your server). |
| Auto DM | `META_ENABLE_MESSAGING=True`, `PUBLIC_BASE_URL`, `META_WEBHOOK_VERIFY_TOKEN` | The Auto DM page shows a 3-step go-live checklist. Reconnect accounts once after enabling messaging. |

A public https address for your PC: `cloudflared tunnel --url http://localhost:8000`.

---

## Tests
```powershell
cd backend
python manage.py test apps       # 102 automated tests
cd ..\frontend
npm run build                    # production build check
```

## Project layout
```
backend/
  config/            settings, urls, celery
  apps/
    accounts/        users, organization, brand voice
    social_accounts/ Meta login, connected accounts, publishing, demo mode
    content/         posts, media library
    scheduling/      queue, scheduled jobs, built-in scheduler (local_scheduler.py)
    analytics/       insights, best time to post
    ai_assistant/    Gemini captions, replies, insights (+ local fallback)
    comments/        comment inbox, Meta webhook
    automation/      auto-reply rules + Auto DM flows (dm_flow.py)
    reports/         PDF / Excel reports
    notifications/   in-app notifications
frontend/src/
  pages/             one folder per screen
  components/        layout, composer pickers, connect modal
  context/ services/ API calls and shared state
```

More detail: [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md) · [API_DOCUMENTATION.md](API_DOCUMENTATION.md) · [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md)
