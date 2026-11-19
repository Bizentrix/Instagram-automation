# SocialSync — Full Project Analysis

*Date: 19 Nov 2026. Covers every source file in `backend/` and `frontend/src/`, including the uncommitted work. Each section was read in full. The most serious findings were then re-checked by hand in the code; those are marked ✅.*

---

## 1. What the project is

A team web app for managing **Instagram and Facebook** through the Meta Graph API.

| | |
|---|---|
| Backend | Django 6 / DRF, about 22k lines, 11 apps. Uses PostgreSQL and SimpleJWT. |
| Frontend | React 19, Vite 8 and Tailwind 3.4, about 25k lines, 18 pages. Uses FullCalendar and recharts. |
| Background work | Daemon threads inside the web process (`scheduling/local_scheduler.py`). Celery + Redis is optional. |
| Integrations | Meta Graph v25, Gemini (3.x models with a local fallback), a Cloudflare quick tunnel, Pollinations and RSS for AI images. |
| Size | 14 commits, about 151 backend tests, 19 modified and 7 untracked files not yet committed. |

### Backend apps

| App | Role |
|---|---|
| `accounts` | Users, Organization, TeamMember (owner/editor/analyst) and admin user management. **Account scoping:** a contextvar is set in the auth classes, and `AccountScopedManager` limits members to the accounts assigned to them. |
| `social_accounts` | Meta OAuth (Facebook Login, Instagram Login, unified), Fernet-encrypted tokens, publishing to Instagram and Facebook (photo, video/Reel, carousel, Story, song, own audio, tags, collaborators, location, first comment), the account Posts tab, song/place/user lookup, and demo mode. |
| `content` | MediaAsset upload and processing (Pillow, ffmpeg), posts and drafts, and the new crop/filter editor and own-audio upload. |
| `scheduling` | ScheduledPost/ScheduledJob, queue slots, the built-in scheduler, and the auto tunnel (downloads `cloudflared`). |
| `automation` | Auto-reply rules and Auto DM flows (comment → public reply → private DM → button → link). A 30-second poller plus a webhook. |
| `comments` | Unified inbox, sync, reply/hide/delete, AI reply suggestions, and the Meta webhook (HMAC verified). |
| `analytics` | Post and account insight snapshots, a 7×24 audience grid, and best time to post. |
| `ai_assistant` | Gemini captions, replies and sentiment. **Insights is dead code** (see §6). |
| `ai_images` | Brand kit, news/link/topic sources, Pillow card renderer, and auto-post. |
| `reports` | PDF (ReportLab) and Excel (openpyxl). |
| `notifications` | In-app notifications. |

### Publishing path

`POST /api/posts/` → `scheduling/services.create_post_and_dispatch` → one PostTarget and one ScheduledJob per account → scheduler tick (every 60 s) or immediately for "now" → `publish_service._publish_target_impl` → Meta container → poll status → `media_publish` → first comment.

---

## 2. Build and test status

- **Frontend:** `vite build` passes with no warnings. The largest chunks are `AccountAnalytics` (467 kB, mostly recharts), `ContentCalendar` (311 kB) and the main bundle (310 kB).
- **Backend tests:** they make **live calls to the Gemini API** (seen in the log, including `gemini-3.5-flash` → 503 and `gemini-flash-latest` → 404). A full run takes over 15 minutes, and at least one test failed in the first run. Tests must not depend on the network or on the developer's `.env`. `settings.py:10` loads `.env` with `override=True`, so `override_settings(META_...='')` in tests does not clear values that the code reads through `os.getenv`.

---

## 3. 🔴 Critical / high severity — fix first

### Security

