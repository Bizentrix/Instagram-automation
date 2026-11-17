# SocialSync — Installation Guide

How to install and run SocialSync on a Windows PC (macOS/Linux commands are the same apart from the paths and the `activate` line).

---

## 1. What you need

| Tool | Version |
|---|---|
| Python | 3.12 or newer |
| Node.js | 20 or newer (with npm) |
| PostgreSQL | 16 or newer (18 tested) |
| Redis | Optional — only when you run a separate Celery worker |

---

## 2. Database

Create an empty database called `socialsync_db` in pgAdmin, or:

```sql
CREATE DATABASE socialsync_db;
```

If PostgreSQL is stopped, start it (PowerShell as admin): `Start-Service postgresql-x64-18`.

---

## 3. Backend (Django API, port 8000)

From the project folder:

```powershell
python -m venv venv
.\venv\Scripts\activate                 # macOS/Linux: source venv/bin/activate
pip install -r backend\requirements.txt
copy .env.example backend\.env          # the backend only reads backend\.env
```

Edit `backend\.env` — at least `SECRET_KEY`, `FERNET_KEY` and `DATABASE_URL` (see [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md)). Then:

```powershell
cd backend
python manage.py migrate
python seed_data.py                     # demo workspace + admin login (first time only)
python manage.py runserver 8000
```

Log in with the demo admin: username **sarah.jenkins**, password **SocialSync@2026** (change it after the first login).
Create more people under **Admin** in the sidebar, or with `python manage.py createsuperuser`.

While the backend runs, its built-in scheduler publishes scheduled posts every minute, checks Auto DM comments every 30 seconds and syncs comments every 5 minutes — no Redis or Celery needed.

---

## 4. Web app (React + Vite, port 5173)

```powershell
cd frontend
npm install
npm run dev:https          # https://localhost:5173 — Meta login needs https
```

`npm run dev` (plain http) also works if you don't connect real Meta accounts. Vite forwards `/api` and `/media` to the backend on port 8000.

---

## 5. Production (one server for app + API)

1. In `backend\.env`: `DEBUG=False`, a long random `SECRET_KEY`, `ALLOWED_HOSTS`, `FRONTEND_URL`, `DATABASE_URL` and the `EMAIL_*` settings.
2. Double-click **`start_production.bat`**. It creates the `venv`, installs packages, builds the web app (`frontend/dist`), migrates the database, collects static files and starts **Waitress** on port 8000 — app and API on one address.
3. Put HTTPS in front (Cloudflare Tunnel, IIS/Nginx reverse proxy or a cloud load balancer).

Linux equivalent:

```bash
pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
cd backend && python manage.py migrate && python manage.py collectstatic --noinput
waitress-serve --port=8000 config.wsgi:application
```

---

## 6. Check the installation

```powershell
cd backend
python manage.py test apps       # 151 automated tests, all should pass
cd ..\frontend
npm run build                    # must finish without errors
```

More: [TESTING_GUIDE.md](TESTING_GUIDE.md)
