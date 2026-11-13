# SocialSync &mdash; Installation & Setup Guide

This guide details the exact steps to configure, install, and run SocialSync on a local development machine or production host.

---

## 1. System Prerequisites

Before starting, ensure the following tools are installed:
- **Operating System:** Windows 10/11, macOS, or Linux
- **Python:** Version 3.12 or higher
- **Node.js:** Version 18.x or higher (with `npm` 9.x+)
- **PostgreSQL:** Version 15+ (PostgreSQL 18 tested and verified)
- **Redis (Optional):** Version 6.x+ (if background Celery daemon is preferred over eager mode)

---

## 2. PostgreSQL Database Setup

1. Launch your PostgreSQL terminal (`psql`) as superuser `postgres`:
```sql
CREATE DATABASE socialsync_db;
```

2. Confirm user privileges:
```sql
GRANT ALL PRIVILEGES ON DATABASE socialsync_db TO postgres;
```

---

## 3. Backend Installation (Django)

1. Open PowerShell / Command Prompt at project root:
```powershell
cd c:\Users\Vennila\Desktop\pages
```

2. Create and activate a Python virtual environment:
```powershell
python -m venv backend_venv
.\backend_venv\Scripts\Activate.ps1
```
*(On macOS/Linux: `source backend_venv/bin/activate`)*

3. Install required Python packages:
```powershell
pip install django djangorestframework djangorestframework-simplejwt django-cors-headers psycopg2-binary celery redis google-genai pillow reportlab openpyxl requests python-dotenv packaging
```

4. Create `.env` file from `.env.example`:
```powershell
Copy-Item .env.example .env
```
Ensure your PostgreSQL credentials match in `.env`:
```ini
DB_NAME=socialsync_db
DB_USER=postgres
DB_PASSWORD=YourPasswordHere
DB_HOST=localhost
DB_PORT=5432
```

5. Run database migrations:
```powershell
python backend\manage.py makemigrations
python backend\manage.py migrate
```

6. Seed the database with sample agency data:
```powershell
python backend\seed_data.py
```
*(Creates Lumina Creative Studio organization, Sarah Jenkins admin account, connected Instagram & Facebook accounts, sample posts, analytics, comments, and rules).*

7. Verify the installation with the automated test suite:
```powershell
python backend\test_workflows.py
```
*(Should output `TEST RESULTS: 8 / 8 SUITES PASSED (100.0%)`)*

8. Start the Django API server:
```powershell
python backend\manage.py runserver 8000
```
The API is now running at `http://localhost:8000`.

---

## 4. Frontend Installation (React.js)

1. Open a new terminal in the `frontend` directory:
```powershell
cd c:\Users\Vennila\Desktop\pages\frontend
```

2. Install dependencies:
```powershell
npm install
```

3. (Optional) Configure environment variables:
If connecting to an API host other than `http://localhost:8000`, create `.env.local`:
```ini
VITE_API_URL=http://localhost:8000
```

4. Launch the Vite development server:
```powershell
npm run dev
```
The application will launch at `http://localhost:5173`.

---

## 5. Production Build

To compile an optimized static production bundle:
```powershell
cd frontend
npm run build
```
This produces an asset bundle in `frontend/dist/` ready for static hosting or Django reverse proxying.