| # | Issue | Where |
|---|---|---|
| S1 ✅ | **Anyone, without logging in, can read every organisation's notifications.** The views use `IsAuthenticatedOrReadOnly`, and the unauthenticated branch returns `Notification.objects.all()`. | `notifications/views.py:22,27` |
| S2 | **Cross-tenant notification injection.** The POST accepts writable `user`/`organization` fields (only `setdefault`), so a user can put phishing `action_link`s into another organisation's inbox. | `notifications/views.py:65-72` |
| S3 ✅ | **Another organisation's Meta token can be used and stored.** `lookup_instagram_profile_live` falls back to `get_live_meta_context()` with **no org**, which picks the newest token across all organisations. `VerifyAndConnectInstagramView` / `ConnectBulkView` then store that token on the caller's account. | `meta_service.py:536`, `views.py:1098-1156` |
| S4 ✅ | **Page access tokens written to disk in plain text.** The raw `/me/accounts` JSON is appended to `backend/meta_debug.log`, which defeats the Fernet encryption. | `meta_service.py:381-389` |
| S5 ✅ | **Password reset link poisoning.** When `FRONTEND_URL` is empty, the reset/invite link is built from the attacker-controlled `Origin` header. | `accounts/views.py:179-184` |
| S6 ✅ | **SSRF.** `/api/ai-images/generate/` with `source:'link'` (and client-supplied `news_item.image_url`) makes the server fetch any URL with no private-IP or metadata blocking, and returns the content. | `ai_images/sources.py:240`, `services.py:198-209` |
| S7 | **`ConnectConfirmView` takes `access_token` from the request body** and accepts account ids that were not discovered. | `social_accounts/views.py:817` |
| S8 | **Global webhook status leaks to every user.** `DMFlowSetupView` returns the usernames and errors of every organisation's accounts, and `?retry=1` lets any user re-register webhooks globally. | `automation/views.py:498-530` |
| S9 ✅ | **Logout revokes nothing.** It calls `token.blacklist()`, but `token_blacklist` is not in INSTALLED_APPS. Refresh tokens last 30 days and survive password changes. | `accounts/views.py:161`, `settings.py:194-200` |
| S10 | **Access tokens leak into error strings.** On network errors, `str(exc)` includes the URL with `access_token=` and is stored in `DMFlowRun.error`, `AutomationLog`, the API responses and `dm_poll_status.txt`. | `dm_flow.py:147`, `poller.py:68` |
| S11 | **OAuth state is a bearer value.** The unsigned `uuid:platform` state is reusable and the callback is AllowAny. A victim who is not logged in can be tricked into connecting their Pages to the attacker's organisation. | `social_accounts/views.py:255-334` |
| S12 | **Report files are public under `/media/`** with guessable names (`SERVE_MEDIA` defaults to True; S3 ACL `public-read`). | `reports/tasks.py:48`, `config/urls.py:46` |

### Data-loss / correctness

| # | Issue | Where |
|---|---|---|
| B1 ✅ | **`flag_review` action always crashes.** It uses the wrong Notification field names (`type`, `message`, `action_url`) and has no `user`. The exception is not caught, so comment sync aborts for every later comment and account in that run. | `automation/engine.py:275-285` |
| B2 ✅ | **Comments and Auto DM flows can be deleted by mistake.** Any Meta error containing "does not exist" is treated as "the post was deleted". Meta uses that same message for missing-permission errors. Merely opening the inbox previews can trigger it. | `automation/cleanup.py:11-13`, `meta_comments_service.py:439` |
| B3 | **Double publishing.** There is no row lock or atomic claim on jobs and targets. A "Post now" request publishing to several accounts can overlap with the 60-second scheduler tick (Reel polling takes about 3.5 min). Celery ETA plus Beat also overlap, and several gunicorn workers each start a scheduler. | `scheduling/tasks.py:103-119`, `publish_service.py:829-932` |
| B4 | **Retries re-POST non-idempotent calls and re-upload an already-read file handle,** so the retry sends an empty file. A timed-out Facebook `/feed` POST that actually succeeded is posted again. | `publish_service.py:526-563` |
| B5 ✅ | **Partial commit.** `create_post_and_dispatch` *returns* a 400 inside `transaction.atomic()`. Nothing rolls back, so the post is left in "scheduled" state with no jobs. | `scheduling/services.py:540-551` |
| B6 | **Cancelled or deleted schedules still publish,** and posts get stuck in `scheduled`. Rescheduling in Celery mode does not revoke the old ETA task. | `scheduling/views.py:98-111`, `services.py:636` |
| B7 | **Duplicate DMs and replies.** Postbacks are not deduplicated. `once_per_user` is check-then-act. Non-flow rules have no age guard, so the first sync replies to every old keyword comment. Approving a suggestion twice posts twice. | `dm_flow.py:315`, `engine.py:121`, `comments/views.py:70,585` |
| B8 | **Multi-account reports ignore the selected accounts** and report the whole organisation. | `reports/report_generator.py:58,407` |
| B9 | **Wrong token expiry.** A failed long-lived exchange stores a 1-hour token as valid for 60 days. A Facebook exchange error is treated as a 10-year system-user token. | `meta_service.py:303,670` |
| B10 | **Migration 0004 backfill mixes tenants.** It falls back to `SocialAccount.objects.first()`. | `scheduling/migrations/0004:161` |

