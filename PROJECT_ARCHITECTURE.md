# SocialSync — Architecture

## 1. Overview

```mermaid
graph TD
    Browser["React 19 web app (Vite, Tailwind)"]
    API["Django 5 + DRF API (JWT / session auth, per-user account scoping)"]
    DB[("PostgreSQL")]
    Sched["Built-in scheduler thread (or Celery worker + Beat with Redis)"]
    Tunnel["Cloudflare quick tunnel (public https address on a PC)"]
    Meta["Meta Graph API v25 (Instagram + Facebook)"]
    Gemini["Google Gemini (captions, replies, insights)"]

    Browser -->|/api JSON, /media files| API
    API --> DB
    API --> Gemini
    API -->|publish, insights, comments, DMs, songs, places| Meta
    Sched -->|publish due posts, read flow comments, sync| Meta
    Sched --> DB
    Meta -->|downloads media, webhooks| Tunnel --> API
```

- **One server in production:** Waitress serves the built React app (`frontend/dist`) and the API on port 8000.
- **Development:** Vite on https://localhost:5173 forwards `/api` and `/media` to Django on port 8000.
- **No Redis needed:** with `CELERY_ALWAYS_EAGER=True` a daemon thread (`apps/scheduling/local_scheduler.py`) runs the background jobs inside the server.

---

## 2. Users, roles and account scoping

| Role | Who | Can do |
|---|---|---|
| **Admin** | Superuser, or `TeamMember.role = owner` | Everything: connect/disconnect accounts, manage users, delete posts, all accounts |
| **Member** | `TeamMember.role = editor / analyst` | Only the accounts in `TeamMember.assigned_accounts`; no connecting, no team settings |

How access is enforced (`apps/accounts/scoping.py`):

1. Custom auth classes (`ScopedJWTAuthentication`, `ScopedSessionAuthentication`) set a request-scoped *account scope* (a contextvar) after login.
2. Every account-related model uses an `AccountScopedManager`, so `Model.objects` automatically returns only rows for allowed accounts — posts, comments, analytics, flows, reports, notifications…
3. `AccountScopeResetMiddleware` clears the scope after each request. Background jobs run unscoped.
4. `IsWorkspaceAdmin` guards admin-only endpoints (connect, disconnect, user management, delete).

Login is username + password; public sign-up is off unless `ALLOW_PUBLIC_SIGNUP=True`. Admins manage users at `/manage-users` (API `/api/auth/admin/users/`) or in Django admin (`/admin/`).

---

## 3. Publishing pipeline

```
Create Post → POST /api/posts/  (scheduling/services.py: create or update draft, clean tags/song/collaborators)
            → PostTarget per account → ScheduledJob (now / best time / queue / custom time)
            → scheduler: process_due_scheduled_jobs → publish_service.publish_target_to_meta
```

`apps/social_accounts/publish_service.py` picks the right Meta flow per target:

| Case | Instagram | Facebook |
|---|---|---|
| 1 photo / video | Container → publish (Reels for video) | `/photos` or `/videos` |
| Several photos/videos | Carousel: child containers + `CAROUSEL` parent | Multi-photo post (`attached_media`) |
| Song chosen (1 item, or "Reel with song") | Reel with `audio_configuration`; photos become a 9:16 slideshow video (ffmpeg via `imageio-ffmpeg`) | Posted without the song |
| Tags / collaborators / location | `user_tags`, `collaborators`, `location_id` on the container | Not supported by Meta |
| First comment | Posted after publishing | Posted after publishing |

Photos on the PC are made public through the auto tunnel (or hosted on the linked Page's CDN). Each target gets an idempotency key so retries never double-post.

---

## 4. Auto DM (comment → DM)

```
Comment arrives  ── webhook (/api/comments/webhook/meta/, needs Live app + Advanced Access)
                 └─ or poller every 30 s (apps/automation/poller.py: comments of each flow's posts)
      ↓
comments/sync_service.ingest_incoming_comment  (dedupe by comment id, sentiment)
      ↓
automation/engine.rule_matches_comment  (keyword, specific post, created after flow, once per person, 7-day limit)
      ↓
automation/dm_flow.start_flow  → public reply (optional) → private reply DM (link button / image / PDF / video)
      ↓
DMFlowRun stages: commented → dm_sent → clicked → link_sent → link_opened  (or failed + error)
```

- `GET/POST /api/automation/dm-flows/<id>/activity/` explains every comment on the flow's post in plain words (sent, failed + friendly Meta error, wrong word, other post, before the flow, own account).
- Own-account comments are never DMed (Instagram forbids it); the poller remembers the last one so the UI can explain.
- Post previews for flows are stored in `AutomationRule.flow.post_previews`.

---

## 5. Other services

| Area | Module | Notes |
|---|---|---|
| Account Posts tab | `social_accounts/media_service.py` | Lists media fast, then batch insights (Graph batch API, cached 15 min); delete / edit caption / commenting; songs (`/ig_audio`, browse merges trending + language searches, cached 30 min); places; collaborator lookup (Business Discovery) |
| Best time to post | `analytics/best_time_service.py` | Meta online-followers or post engagement → 7×24 heatmap, top slots; the UI turns slots into next real dates |
| Comments inbox | `comments/` | Sync, reply, hide, delete, AI suggestions; post previews (`get_post_preview`, cached 6 h) |
| AI | `ai_assistant/gemini_service.py` | Gemini with a local fallback when no key / rate-limited |
| Reports | `reports/` | ReportLab PDF, OpenPyXL Excel |
| Tokens | `social_accounts` | Encrypted with `FERNET_KEY`; refreshed every 6 h |
| Demo Mode | `social_accounts/demo_service.py` | Sample accounts and data when Meta keys are empty |

---

## 6. Frontend

- **State:** `AuthContext` (user, `isAdmin`), `SocialAccountsContext` (accounts the user may see, connect modal), `ToastContext`.
- **Services:** one file per API area in `src/services/` (axios with JWT + automatic refresh).
- **Routing:** `src/App.jsx`; every page is lazy-loaded inside `AppLayout` (sidebar + error boundary). `/signup` redirects to `/login`; `/users` redirects to `/manage-users`.
- **Design:** Tailwind with Material-style tokens (`primary`, `surface-container…`), Inter font, Material Symbols icons.

See [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) for the file map, [API_DOCUMENTATION.md](API_DOCUMENTATION.md) for endpoints and [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) for tables.
