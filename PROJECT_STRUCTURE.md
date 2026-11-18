# SocialSync — Project Structure

```
insta/
├── README.md                    Overview, features, quick start
├── INSTALLATION_GUIDE.md        Step-by-step install (dev + production)
├── ENVIRONMENT_SETUP.md         All backend/.env settings, Meta app setup, background jobs
├── PROJECT_ARCHITECTURE.md      How the pieces fit together
├── PROJECT_STRUCTURE.md         This file
├── API_DOCUMENTATION.md         REST endpoints
├── DATABASE_SCHEMA.md           Tables and fields
├── TESTING_GUIDE.md             Automated tests + manual checklist
├── .env.example                 Template for backend/.env
├── start_production.bat         Build + migrate + run Waitress on :8000 (Windows)
├── venv/                        Python virtual environment (not in git)
│
├── backend/
│   ├── manage.py
│   ├── requirements.txt
│   ├── seed_data.py             Demo workspace + admin user (sarah.jenkins)
│   ├── .env                     Your settings (not in git)
│   ├── config/                  settings.py, urls.py (API + serves the React build), celery.py, wsgi.py
│   ├── media/                   Uploaded files, DM files, generated Reels (not in git)
│   ├── bin/                     cloudflared.exe, downloaded by the auto tunnel (not in git)
│   ├── tunnel_url.txt           Current public address (written at startup, not in git)
│   ├── webhook_status.txt       Meta webhook registration result (not in git)
│   └── apps/
│       ├── accounts/            Organization, UserProfile, TeamMember (roles + assigned accounts),
│       │                        login/password reset, admin user management (admin_views.py),
│       │                        per-user account scoping (scoping.py, authentication.py, middleware.py),
│       │                        Django admin (admin.py)
│       ├── social_accounts/     Meta OAuth + connect flow (meta_service.py, views.py),
│       │                        publishing (publish_service.py: carousel, Reels + song, slideshow, tags),
│       │                        Account Posts tab, songs, places, collaborator lookup (media_service.py),
│       │                        Demo Mode (demo_service.py)
│       ├── content/             MediaAsset, Post (drafts, song, tags, collaborators, location), PostTarget
│       ├── scheduling/          ScheduledPost/Job, services.py (create post/draft), tasks,
│       │                        local_scheduler.py (built-in jobs), auto_tunnel.py
│       ├── analytics/           Snapshots, AudienceActivity, best_time_service.py
│       ├── ai_assistant/        Gemini service + fallback (captions, replies)
│       ├── ai_images/           AI Image: brand kit, news sources, card renderer, auto-post
│       ├── comments/            Comment inbox, replies, AI suggestions, Meta webhook, post previews
│       ├── automation/          Auto-reply rules (engine.py), Auto DM (dm_flow.py),
│       │                        30-second comment checker (poller.py, tasks.py), activity explanations (views.py)
│       ├── reports/             PDF / Excel reports
│       └── notifications/       In-app notifications
│
└── frontend/
    ├── package.json             npm run dev | dev:https | build
    ├── vite.config.js           Dev server + /api and /media proxy to :8000
    ├── tailwind.config.js       Design tokens
    └── src/
        ├── App.jsx              Routes (lazy-loaded pages)
        ├── context/             AuthContext (isAdmin), SocialAccountsContext, ToastContext
        ├── services/            api.js (axios + token refresh) and one service per API area
        ├── config/              channelsConfig (brand icons), avatar, accountLabel
        ├── components/
        │   ├── layout/          AppLayout, Sidebar (channels, role), StreakMenuButton
        │   ├── channels/        ConnectChannelModal (Connect to Instagram)
        │   ├── composer/        PostPreview (feed/carousel/Reels/Facebook), LocationPicker, EmojiPicker, CreatePostModal
        │   └── common/          PageHeader, ErrorBoundary, AccountAvatars
        └── pages/
            ├── authentication/  LoginSignup (/login), ResetPassword
            ├── dashboard/       Home
            ├── admin/           AdminUsers (/manage-users)
            ├── social-accounts/ SocialAccounts (Manage All Accounts), AccountDetail (/accounts/:id, Posts tab)
            ├── create-post/     CreatePost (carousel, song, tags, collaborators, drafts)
            ├── content-library/ ContentLibrary (media + Drafts)
            ├── calendar/        ContentCalendar (Publish)
            ├── scheduling/      SchedulePost
            ├── comments/        CommentsInbox (Community)
            ├── auto-dm/         AutoDmList, AutoDmBuilder (4 steps + Live activity)
            ├── analytics/       PostAnalytics, AccountAnalytics (Insights), BestTimeToPost
            ├── ai-caption/      AiCaptionGenerator
            ├── ai-images/       AiImageStudio (Create, My images, Brand kit, Auto-post)
            ├── reports/         Reports
            ├── notifications/   Notifications
            └── settings/        SettingsProfile (team section for admins only)
```

## Main routes

| URL | Page |
|---|---|
| `/login` | Sign in (username + password) |
| `/dashboard` | Home |
| `/social-accounts`, `/accounts/:id` | Manage All Accounts, account detail + Posts |
| `/create-post` | Create Post |
| `/content-library` (`?tab=drafts`) | Content Library / Drafts |
| `/calendar`, `/schedule-post` | Publish calendar, scheduling |
| `/comments-inbox` | Community |
| `/auto-dm`, `/auto-dm/new`, `/auto-dm/:id` | Auto DM |
| `/account-analytics` (`?tab=…`), `/post-analytics`, `/best-time-to-post`, `/reports` (`/ai-insights` redirects to Summary) | Insights |
| `/manage-users` | Admin: users and account access |
| `/settings-profile`, `/notifications` | Settings, notifications |
| `/admin/` (port 8000) | Django admin |