---

## 4. 🟠 Medium

**Backend**
- Long blocking work runs inside HTTP requests: video polling (about 213 s), the CDN wait (120 s), ffmpeg (300 s), oldest-first media listing (up to 60 Graph pages), and analytics sync.
- Facebook publish never checks `resp['id']`, so a post can be marked published with `external_post_id=''`.
- Media is dropped silently: videos in Facebook multi-photo posts, carousel items beyond 10, and tags on video children.
- Timezones:
  - Unknown tz names silently become UTC.
  - Queue slots use only the primary account's tz.
  - The best-time grid is returned under the request's tz without shifting.
  - The ±1 h peak check doesn't wrap at midnight.
  - The `online_followers` weekday is probably off by one (uncertain).
- Analytics:
  - The timeline sums lifetime cumulative snapshots, so it shows running totals, not daily values.
  - The new `views` metric is stored as "impressions".
- Jobs stuck in `running` are never recovered. AI image sets stuck in `working` after a restart are never recovered.
- Throttling uses the per-process LocMem cache, and `X-Forwarded-For` lets clients bypass the login limit.
- Excel formula injection from captions. ReportLab markup is not escaped, so a `<` or `&` in a caption breaks the PDF.
- `bool("false") == True` in several PATCH handlers (`admin_views.py:201`, `notifications/views.py:92`, `automation/views.py:330`).
- Many 500s on bad input: `int()`/`float()` on non-numeric params, and `request.data[...] =` on an immutable QueryDict.
- Disk leaks: `video_frames/`, `audio/`, `reels/`, `*_ig.jpg` and `ai_images/bg/` are never cleaned up.
- The auto tunnel downloads `cloudflared` **latest** with no checksum and exposes the whole backend publicly while DEBUG is on.
- Insecure defaults: `DEBUG='True'`, then `ALLOWED_HOSTS=*`, `CORS_ALLOW_ALL_ORIGINS` with credentials, and a fixed dev `SECRET_KEY`. `DEMO_MODE` also defaults on, so production without Meta keys silently fakes publishing.
- Prompt injection: `ai_auto_reply` posts Gemini output from comment text publicly with no human review.

**Frontend**
- **Broken Tailwind classes ✅.** v4-style names are used with Tailwind 3.4: `bg-primary/12`, `/8`, `/6`, `shadow-xs`, `rounded-xs`, `border-3`, `backdrop-blur-xs`, `py-0.2`, in about 25 files. These generate **no CSS**. As a result:
  - Active sidebar items have no background.
  - The "Authenticating…" spinner is invisible.
  - The mobile backdrop is not blurred.
- **CreatePost**
  - ✅ `SongBar` is defined inside the render function, so the song seek bar remounts about 4 times a second and dragging it breaks.
  - A failed upload leaves a `blob:` URL that is then sent as `media_url`.
  - A successful post can show "Could not dispatch post", because the refresh after posting is inside the same `try`. That invites a double post.
  - Save Draft is not disabled while saving.
  - Drafts lose per-channel captions and the format. A photo + song draft reopens in photo mode and drops the song.
  - One shared `isUploadingMedia` flag is cleared by whichever upload finishes first.
