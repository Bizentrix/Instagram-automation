# SocialSync &mdash; Environment Setup & Configuration

This document provides a configuration guide for external services, database drivers, Celery task workers, and AI credentials.

---

## 1. Environment Variable Reference (`.env`)

Create a `.env` file in the project root:

```ini
# ========================================================
# CORE DJANGO SETTINGS
# ========================================================
SECRET_KEY=socialsync-insecure-django-secret-key-prod-randomized
DEBUG=True
ALLOWED_HOSTS=*

# ========================================================
# POSTGRESQL DATABASE
# ========================================================
DB_NAME=socialsync_db
DB_USER=postgres
DB_PASSWORD=Billgates@123
DB_HOST=localhost
DB_PORT=5432

# ========================================================
# CELERY TASK QUEUE & REDIS
# ========================================================
REDIS_URL=redis://localhost:6379/0
# When CELERY_ALWAYS_EAGER is True, Celery tasks run synchronously without a standalone Redis process
CELERY_ALWAYS_EAGER=True

# ========================================================
# GOOGLE GEMINI API (FREE TIER)
# ========================================================
GEMINI_API_KEY=your_google_gemini_api_key_here

# ========================================================
# META GRAPH API CREDENTIALS (INSTAGRAM & FACEBOOK)
# ========================================================
META_APP_ID=your_meta_app_id_here
META_APP_SECRET=your_meta_app_secret_here
META_REDIRECT_URI=http://localhost:5173/social-accounts
```

---

## 2. Google Gemini API Integration

1. Visit [Google AI Studio](https://aistudio.google.com/).
2. Click **Get API key** and generate a free-tier API key.
3. Paste the key into `.env`:
   ```ini
   GEMINI_API_KEY=AIzaSy...
   ```
4. The backend service (`apps/ai_assistant/gemini_service.py`) automatically imports the modern `google.genai` SDK:
   - When a valid key is provided, calls query `gemini-2.5-flash` for high-speed captioning, viral score inference, and sentiment reply generation.
   - If the API key is not yet set or hits a rate limit, the service seamlessly engages the built-in fallback heuristic engine so the UI remains 100% interactive and operational.

---

## 3. Meta Developer App Configuration (Instagram & Facebook)

To publish posts and pull insights from production Instagram and Facebook channels:

1. Navigate to the [Meta for Developers Portal](https://developers.facebook.com/).
2. Create an App with the **Business** use case.
3. Add **Instagram Graph API** and **Facebook Login for Business** products.
4. Under **Settings > Basic**, copy your **App ID** and **App Secret** into `.env`.
5. Under **Facebook Login > Settings**, add the OAuth redirect URI:
   ```
   http://localhost:5173/social-accounts
   ```
6. Required Meta permission scopes configured in SocialSync:
   - `pages_show_list`
   - `pages_read_engagement`
   - `pages_manage_posts`
   - `instagram_basic`
   - `instagram_content_publish`
   - `instagram_manage_comments`
   - `instagram_manage_insights`

---

## 4. Background Task Queue (Celery & Redis)

### Development Mode (Zero-Config Eager Queue)
By default, `CELERY_TASK_ALWAYS_EAGER = True` is enabled in `backend/config/settings.py`. Scheduled posts dispatched via Page 08 execute immediately in-process without requiring a running Redis server.

### Production Daemon Mode
For true asynchronous, timed scheduling:
1. Start a local or remote Redis instance:
   ```powershell
   redis-server
   ```
2. In `.env`, set:
   ```ini
   CELERY_ALWAYS_EAGER=False
   ```
3. Start the Celery worker process:
   ```powershell
   celery -A config worker --loglevel=info -P solo
   ```
4. Start the Celery Beat scheduler:
   ```powershell
   celery -A config beat --loglevel=info
   ```

---

## 5. Security & Token Lifetimes

In `backend/config/settings.py`, JWT tokens are managed via `djangorestframework-simplejwt`:
- **Access Token Lifetime:** 60 minutes
- **Refresh Token Lifetime:** 7 days
- **Token Rotation:** Active (new refresh tokens are issued on rotation, invalidating old credentials).

