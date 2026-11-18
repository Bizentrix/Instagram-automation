# SocialSync

A team web app for managing **Instagram and Facebook** in one place. You can:

- connect many accounts and post to them (photos, carousels, Reels with music)
- schedule posts at your audience's best time
- read and answer comments, and send automatic DMs to people who comment a keyword
- track results and download reports

An **admin** connects the accounts and creates users. Each user only sees and posts to the accounts the admin assigns to them.

**Stack:** Django 5 + DRF (API) · React 19 + Vite + Tailwind (web app) · PostgreSQL · Google Gemini (AI) · Meta Graph API v25

---

## Features

### Accounts and team

| Feature | What it does | Where |
|---|---|---|
| Connect accounts | Connect Instagram professional accounts and Facebook Pages with one **Connect to Instagram** button. Only admins can connect, reconnect or disconnect. | Manage All Accounts |
| Users and access | The admin creates users (name, username, password) and gives each a role. **Admin** has everything; **Member** sees only their assigned accounts. Members have no Meta login of their own. | **Admin** in the sidebar (`/manage-users`), or Django admin |
| Login | Username and password only. There is no public sign-up (turn it on with `ALLOW_PUBLIC_SIGNUP=True`). | `/login` |
| Per-user view | The sidebar, Settings and every list show only what the logged-in user may see. Team settings are for admins only. | Everywhere |

### Account Posts tab

- Every post on the account in a grid, with views, reach, likes, comments, saves and shares.
- The post list loads first and the numbers follow, so the page stays fast.
- Instagram-style **⋯** menu on each post:
  - delete (admin only; also removes it from Instagram/Facebook)
  - edit the caption (Facebook)
  - turn commenting on or off
  - view insights, copy the link, open the post
  - a detail window for each post

Where: Manage All Accounts → account → **Posts**

### Create Post