- **Calendar and scheduling**
  - FullCalendar never sets `timeZone`, so grid positions disagree with the labels after you change the tz.
  - SchedulePost previews use the browser's local time.
  - Times are sent in two formats: UTC ISO and naive local + tz.
  - "Tomorrow" defaults use the UTC date.
  - SchedulePost, QuickSlot and reschedule do not validate past times.
  - `CalendarModals.runAction` has no `catch`.
- **Async, polling and memory**
  - Many fetches have no stale-response guard (analytics, best time, account switch, calendar).
  - AiImageStudio and AutoPostTab poll for 4 minutes after unmount.
  - Object URLs are never revoked.
  - The `AudioContext` leaks when decoding fails.
- `SocialAccounts.jsx:1622` flashes a full-screen "Connecting Meta Accounts" overlay on every account refresh.
- A stale "Logged out successfully" toast appears on the next reload.
- **Dark mode (uncommitted)**
  - The login page becomes light text on a light background.
  - The heatmap, charts and tooltips keep hard-coded light colours.
  - The `.bg-white` override makes toggle knobs invisible.
  - `ThemeToggle` is mounted only on the Dashboard.
- JWTs are stored in localStorage, so any XSS can steal them. There is no `dangerouslySetInnerHTML` anywhere, which is good.

---

## 5. Uncommitted work (19 modified + 7 untracked files)

| Area | What it does | Verdict |
|---|---|---|
| Photo editor (`content/views.py` crop view, `photo_edit.py`, `CropModal.jsx`, `photoFilters.js`) | Crop, filters, text and overlays. Saves a new MediaAsset and keeps the original. | Works. Malformed `edits` values give a 500. The CropModal "Centre" button uses a stale closure. Crop offset and zoom are not restored when re-editing. |
| Own audio (`AudioUploadView`, `AudioTrimmer.jsx`, `_clean_audio`, `_video_with_own_audio`) | Upload your own audio, trim it, and mix it into the Reel with ffmpeg. | Works. Audio files are not tied to an organisation and are never deleted. |
| Instagram song part (`InstagramSongPartView`) | Downloads the song preview from the Meta CDN. | Restricted correctly: allowlisted hosts, no redirects, 25 MB cap. |
| Smart song search (`media_service.smart_audio_search`) | Spelling variants searched in parallel, ranked with difflib. | Logic is OK. Up to 7 extra Graph calls per query, run in threads. |
| Slideshow changes (`publish_service.py`) | Keeps the photo's aspect ratio, 15 s length, songs sent as `video_url` with a resumable fallback, plus `_check_song_attached`. | Instagram-song slideshows now have **no audio track** (`-an`); whether Meta applies the song to them is unverified. EXIF rotation may not match. **Location is now dropped silently**, but the UI text still says it goes into the caption. |
| Dashboard and analytics | `?account=` carried in links, thumbnails on Up Next, post previews on comments. | OK. A stale `?account` persists after choosing "All accounts". |
| Theme (`tailwind.config.js`, `index.css`, `index.html`, `ThemeToggle.jsx`) | Light and dark mode through CSS variables. | Incomplete. See §4, dark mode. |

---

## 6. Dead code and cleanup

- `frontend/src/components/composer/CreatePostModal.jsx` (**1,215 lines**) is never rendered ✅. `openCreatePostModal()` only navigates to `/create-post`.
- In `SocialAccounts.jsx`, about 700 lines of a 4-step wizard are mostly unreachable. The `lookup_form` view in `ConnectChannelModal` is unreachable.
- **AI insights**:
  - The backend still has `AIInsightsView`, `insights_service.py`, `generate_analytics_insights`, the `AIInsight` model and its tests, but nothing in the frontend uses them.
  - `/api/ai/reply/` and the `AIRecommendation` model are unused too.
  - The empty folder `frontend/src/pages/ai-insights/` is left over.
- `gemini_service.py` contains a bad merge:
  - Lines 313-318 are unreachable, so `collect_media_parts(media_url=…)` returns None.
  - Lines 321-430 redefine helpers that already exist.
  - `model_used` is hard-coded to `gemini-2.5-flash`.
