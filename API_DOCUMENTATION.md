# SocialSync — API Reference

- **Base URL:** `http://localhost:8000` (in development the web app calls it through Vite at `https://localhost:5173/api/...`)
- **Format:** JSON (`multipart/form-data` for uploads; PDF/XLSX for report downloads)
- **Auth:** `Authorization: Bearer <access token>` (SimpleJWT). Tokens come from `/api/auth/login/`; refresh with `/api/auth/token/refresh/`.
- **Scoping:** every list only returns data for the accounts the user may see. Endpoints marked **(admin)** need an admin.
- **Errors:** `{"error": "..."}` or `{"detail": "..."}` with a 4xx/5xx status.

---

## Auth and users — `/api/auth/`

| Method | Path | Description |
|---|---|---|
| POST | `login/` | `{"email": "<username or email>", "password": "..."}` → `{user, access, refresh}` |
| POST | `logout/` | Ends the session |
| POST | `token/refresh/` | `{"refresh": "..."}` → new access token |
| GET, PATCH | `profile/` | Current user (`is_workspace_admin`, name, avatar…) |
| POST | `password-reset/`, `password-reset/confirm/` | Reset by email link |
| POST | `register/` | Public sign-up — returns 403 unless `ALLOW_PUBLIC_SIGNUP=True` |
| GET, POST, PATCH, DELETE | `team/` | Team members (list is empty for non-admins) |
| GET, POST | `admin/users/` **(admin)** | List users / create: `{name, username, email, password, role: "admin"\|"member", account_ids: [..]}` |
| PATCH, DELETE | `admin/users/<id>/` **(admin)** | Edit (role, accounts, password, `is_active`) / remove. You can't remove your own admin role or the last admin |

## Connected accounts — `/api/accounts/`

`/api/social/` and `/api/social-accounts/` are aliases of the connect/list endpoints.

| Method | Path | Description |
|---|---|---|
| GET | `` | Accounts the user may see |
| GET | `connect/meta/` **(admin)** | Meta login URL |
| GET, POST | `callback/meta/` **(admin)** | OAuth callback |
| POST | `<id>/reconnect/`, `<id>/disconnect/` **(admin)** | Refresh token / disconnect |
| POST | `<id>/sync/` | Sync profile + insights |
| GET | `<id>/overview/` | Account summary |
| GET | `<id>/media/?after=` | Posts on the account (Posts tab), with cached insights |
| GET | `<id>/media/insights/?ids=a,b` | Views, reach, saves, shares for those posts (batched, cached 15 min) |
| DELETE | `<id>/media/<media_id>/` **(admin)** | Delete the post on Instagram/Facebook |
| PATCH | `<id>/media/<media_id>/` | `{"comments_enabled": bool}` (Instagram) or `{"caption": "..."}` (Facebook) |
| GET | `<id>/audio/?q=&type=music\|original_sound&browse=1` | Instagram songs. `browse=1` merges trending + language/mood searches |
| GET | `<id>/locations/?q=` | Instagram places (needs App Review; returns a `note` otherwise) |
| GET | `<id>/users/lookup/?username=` | Collaborator preview (Business Discovery): name, picture, followers |

Other `/api/social/` endpoints: `connect/start/`, `connect/available/`, `connect/confirm/`, `home-summary/`, `publish/`, `lookup-instagram/`, `oauth/url/`, `oauth/callback/`, `<id>/refresh/`.

## AI Image — `/api/ai-images/`

| Method | Path | Description |
|---|---|---|
| GET, PUT | `brand/` | Brand kit. PUT **(admin)** is multipart: `brand_name, handle, website, accent_color, color2, color3, follow_title, follow_sub_1, follow_sub_2, hashtags, feeds, default_size, logo` (file) or `remove_logo=true` |
| GET | `news/?q=` | Latest stories with a photo from the brand kit feeds; `used: true` if already turned into a post |
| POST | `generate/` | `{mode: "single"\|"carousel", source: "news"\|"link"\|"topic", size: "4:5"\|"1:1", takeaways: 1-5, include_outro, takeaway_background: "ai"\|"photo"\|"brand", news_item?, link?, topic?: {headline, points[], tag, background}}` → set with `slides`, `media_ids`, `caption` |
| GET | `sets/` | Recent generated sets |
| GET, PATCH, DELETE | `sets/<id>/` | PATCH `{slides: [{index, text, tag, highlight}], caption, size}` redraws the images (leave a slide out to remove it) |
| POST | `sets/<id>/posted/` | `{post_id}` — remember which post used the set |
| PUT, POST | `autopilot/` **(admin)** | PUT `{enabled, every_hours, mode, account_ids, start_now}`; POST runs one auto-post now |

## Content and posts

| Method | Path | Description |
|---|---|---|
| GET, POST, DELETE | `/api/media/` | Media library (upload with `file`) |
| GET, DELETE | `/api/media/<id>/` | One media file |
| GET | `/api/posts/?status=draft` | Posts / drafts |
| POST | `/api/posts/` | Create, schedule or save a draft (below) |
| GET, PATCH, DELETE | `/api/posts/<id>/` | One post |
| GET | `/api/posts/calendar/` | Calendar feed |

`POST /api/posts/` body:

