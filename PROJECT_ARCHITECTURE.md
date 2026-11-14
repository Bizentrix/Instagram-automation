# SocialSync &mdash; Project Architecture & System Design

## 1. Architectural Overview

SocialSync follows a clean, decoupled, service-oriented architecture designed for multi-tenant scalability, strict separation of concerns, and resilient background task processing.

```mermaid
graph TD
    Client["React.js Frontend (Vite, Tailwind, Recharts, FullCalendar)"]
    API["Django REST Framework API Gateway (JWT Bearer Auth)"]
    DB[("PostgreSQL 18 Database (Multi-Tenant Org Isolation)")]
    Queue["Redis Message Broker (Broker DB 0)"]
    Worker["Celery Background Worker (Idempotent Dispatch Tasks)"]
    Gemini["Google Gemini AI API (Caption & Sentiment Analysis)"]
    MetaAPI["Meta Graph API (Instagram & Facebook Endpoints)"]
    Reports["ReportLab & OpenPyXL Engine (PDF & XLSX Streaming)"]

    Client -->|Axios REST / JSON| API
    API -->|Read/Write ORM| DB
    API -->|Enqueue Publish Tasks| Queue
    Queue -->|Consume Task| Worker
    Worker -->|Execute Graph API Dispatch| MetaAPI
    Worker -->|Update Status| DB
    API -->|SDK Inference| Gemini
    API -->|Binary Stream| Reports
    Reports -->|Download| Client
```

---

## 2. Frontend Architecture (React.js)

### 2.1 Design System Integration
The frontend strictly embodies the **Clarity & Rhythm** Google Stitch design tokens:
- **Primary Color:** `#635beb` (Stripe-inspired modern indigo)
- **Primary Container:** `#4a3fd1` (Deep royal interactive violet)
- **Neutral Surface Palette:**
  - `surface-container-lowest`: `#ffffff`
  - `surface-container-low`: `#fbf8ff`
  - `surface-container`: `#f5f2fb`
  - `surface-container-high`: `#efeaf5`
- **Typography:** Inter (`font-sans`) paired with Material Symbols Outlined icons.

### 2.2 Directory Structure
```
frontend/
├── src/
│   ├── components/
│   │   ├── layout/
│   │   │   ├── Sidebar.jsx        # Navigation + per-account Channels list
│   │   │   └── AppLayout.jsx      # Layout wrapper with per-page error boundary
│   │   ├── channels/              # Connect Instagram / Facebook modal
│   │   ├── composer/              # Emoji picker, location picker
│   │   └── common/                # PageHeader, ErrorBoundary
│   ├── pages/
│   │   ├── authentication/        # Page 01: Login & Signup dual-mode
│   │   ├── dashboard/             # Page 02: Operational command center
│   │   ├── social-accounts/       # Page 03: Manage accounts + per-account detail page
│   │   ├── auto-dm/               # Auto DM: comment -> DM flow list & builder
│   │   ├── content-library/       # Page 04: Media asset library with storage gauge
│   │   ├── create-post/           # Page 05: Multi-channel composer & simulated frames
│   │   ├── ai-caption/            # Page 06: Tone-based AI caption generator
│   │   ├── calendar/              # Page 07: FullCalendar drag-and-drop schedule
│   │   ├── scheduling/            # Page 08: Exact publish timing & Celery sync
│   │   ├── analytics/             # Pages 09, 10, 11: Best Time, Post & Account Analytics
│   │   ├── ai-insights/           # Page 12: Algorithmic momentum & content ideas
│   │   ├── comments/              # Pages 13, 14: Unified inbox & AI reply assistant
│   │   ├── automation/            # Page 15: Keyword DM triggers & moderation shields
│   │   ├── reports/               # Page 16: Custom report builder & exports
│   │   ├── notifications/         # Page 17: Live system alert stream
│   │   └── settings/              # Page 18: Organization, brand voice & Meta credentials
│   ├── services/
│   │   ├── api.js                 # Axios instance with JWT interceptors
│   │   ├── socialService.js       # Meta channel operations
│   │   ├── contentService.js       # Media asset management and post drafting
│   │   ├── schedulingService.js   # Celery scheduling API
│   │   ├── analyticsService.js    # Metric aggregations and heatmap data
│   │   ├── aiService.js           # Gemini API integrations
│   │   ├── commentService.js      # Comment inbox & sentiment actions
│   │   ├── automationService.js   # Workflow rules engine
│   │   ├── reportService.js       # PDF and Excel downloads
│   │   └── notificationService.js # Notification stream and status
│   ├── context/
│   │   └── AuthContext.jsx        # Global user session provider
│   ├── App.jsx                    # React Router configuration
│   └── main.jsx                   # Application bootstrap
```