- There are two team-management APIs with different role vocabularies and rules: `/api/auth/team/` (owner/editor/analyst) and `/api/auth/admin/users/` (admin/member).
- `social_accounts.urls` is mounted twice: `/api/social/` and `/api/social-accounts/`.
- Unused service functions: `authService.js`, most of `socialService`, the analytics helpers, the rules/logs part of automationService, and the AI suggestion functions in commentService.
- Unused npm dependency: `lucide-react`.
- Duplicated helpers:
  - Account dedup (5 or more copies).
  - Avatar-with-badge (about 6).
  - Number formatters and `timeAgo`.
  - Brand-voice dict (3 copies).
  - Keyword matching (2).
  - Instagram container polling (2).
  - ffmpeg duration parsers (2).
- Oversized files: `CreatePost.jsx` (2,800 lines, about 90 `useState` calls), `social_accounts/views.py` (1,637), `SocialAccounts.jsx` (1,637), `ContentCalendar.jsx` (1,364), `publish_service.py` (1,254).

---

## 7. Dependencies and operations

- `requirements.txt` has lower bounds only and no lock file. The migrations were generated by Django 6.0.10, while the requirements allow Django 5.1. Production uses `psycopg2-binary`.
- **Debug and status files in `backend/`** are git-ignored but hold sensitive data in plain text:
  - `meta_debug.log`: Meta page tokens.
  - `publish_debug.log`.
  - `ai_debug.log`: commenter names and comment text.
  - `dm_poll_status.txt`: commenter names and comment text.
- `seed_data.py` creates a superuser with a password that is published in the README.
- `start_production.bat` serves Waitress over plain HTTP on `0.0.0.0:8000`.

---

## 8. Test coverage gaps

There are no tests for:
- **Tenant isolation:** notifications, webhook setup status, cross-org token fallback, and members' reports.
- **Duplicate and concurrent behaviour:** concurrent or duplicate publishing, retry behaviour, `flag_review`, postback dedupe, and double approve.
- **Error and lifecycle handling:** "missing permission" vs "deleted post" errors, cancel/delete of schedules, the 400 partial commit, and invalid timezones.
- **Data correctness:** `online_followers` weekday correctness and token redaction.
- **New uncommitted features:** crop with edits and overlays, own-audio access across orgs, slideshow and own-audio publishing, and `_check_song_attached`.

---

## 9. Recommended order of work

1. **Security hotfixes (small, contained):**
   1. S1 and S2: change notifications to `IsAuthenticated` and make `user`/`organization` read-only.
   2. S3: pass `org` everywhere and remove the org-less fallback.
   3. S4: delete `meta_debug.log` and remove that logging.
   4. S5: require `FRONTEND_URL`.
   5. S8: filter the webhook status by org.
   6. S9: add `token_blacklist` to INSTALLED_APPS.
   7. S7: never accept tokens from the client.
2. **Crash and data loss:**
   1. B1: fix the Notification fields.
   2. B2: match only Meta error code/subcode for a genuinely deleted object, and soft-delete.
   3. B5: raise instead of returning inside `atomic()`.
3. **Duplicate publishing:**
   1. B3: atomically claim jobs with `UPDATE … WHERE status='queued'` / `select_for_update(skip_locked=True)`.
   2. Don't retry non-idempotent POSTs; reopen the file on each upload attempt.
4. **Production safety:**
   1. Secure defaults (DEBUG False, `DEMO_MODE` off).
   2. SSRF guard for the ai_images fetches.
   3. A pinned `cloudflared` with a checksum.
   4. Redact tokens from error strings.
5. **Frontend:**
   1. Fix the v4-style Tailwind classes (or upgrade Tailwind).
   2. Move `SongBar` out of the render function.
   3. Fix the upload error state.
   4. Set the calendar `timeZone`.
   5. Finish dark mode before committing it.
6. **Cleanup:**
   1. Delete `CreatePostModal.jsx`, the insights backend and the duplicate team API.
   2. Split `CreatePost.jsx`.
   3. Mock Gemini and Meta in the tests and stop reading `.env` during tests.
