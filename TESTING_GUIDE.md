# SocialSync — Testing Guide

---

## 1. Automated tests

```powershell
cd backend
python manage.py test apps          # 151 tests, about 1–2 minutes
python manage.py test apps.automation   # one app only
cd ..\frontend
npm run build                       # production build must finish without errors
```

The tests use a temporary PostgreSQL database (created and removed automatically) and never call Meta or Gemini — all external calls are mocked.

| Test file | What it covers |
|---|---|
| `accounts/tests.py`, `accounts/test_security.py` | Login, password reset, sign-up off by default, team invites, workspace isolation, first comment |
| `accounts/test_admin_access.py` | Admin vs member access, assigned accounts only, admin user management, team list admin-only |
| `social_accounts/tests.py`, `test_connect_platform.py`, `test_local_media_publish.py`, `test_demo.py` | Meta connect / OAuth, publishing photos and videos from this PC, Demo Mode |
| `social_accounts/test_account_media.py` | Account Posts tab: listing, batch insights + cache, delete, edit caption, commenting on/off |
| `social_accounts/test_carousel_audio.py` | Carousels, Facebook multi-photo, Reels with a song, swipe post vs Reel, song search (browse + cache), tag people, collaborators, collaborator lookup, location tag + fallback, drafts |
| `content/tests.py` | Media library, posts, drafts |
| `scheduling/tests.py` | Queue, scheduled jobs, built-in scheduler |
| `analytics/tests.py` | Insights, best time to post |
| `ai_assistant/tests.py` | Captions, replies, insights (with fallback) |
| `comments/tests.py`, `comments/test_post_preview.py` | Inbox, webhook signature, replies, hide/delete, post previews |
| `automation/tests.py`, `test_dm_flow.py`, `test_dm_files.py` | Auto-reply rules, Auto DM flows (keywords, specific posts + previews, button taps, files/images), 30-second comment checker and the activity explanations |
| `reports/tests.py`, `notifications/tests.py` | PDF/Excel reports, notifications |

Run these before every deployment; all must pass.

---

## 2. Manual checklist (Demo Mode or real accounts)

| Area | Steps | Expected |
|---|---|---|
| Login | Open `/login`, sign in with username + password | Dashboard opens; no "Create account" link |
| Admin users | **Admin** → New user, role *Member*, tick 1 account | The member logs in and sees only that account everywhere; no Connect buttons; no Team section in Settings |
| Connect | Admin → Manage All Accounts → **Connect to Instagram** | Accounts appear in the sidebar under Channels |
| Account Posts | Open an account → **Posts** | Grid loads, then views/likes appear; ⋯ menu works; delete asks for confirmation (admin only) |
| Create Post – carousel | Add 3 photos, reorder, Share Now | Preview shows 1/3 swipe; Instagram gets a carousel, Facebook a multi-photo post |
| Create Post – song | Add 1 photo + a song | Preview switches to Reels with centred photo; song search filters as you type, chips work |
| Photos + song | 3 photos + song | *Swipe post* / *Reel with song* choice appears |
| Tag / collaborators / location | Tag 2 people, add a collaborator, pick a location | Counts on the buttons; preview header shows "you and collaborator" + location |
| Drafts | Save Draft → Content Library → Drafts → Edit draft | Everything comes back (photos, song, tags, location, accounts) |
| Auto DM | New flow → account → specific post → word → image → Save | Card shows "Works on this post"; Live activity shows comments with reasons; comment from another account → DM within ~30 s |
| Community | Open a comment | "Comment on this post" card with picture, caption, View post |
| Best Time | Insights → Best Time to Post | Next real date + time banner; dates on slots and heatmap rows |
| Reports | Insights → Reports → PDF / Excel | Files download and open |

---

## 3. When something fails on real accounts

| Symptom | Check |
|---|---|
| Delete / insights refused | Permission missing → add it in the Meta app, then **Connect channel** again (not Reconnect) |
| No Auto DM | Flow page → Live activity: it shows the reason (own account, wrong word, wrong post, Meta error). In Development mode only Instagram Testers can receive DMs |
| Photos don't publish | `backend/tunnel_url.txt` must contain a working https address (auto tunnel) |
| Location not tagged | Instagram place search needs App Review; the location goes into the caption instead |