```json
{
  "mode": "now | schedule | draft",
  "dispatch_type": "queue | next | custom",
  "post_id": 12,
  "caption": "Text…",
  "account_ids": [1, 2],
  "media_id": 5,
  "media_ids": [5, 6, 7],
  "format_type": "feed | reel | story",
  "audio": {"id": "5877…", "title": "…", "artist": "…", "duration_ms": 153000},
  "user_tags": [{"username": "vicky", "x": 0.3, "y": 0.4, "media_index": 0}],
  "collaborators": ["bizentrixbytes"],
  "location": "Chennai",
  "location_id": "110970792263184",
  "first_comment": "…",
  "scheduled_time": "2026-11-24T10:00:00+05:30",
  "per_channel_captions": {"2": "Facebook caption"}
}
```

- `dispatch_type` (with `mode: schedule`): `queue` = next free queue slot, `next` = first upcoming slot (moves others down), `custom` = `scheduled_time` (the app's *Best time* button sends the recommended time as `custom`).
- `post_id` turns an existing draft into the real post.
- A song makes a single photo/video a Reel. With several photos the post stays a carousel unless `format_type` is `reel` (slideshow with the song).
- Up to 3 collaborators; tags are cleaned to valid usernames.

## Scheduling — `/api/scheduling/`

| Method | Path | Description |
|---|---|---|
| GET, POST | `` | Scheduled posts |
| PATCH, DELETE | `<id>/` | Change / cancel |
| GET, POST, PATCH, DELETE | `slots/<account_id>/` | Posting-queue time slots |
| GET | `calendar/` | Calendar feed |

## Analytics — `/api/analytics/`

| Method | Path | Description |
|---|---|---|
| GET | `dashboard/`, `summary/`, `growth/`, `top-posts/`, `posts/`, `accounts/` | Insights data |
| GET, POST | `best-time/?account=` | Heatmap, top slots, best day / peak slot; POST syncs audience data |
| POST | `sync/` | Sync insights |
| GET | `export/` | Export |

## AI — `/api/ai/`

| Method | Path | Description |
|---|---|---|
| POST | `caption/` | 3 captions (from the photo/video frames when Gemini is set) |
| POST | `reply/` | Comment reply suggestion |
| GET, POST | `insights/` | AI analysis and suggestions |
| GET | `hashtags/?accounts=` | Most-used hashtags |

## Comments — `/api/comments/`

| Method | Path | Description |
|---|---|---|
| GET | `` | Inbox (filters: status, sentiment, account, search) |
| GET | `post-previews/?comment_ids=1,2` | Post each comment is on: `{posts: {post_id: {caption, image, permalink, timestamp}}}` (cached 6 h) |
| POST | `sync/` | Pull new comments now |
| POST | `<id>/reply/`, `<id>/hide/`, `<id>/delete/`, `<id>/suggest-reply/` | Act on a comment |
| GET, POST | `webhook/meta/` | Meta webhook (verify token + signed events) — no auth |
| GET, POST, PATCH | `ai-suggestions/…` | AI reply queue: list, generate, approve, approve-all, reject |

## Automation and Auto DM — `/api/automation/`

| Method | Path | Description |
|---|---|---|
| GET, POST | `rules/` | Keyword auto-reply rules |
| GET, PATCH, DELETE | `rules/<id>/`; POST `rules/<id>/toggle/` | One rule |
| GET, POST | `dm-flows/` | Auto DM flows |
| GET, PATCH, DELETE | `dm-flows/<id>/` | One flow (+ recent runs) |
| GET | `dm-flows/posts/?account=` | Recent posts for the "which post" picker |
| POST | `dm-flows/files/` | Upload an image / PDF / video / audio to send in DMs |
| GET | `dm-flows/setup/` | Go-live status (webhook, messaging, last error) |
| GET, POST | `dm-flows/<id>/activity/` | Comments on the flow's post with what happened; POST checks Instagram now |
| POST | `dm-flows/<id>/test/` | Check whether a comment text matches (no DM sent) |
| GET | `r/<token>/` | Tracked link redirect (no auth) |
| GET | `logs/` | Automation log |

Flow body:

```json
{
  "name": "Comment \"pic\" → DM",
  "account_id": 3,
  "keywords": ["pic"],
  "post_ids": ["17912345678901234"],
  "post_previews": [{"id": "17912345678901234", "image": "https://…", "caption": "…", "permalink": "https://…"}],
  "is_active": true,
  "flow": {
    "match": "contains | exact",
    "once_per_user": true,
    "public_reply": {"enabled": true, "replies": ["Check your DMs 📩"]},
    "opening_dm": {"enabled": false, "text": "…", "button": "Send me the link"},
    "link_dm": {"text": "Here you go 👇", "url": "https://…", "button": "Open",
                "file": {"path": "dm_files/…", "name": "photo.jpg", "kind": "image", "size": 9000}}
  }
}
```

Empty `post_ids` = any post.

## Reports — `/api/reports/`

| Method | Path | Description |
|---|---|---|
| GET, POST | `` | List / create report |
| GET, DELETE | `<id>/`; GET `<id>/download/` | One report / file |
| GET | `export/?format=pdf\|xlsx` | Instant export |

## Notifications — `/api/notifications/`

`GET, POST ''` · `PATCH, DELETE <id>/` · `POST <id>/read/` · `POST mark-all-read/` · `POST, DELETE clear-all/`