| Feature | What it does |
|---|---|
| Media | Upload or pick from the library. Up to 10 photos/videos make an Instagram carousel or a Facebook multi-photo post. Drag thumbnails to reorder; item 1 is the cover. |
| Songs | Search Instagram's licensed music library as you type, with language and mood chips (Tamil, Hindi, English, Love, Party…) and **Original audio**. Preview before choosing. A post with a song is published as a Reel. |
| Photos + song | Choose **Swipe post** (a carousel without the song) or **Reel with song** (a slideshow). Meta's API can't attach a song to a carousel. |
| Tag people | Click on the photo to tag @usernames, separately on each carousel photo. Reels tag people by name. |
| Collaborators | Up to 3. Shows your other connected accounts and looks up typed usernames (picture, name, followers). |
| Location | Searches places as you type. Instagram places become a real location tag; other places go into the caption. |
| AI captions | Gemini writes 3 captions about the photo. Your most-used hashtags and an emoji picker sit next to it. |
| First comment | Posted automatically right after publishing. |
| Live preview | Phone preview for Instagram feed, carousel and Reels, and for Facebook. Shows the location and collaborators. |
| Publishing targets | Each account shows its profile picture and the platform. |
| Drafts | Save, reopen and finish later. Everything is kept: photos, song, tags, collaborators and location. Drafts are in Content Library → Drafts. |
| Schedule | **Share Now**, **Share Next** (front of the queue), **Add to Queue**, **Schedule** (pick a date and time) or **Best Time** (your audience's peak). |

### AI Image (sidebar → AI Image)

Make branded post images with your logo, ready to post. Where: **AI Image**.

| Feature | What it does |
|---|---|
| Sources | **Tech news** (latest stories with a photo from free RSS feeds; already-used stories are marked), **Paste a link** (title, photo and summary from any article), **My own topic** (headline + points). |
| Single or carousel | Single = cover image. Carousel = cover + 1–5 key-point slides + a "Follow us" slide, like a news page carousel. |
| Brand kit | Logo, brand name, handle, website, 3 colours, "Follow us" words, hashtags, news feeds, default shape (4:5 or 1:1). Admins edit it; members use it. |
| Text | Key points are written by Gemini when `GEMINI_API_KEY` is set, otherwise taken from the article. One word is highlighted in your colour. All words can be edited before posting. |
| Pictures | Article photo for the cover. Key-point slides use free AI pictures (Pollinations, no key), a different crop of the photo, or brand colours. |
| Post | **Post now**, **Add to queue**, **Schedule** (date and time), or **More options** to open it in Create Post. Images are also saved in Content Library. |
| Auto-post | Every 1–24 hours, makes a news carousel or single image and posts it to the chosen accounts automatically. |

### Auto DM

When someone comments a keyword, SocialSync sends them a DM and, if you want, replies publicly too. Where: **Auto DM**.

- **4-step setup:**
  1. account
  2. **which post** (one specific post, or any post)
  3. keyword
  4. what to send: a link, an **image** (upload or pick from the library), a PDF or video, or both
- **Works without Meta webhooks:** SocialSync checks the comments on your flow's posts every 30 seconds.
- **Live activity panel:** every comment on the post, with a plain reason for each:
  - ✅ "DM sent", or ❌ the real error
  - "Doesn't contain the word"
  - "Different post"
  - "You commented from your own account"
- **Check now** button to look at Instagram immediately.
- **Optional extras:** a button-tap step (ManyChat style), a "follow first" gate, custom texts and one DM per person per post.

### Community

- Comments from every account in one inbox, with filters (unread, sentiment, inquiries, spam).
- Each comment shows **which post it is on**: picture, caption, date and a **View post** link.
- Reply manually, draft a reply with AI, or hide/delete on Instagram/Facebook.

### Insights

| Tab | What it shows |
|---|---|
| Summary / Post Analytics | Reach, likes, comments, saves, top posts, format comparison |
| Best Time to Post | Best day and hour from Meta's online-follower data, the **next real date and time** to post (e.g. "Tuesday, 24 November 2026 at 10:00 AM"), the top 3 slots with dates, and a 24×7 heatmap with dates. Click to schedule. |
| Reports | PDF and Excel, per account or all accounts |

### Demo Mode

Without Meta keys the app runs with sample accounts, so every feature can be tried right away.

---

## Run it on your computer (Windows)

**Needs:** Python 3.12+, Node.js 20+ and PostgreSQL 16+.

### 1. Database

Create an empty PostgreSQL database called `socialsync_db` (pgAdmin or `createdb socialsync_db`).
If PostgreSQL is stopped, start it from PowerShell as admin: `Start-Service postgresql-x64-18`.

### 2. Backend (API on port 8000)

```powershell
cd backend
python -m venv ..\venv
..\venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example .env        # then edit .env (database password, keys)
python manage.py migrate
python seed_data.py              # demo workspace + admin login (first time only)
python manage.py runserver 8000
```

Log in with the demo admin from `seed_data.py`: username **sarah.jenkins**, password **SocialSync@2026**. Change the password after the first login.

- **More users:** add them under **Admin** in the sidebar.
- **Your own superuser:** `python manage.py createsuperuser`.
- **Forgotten password:** use **Forgot password?**. Without an email server, the reset link is printed in the backend window.

While the backend runs, a built-in scheduler does the background work, with no Redis or Celery needed (`CELERY_ALWAYS_EAGER=True`):
- publishes scheduled posts every minute
- checks Auto DM comments every 30 seconds
- runs AI Image auto-post when it is due (checked every 5 minutes)
- syncs comments every 5 minutes

### 3. Web app (port 5173)

```powershell
cd frontend
npm install
npm run dev:https      # https://localhost:5173  (Meta login needs https)
```

Pull in code changes with **Ctrl + F5** in the browser. Restart the backend after backend changes.

---

## Run in production (one server for app + API)

1. In `backend/.env`, set:
   - `DEBUG=False`
   - a long random `SECRET_KEY`
   - `ALLOWED_HOSTS=your-domain,localhost`
   - `FRONTEND_URL=https://your-domain`
   - `DATABASE_URL`
   - `EMAIL_*`, so password-reset emails are delivered
2. Double-click **`start_production.bat`**. It installs dependencies, builds the web app, migrates the database and starts **Waitress** on port 8000.
3. Put HTTPS in front: a Cloudflare Tunnel, an IIS/Nginx reverse proxy or a cloud load balancer. Point Meta's redirect URL and webhooks at that address.
4. Keep the server running. For heavy use, set `CELERY_ALWAYS_EAGER=False` and run a Redis-backed Celery worker + beat instead.

---

## Turn on the real integrations

| Feature | What to put in `backend/.env` | Notes |
|---|---|---|
| AI captions from the photo | `GEMINI_API_KEY` | Free key at aistudio.google.com/apikey |
| Real Instagram / Facebook | `META_APP_ID`, `META_APP_SECRET`, `META_REDIRECT_URI=https://localhost:5173/social-accounts` | Add the same redirect URL in your Meta app. Until App Review is approved, only people with a role on the Meta app can connect. |
| Publishing photos/videos | `META_PUBLIC_MEDIA_BASE_URL` | Meta downloads media from a public https address. Leave it empty on a PC: the backend starts a free Cloudflare tunnel by itself (downloading `cloudflared` once if needed) and saves the address in `backend/tunnel_url.txt`. Turn this off with `AUTO_TUNNEL=False`. |
| Deleting posts on Instagram | `META_ENABLE_POST_DELETE=True` | Needs the `instagram_manage_contents` permission. Connect the account again with **Connect channel** (not Reconnect). |
| Auto DM | `META_ENABLE_MESSAGING=True`, `META_WEBHOOK_VERIFY_TOKEN`, `PUBLIC_BASE_URL` (optional) | Needs `instagram_manage_messages`. See below. |
| Public sign-up | `ALLOW_PUBLIC_SIGNUP=True` | Off by default: only admins create users. |

### Auto DM: what Meta requires

- **Comments are checked every 30 seconds.** Meta only sends instant comment webhooks to apps that are **Live** with **Advanced Access**, so SocialSync doesn't rely on them.
- **While your Meta app is in Development mode,** Instagram only lets it DM people with a role in the app. Add your test account under App roles → **Instagram Tester**. To DM everyone, the app must be Live after App Review.
- **Test from a different account.** Instagram never lets an account DM itself.
- **The account must be public,** and the person gets the DM in Messages (or Message requests).

### Limits set by Meta (not by SocialSync)

- A song can be added only to Reels. A carousel can't have a song, and there are no polls or prompts.
- A carousel can't be a Story.
- Facebook posts are published without tags, collaborators or a song.
- Instagram location search needs App Review (*Page Public Metadata Access*). Until then the location goes into the caption.
- Apps get Instagram's business music library, which is smaller than the one personal accounts see and differs by country.

---

## Tests

```powershell
cd backend
python manage.py test apps       # 151 automated tests
cd ..\frontend
npm run build                    # production build check
```

## Project layout

```
backend/
  config/            settings, urls, celery
  apps/
    accounts/        users, roles, admin user management, account scoping per user
    social_accounts/ Meta login, connected accounts, publishing (carousel, Reels + song, tags),
                     account posts / insights / delete, song + location + user lookup, demo mode
    content/         posts, drafts, media library
    scheduling/      queue, scheduled jobs, built-in scheduler + auto tunnel
    analytics/       insights, best time to post
    ai_assistant/    Gemini captions, replies, insights (+ local fallback)
    comments/        comment inbox, post previews, Meta webhook
    automation/      auto-reply rules, Auto DM flows (dm_flow.py), 30-second comment checker (poller.py)
    ai_images/       AI Image: brand kit, news/link/topic sources, Pillow card renderer, auto-post
    reports/         PDF / Excel reports
    notifications/   in-app notifications
frontend/src/
  pages/             one folder per screen (admin, auto-dm, create-post, comments, analytics…)
  components/        layout, composer (preview, location picker), connect modal
  context/ services/ API calls and shared state
```

## Documentation

| File | What's in it |
|---|---|
| [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md) | Step-by-step install, development and production |
| [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md) | Every `backend/.env` setting, Meta app permissions, auto tunnel, background jobs |
| [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md) | How it works: roles and access, publishing, Auto DM pipeline |
| [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md) | File map and routes |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | REST endpoints with request examples |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Tables and fields |
| [TESTING_GUIDE.md](TESTING_GUIDE.md) | Automated tests, manual checklist, troubleshooting |
