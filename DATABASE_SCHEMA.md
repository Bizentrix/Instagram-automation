# SocialSync — Database Schema

PostgreSQL, managed by Django migrations (`python manage.py migrate`). Every business table has an `organization` foreign key (one workspace per organization). Tables linked to a social account use a scoped manager, so a **member** only ever reads rows for the accounts assigned to them (see [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md#2-users-roles-and-account-scoping)).

Table names are `<app>_<model>` in lower case (e.g. `content_post`).

```mermaid
erDiagram
    Organization ||--o{ SocialAccount : has
    Organization ||--o{ TeamMember : has
    TeamMember }o--o{ SocialAccount : "assigned_accounts"
    Post ||--o{ PostTarget : "one per account"
    Post ||--o{ PostMedia : "ordered media"
    PostMedia }o--|| MediaAsset : uses
    PostTarget }o--|| SocialAccount : "published to"
    PostTarget ||--o{ ScheduledJob : "scheduled by"
    SocialAccount ||--o{ Comment : receives
    Comment ||--o{ CommentReply : has
    AutomationRule ||--o{ DMFlowRun : runs
    DMFlowRun }o--|| Comment : "triggered by"
    SocialAccount ||--o{ AudienceActivity : "7x24 heatmap"
```

---

## accounts

| Table | Key fields |
|---|---|
| **Organization** | name, slug, plan, brand_voice, weekly_posting_goal, timezone |
| **UserProfile** | user (1:1 Django `auth_user`), organization, avatar / avatar_url, role (label) |
| **TeamMember** | organization, user, **role** (`owner` = Admin, `editor` / `analyst` = Member), **assigned_accounts** (M2M → SocialAccount: what a member may see), joined_at |
| **BrandVoiceSettings** | organization (1:1), brand_prompt, tone, target_audience, cta_style, emoji_usage, banned_words, default_hashtags |

Superusers and `owner` members are admins. Login uses Django's `auth_user` (username + password).

## social_accounts

| Table | Key fields |
|---|---|
| **SocialAccount** | organization, platform (`instagram` / `facebook`), account_id, external_id, username, display_name, profile_picture_url, followers/follows/media counts, linked_page_id / name, connection_source (how it was connected: `meta_oauth`, `meta_unified`, `instagram_login`), publishing_mode, timezone, **access_token** (encrypted with `FERNET_KEY`), token_expires_at, status, is_active, last_synced_at |
| **OAuthCredential** | social_account (1:1), access_token, token_type, expires_at, scopes |
| **MetaOAuthSession** | Temporary data during the connect flow (session_id, user_access_token, answers) |
| **ChannelScheduleSlot** | social_account, day_of_week, time_slot, is_active — the posting queue times |

## content

| Table | Key fields |
|---|---|
| **MediaAsset** | file, thumbnail, filename, file_type (`image` / `video`), mime_type, size, width/height, duration, frames (video frames for AI), storage_backend, external_url, uploaded_by |
| **Post** | author, title, caption_text, post_type (`feed` / `reel` / `story`), status (`draft`, `scheduled`, `published`…), location, first_comment, **audio** (chosen song: id, title, artist, duration_ms), **user_tags** (`[{username, x, y, media_index}]`), **collaborators** (≤ 3 usernames), **location_id** (Instagram place), scheduled_at, timezone |
| **PostTarget** | post, account, custom_caption, status, external_post_id, container_id, permalink, error_message, idempotency_key, scheduled_at, published_at |
| **PostMedia** | post, media_file, order (item 1 = carousel cover) |
| **Caption** | post, tone, content, is_ai_generated, viral_score |
| **Hashtag** | name, posts (M2M) |

## scheduling

| Table | Key fields |
|---|---|
| **ScheduledPost** | post, scheduled_time, timezone, status, publishing_mode, dispatch_type, per_channel_captions, retry_count, social_accounts (M2M) |
| **ScheduledJob** | post, account, post_target, scheduled_post, scheduled_at, status, idempotency_key, attempts / max_attempts, next_retry_at, last_error, executed_at |
| **PublishingHistory** | scheduled_post, social_account, platform_post_id, published_at, status, error_message |

## analytics

| Table | Key fields |
|---|---|
| **PostAnalytics** | account, post, reach, impressions, likes, comments, shares, saves, video_views, completion_rate, snapshot_at |
| **AccountAnalytics** | social_account, followers_count, profile_views, website_clicks, reach_30d, engagement_rate |
| **PostInsightSnapshot** | post, post_target, account, likes, comments, reach, impressions, saves, shares, video_views, engagement_rate, snapshot_date |
| **AccountInsightSnapshot** | account, followers_count, followers_delta, profile_visits, website_clicks, reach, impressions, engagement_rate, demographics, snapshot_date |
| **AudienceActivity** | account, weekday (0 = Monday), hour (0–23), score, source, sample_size — the Best Time heatmap |

## ai_assistant

| Table | Key fields |
|---|---|
| **AIInsight** | account, date range, positive_momentum, bottlenecks, recommendations, content_ideas, posts_analyzed, model_used |
| **AIRecommendation** | title, description, category, impact_level, actionable_link |
| **AIConversation** | user, prompt, response, model_used, tokens_used |

## comments

| Table | Key fields |
|---|---|
| **Comment** | social_account, content_post, platform_comment_id (unique per comment), **post_id** (Instagram/Facebook post the comment is on), post_title, author_name / username / avatar, content, sentiment, status, external_created_at, is_read, is_hidden |
| **CommentReply** | comment, author, reply_text, external_reply_id, is_ai_generated, is_approved, sent_at |
| **AIReplySuggestion** | comment, account, suggested_text, edited_text, tone_used, status, reviewed_by, sent_at, error_message |

## automation

| Table | Key fields |
|---|---|
| **AutomationRule** | account (empty = all accounts), name, trigger_type, keywords, action_type (`dm_flow` for Auto DM, or reply/DM/hide rules), action_payload, rate_limit_per_hour, **flow** (Auto DM settings: match, once_per_user, public_reply, opening_dm, follow_gate, link_dm with url/file, and `post_previews`), **post_ids** (empty = any post), status, is_active, execution_count |
| **AutomationLog** | automation_rule, account, comment, action_taken, status, details, executed_at |
| **DMFlowRun** | rule, account, comment, commenter_id / username, recipient_id, post_id, comment_text, **stage** (`commented`, `dm_sent`, `clicked`, `follow_gate`, `link_sent`, `link_opened`, `failed`), public_reply_text, token (tracked link), error, is_test, timestamps per stage |

## reports and notifications

| Table | Key fields |
|---|---|
| **Report** | generated_by, title, report_type, date range, metrics, format (`pdf` / `xlsx`), status, file, file_size, accounts (M2M) |
| **Notification** | user, account, title, description, notification_type, category, status, action_link, metadata, is_read |

---

## Data kept outside the database

| What | Where |
|---|---|
| Uploaded media, DM files (`dm_files/`), generated Reels (`reels/`) | `backend/media/` (or S3 / Cloudinary) |
| Short-lived caches: post insights (15 min), songs (30 min), post previews (6 h), Auto DM checker status and last own comment | Django cache |
| Public tunnel address, webhook status | `backend/tunnel_url.txt`, `backend/webhook_status.txt` |