### 2.3 Token Interceptor Architecture
All outbound requests in `api.js` automatically inject `Authorization: Bearer <token>`. In the event of a `401 Unauthorized` token expiration, the Axios response interceptor pauses in-flight requests, calls `/api/auth/token/refresh/` using the stored refresh token, updates local storage, and transparently retries the failed request.

---

## 3. Backend Architecture (Django & DRF)

The Django backend is structured into 10 decoupled business domain applications:

```
backend/
├── config/                        # Project configuration root
│   ├── settings.py                # Database, CORS, Celery, JWT & Gemini settings
│   ├── urls.py                    # Root URL router mapping all 10 apps
│   ├── celery.py                  # Celery application initialization
│   └── wsgi.py                    # WSGI deployment entrypoint
├── apps/
│   ├── accounts/                  # User, Organization, UserProfile, TeamMember
│   ├── social_accounts/           # SocialAccount, OAuthCredential, Meta sync
│   ├── content/                   # MediaFile, Post, PostMedia, Caption, Hashtag
│   ├── scheduling/                # ScheduledPost, PublishingHistory, Celery tasks
│   ├── analytics/                 # PostAnalytics, AccountAnalytics aggregations
│   ├── ai_assistant/              # Google Gemini API client & tone generator
│   ├── comments/                  # Comment, CommentReply, sentiment classifications
│   ├── automation/                # AutomationRule, AutomationLog, Auto DM flows (DMFlowRun)
│   ├── reports/                   # Report, ReportLab PDF & OpenPyXL Excel views
│   └── notifications/             # Notification model & alert feeds
└── seed_data.py                   # Initial agency data seeder (demo login)
```

---

## 4. Multi-Tenant Organization Isolation

Data isolation is enforced at the PostgreSQL database level through foreign key relationships to the `Organization` model:
- Every `Post`, `MediaFile`, `SocialAccount`, `AutomationRule`, and `Report` belongs explicitly to an `Organization`.
- Agency administrators and team members belong to organizations with designated roles (`owner`, `admin`, `editor`, `analyst`).
- Queries and mutation operations validate organization tenancy before returning data.

---

## 5. Background Task Processing (Celery & Redis)

1. When a post is scheduled on Page 08, a `ScheduledPost` record is created with `status='queued'` and target UTC timestamp.
2. The endpoint queues an asynchronous Celery task `publish_scheduled_post_task` with an `eta` timestamp matching `scheduled_time`.
3. When the worker fires, it validates account credentials, dispatches the payload to the Meta Graph API, and writes an entry to `PublishingHistory`.
4. If Celery is configured with `CELERY_TASK_ALWAYS_EAGER = True`, tasks execute synchronously in local development environments where a background broker daemon is not running.

---

## 6. AI Intelligence Pipeline (Google Gemini)

The AI assistant connects to the **Google Gemini API** (`google-genai` SDK):
- **Caption Generator:** Analyzes campaign topic, desired tone (Viral Hook, Educational, Minimalist), target platform, and custom organizational brand voice to return structured caption variations with predicted engagement scores.
- **Sentiment & Reply Assistant:** Evaluates incoming comment context and sentiment to propose authentic, brand-aligned suggested responses for 1-click team approval.
- **Audience Timing Analysis:** Analyzes historical engagement clusters to detect algorithmic sweetspots.

---

## 7. Report Generation Pipeline

- **PDF Documents:** Compiled dynamically in memory via **ReportLab** (`SimpleDocTemplate`, `Table`, `ParagraphStyle`), returning publication-ready vector PDFs complete with corporate branding, KPI tables, and AI recommendations.
- **Excel Spreadsheets:** Assembled via **OpenPyXL** with stylized headers, custom column widths, formula-friendly integer formats, and multi-channel breakdowns.

