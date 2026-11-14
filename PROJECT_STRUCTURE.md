# SocialSync — Project Structure

Full-stack social media management platform for Instagram & Facebook.
**Backend:** Django 5 + Django REST Framework + Celery · **Frontend:** React 19 + Vite + Tailwind · **DB:** PostgreSQL (or SQLite via `USE_SQLITE=True`)

```
instagram/
├── backend/                          # Django REST API (runs on :8000)
│   ├── config/                       # Django project config
│   │   ├── settings.py               # Settings — reads backend/.env
│   │   ├── urls.py                   # Root URL routing (/api/...)
│   │   ├── celery.py                 # Celery app (background tasks)
│   │   ├── asgi.py / wsgi.py         # Server entry points
│   │
│   ├── apps/                         # Feature modules (one Django app each)
│   │   ├── accounts/                 # Users, organizations, JWT auth, roles, brand voice
│   │   ├── social_accounts/          # Meta OAuth, connected IG/FB accounts, publishing
│   │   │   ├── meta_service.py       #   Meta Graph API client
│   │   │   ├── publish_service.py    #   Post publishing to IG/FB
│   │   │   └── crypto.py             #   Fernet encryption for OAuth tokens
│   │   ├── content/                  # Posts, media library, hashtags
│   │   │   └── media_processing.py   #   Image/video validation & processing
│   │   ├── scheduling/               # Scheduled posts, publish queue, history
│   │   │   ├── services.py           #   Scheduling logic
│   │   │   └── tasks.py              #   Celery publish jobs
│   │   ├── analytics/                # Post & account insights
│   │   │   ├── analytics_service.py  #   Metrics aggregation
│   │   │   └── best_time_service.py  #   Best-time-to-post engine
│   │   ├── ai_assistant/             # Google Gemini features
│   │   │   ├── gemini_service.py     #   Captions, hashtags, replies
│   │   │   └── insights_service.py   #   AI insights
│   │   ├── comments/                 # Comment inbox, sync, AI reply suggestions
│   │   ├── automation/               # Rule-based workflows (auto-reply, DM triggers)
│   │   │   └── engine.py             #   Rule execution engine
│   │   ├── reports/                  # PDF/Excel report generation
│   │   │   └── report_generator.py
│   │   └── notifications/            # In-app notifications
│   │
│   │   # Each app follows the standard layout:
│   │   #   models.py · serializers.py · views.py · urls.py · tests.py · migrations/
│   │
│   ├── manage.py                     # Django CLI
│   ├── requirements.txt              # Python dependencies
│   ├── seed_data.py                  # Loads demo org, admin user, sample data
│   ├── test_workflows.py             # End-to-end workflow test suite
│   └── .env                          # Local secrets (not committed)
│
├── frontend/                         # React SPA (runs on :5173)
│   ├── public/                       # Static assets (logo, favicon)
│   ├── src/
│   │   ├── main.jsx                  # App entry
│   │   ├── App.jsx                   # Routes
│   │   ├── components/
│   │   │   ├── layout/               # AppLayout, Sidebar, StreakMenuButton
│   │   │   ├── channels/             # ConnectChannelModal
│   │   │   ├── composer/             # CreatePostModal
│   │   │   └── common/               # ErrorBoundary
│   │   ├── context/                  # Auth, SocialAccounts, Toast providers
│   │   ├── config/                   # channelsConfig
│   │   ├── services/                 # Axios API clients (api.js + one per feature)
│   │   └── pages/                    # One folder per screen
│   │       ├── authentication/       #   Login / Signup
│   │       ├── dashboard/
│   │       ├── social-accounts/
│   │       ├── content-library/
│   │       ├── create-post/
│   │       ├── ai-caption/
│   │       ├── calendar/
│   │       ├── scheduling/
│   │       ├── analytics/            #   Post, Account, Best Time to Post
│   │       ├── ai-insights/
│   │       ├── comments/             #   Inbox, AI Comment Assistant
│   │       ├── automation/
│   │       ├── reports/
│   │       ├── notifications/
│   │       └── settings/
│   ├── vite.config.js                # Dev server + /api proxy → :8000
│   ├── tailwind.config.js
│   └── package.json
│
├── socialsync_management_platform_ui/  # Design mockups (18 pages: code.html + screen.png)
│
├── .env.example                      # Environment variable template
├── README.md
├── INSTALLATION_GUIDE.md
├── ENVIRONMENT_SETUP.md
├── PROJECT_ARCHITECTURE.md
├── API_DOCUMENTATION.md
├── DATABASE_SCHEMA.md
└── TESTING_GUIDE.md
```

## Feature map (backend app ↔ frontend page)

| Feature | Backend app | Frontend page | API prefix |
|---|---|---|---|
| Auth & profile | `accounts` | `authentication/`, `settings/` | `/api/auth/` |
| Connected accounts | `social_accounts` | `social-accounts/` | `/api/social/` |
| Posts & media | `content` | `create-post/`, `content-library/` | `/api/posts/`, `/api/content/` |
| Scheduling | `scheduling` | `scheduling/`, `calendar/` | `/api/scheduling/` |
| Analytics | `analytics` | `analytics/`, `dashboard/` | `/api/analytics/` |
| AI | `ai_assistant` | `ai-caption/`, `ai-insights/` | `/api/ai/` |
| Comments | `comments` | `comments/` | `/api/comments/` |
| Automation | `automation` | `automation/` | `/api/automation/` |
| Reports | `reports` | `reports/` | `/api/reports/` |
| Notifications | `notifications` | `notifications/` | `/api/notifications/` |

## How to run

```powershell
# Terminal 1 — backend
.\backend_venv\Scripts\Activate.ps1
python backend\manage.py runserver 8000

# Terminal 2 — frontend
cd frontend
npm run dev
```
Open http://localhost:5173
