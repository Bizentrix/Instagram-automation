# SocialSync &mdash; Database Schema Specification (PostgreSQL)

## 1. Relational Database Overview

SocialSync operates on a dedicated **PostgreSQL 18** relational database (`socialsync_db`). The schema enforces referential integrity through foreign keys, cascade rules, composite indexes, and enum-restricted fields.

---

## 2. Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    ORGANIZATION ||--o{ USER_PROFILE : scopes
    ORGANIZATION ||--o{ TEAM_MEMBER : includes
    USER ||--o| USER_PROFILE : has
    USER ||--o{ TEAM_MEMBER : participates
    ORGANIZATION ||--o{ SOCIAL_ACCOUNT : owns
    SOCIAL_ACCOUNT ||--o| OAUTH_CREDENTIAL : authenticates
    ORGANIZATION ||--o{ MEDIA_FILE : stores
    ORGANIZATION ||--o{ POST : drafts
    POST ||--o{ POST_MEDIA : contains
    MEDIA_FILE ||--o{ POST_MEDIA : referenced_by
    POST ||--o{ SCHEDULED_POST : queues
    SOCIAL_ACCOUNT ||--o{ SCHEDULED_POST : publishes_to
    SCHEDULED_POST ||--o{ PUBLISHING_HISTORY : logs
    POST ||--o{ POST_ANALYTICS : measures
    SOCIAL_ACCOUNT ||--o{ ACCOUNT_ANALYTICS : tracks
    SOCIAL_ACCOUNT ||--o{ COMMENT : receives
    COMMENT ||--o{ COMMENT_REPLY : answers
    ORGANIZATION ||--o{ AUTOMATION_RULE : configures
    AUTOMATION_RULE ||--o{ AUTOMATION_LOG : records
    ORGANIZATION ||--o{ REPORT : generates
    USER ||--o{ NOTIFICATION : alerts
```

---

## 3. Table Specifications

### 3.1 Organization & User Management (`apps/accounts`)

#### Table: `accounts_organization`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Unique organization identifier |
| `name` | `VARCHAR(255)` | NOT NULL | Agency or enterprise company name |
| `slug` | `VARCHAR(100)` | UNIQUE, NOT NULL | URL-safe identifier slug |
| `brand_voice` | `TEXT` | DEFAULT '' | Custom AI prompt guideline for tone |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Record creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | AUTO_UPDATE | Last update timestamp |

#### Table: `accounts_userprofile`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Profile record identifier |
| `user_id` | `INTEGER` | UNIQUE, FK -> `auth_user.id` | Associated standard Django user |
| `role` | `VARCHAR(50)` | DEFAULT 'Agency Admin' | Assigned administrative role |
| `avatar_url` | `VARCHAR(500)` | DEFAULT '' | Cloud or remote profile image link |
| `phone_number` | `VARCHAR(50)` | DEFAULT '' | Optional contact number |

#### Table: `accounts_teammember`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Membership identifier |
| `organization_id`| `BIGINT` | FK -> `accounts_organization.id`| Associated organization |
| `user_id` | `INTEGER` | FK -> `auth_user.id` | Member user account |
| `role` | `VARCHAR(50)` | DEFAULT 'editor' | Access privilege tier (`owner`, `admin`, `editor`, `viewer`) |
| `joined_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Membership grant timestamp |

---

### 3.2 Social Account Connections (`apps/social_accounts`)

#### Table: `social_accounts_socialaccount`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Social account identifier |
| `organization_id`| `BIGINT` | FK -> `accounts_organization.id`| Owning organization |
| `platform` | `VARCHAR(20)` | NOT NULL, ENUM (`instagram`, `facebook`) | Connected Meta platform |
| `platform_account_id` | `VARCHAR(255)` | NOT NULL | Meta Graph API ID |
| `name` | `VARCHAR(255)` | NOT NULL | Display name or `@handle` |
| `account_type` | `VARCHAR(50)` | NOT NULL | Business, Creator, or Facebook Page |
| `profile_image_url` | `VARCHAR(500)` | DEFAULT '' | Profile avatar URL |
| `followers_count` | `INTEGER` | DEFAULT 0 | Synchronized follower count |
| `is_active` | `BOOLEAN` | DEFAULT TRUE | Operational connection flag |
| `token_days_left`| `INTEGER` | DEFAULT 60 | Days until OAuth token expiration |
| `permissions` | `JSONB` | DEFAULT '[]' | Granted Meta API permission scopes |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Registration timestamp |
| `updated_at` | `TIMESTAMPTZ` | AUTO_UPDATE | Last status sync timestamp |

#### Table: `social_accounts_oauthcredential`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Credential record identifier |
| `social_account_id`| `BIGINT` | UNIQUE, FK -> `social_accounts_socialaccount.id` | Linked account |
| `access_token` | `TEXT` | NOT NULL | Long-lived OAuth access token |
| `token_type` | `VARCHAR(50)` | DEFAULT 'Bearer' | Token authorization scheme |
| `expires_at` | `TIMESTAMPTZ` | NULLABLE | Exact token expiration timestamp |
| `scope` | `TEXT` | DEFAULT '' | Granted permission strings |

---

### 3.3 Content & Media Assets (`apps/content`)

#### Table: `content_mediafile`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Media asset identifier |
| `organization_id`| `BIGINT` | FK -> `accounts_organization.id`| Owning organization |
| `file` | `VARCHAR(100)` | NOT NULL | Storage path in media directory |
| `filename` | `VARCHAR(255)` | NOT NULL | User or upload filename |
| `file_type` | `VARCHAR(20)` | DEFAULT 'image' (`image`, `video`, `carousel`) | Asset MIME classification |
| `file_size` | `BIGINT` | DEFAULT 0 | File size in bytes |
| `dimensions` | `VARCHAR(50)` | DEFAULT '' | Pixel dimensions (e.g. `1080x1350`) |
| `duration` | `VARCHAR(50)` | DEFAULT '' | Video duration string |
| `tags` | `JSONB` | DEFAULT '[]' | Asset search tags |
| `uploaded_by_id` | `INTEGER` | FK -> `auth_user.id` | Uploader reference |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Upload timestamp |

#### Table: `content_post`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Post identifier |
| `organization_id`| `BIGINT` | FK -> `accounts_organization.id`| Owning organization |
| `author_id` | `INTEGER` | FK -> `auth_user.id` | Author user account |
| `title` | `VARCHAR(255)` | NOT NULL | Internal post title |
| `caption_text` | `TEXT` | NOT NULL | Published social caption |
| `post_type` | `VARCHAR(20)` | DEFAULT 'feed' (`feed`, `reel`, `story`) | Content format |
| `status` | `VARCHAR(20)` | DEFAULT 'draft' (`draft`, `scheduled`, `published`, `failed`) | Publishing lifecycle state |
| `location` | `VARCHAR(255)` | DEFAULT '' | Optional geotag location |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | AUTO_UPDATE | Update timestamp |

---

### 3.4 Scheduling & Dispatch Pipeline (`apps/scheduling`)

#### Table: `scheduling_scheduledpost`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Queue job identifier |
| `social_account_id`| `BIGINT` | FK -> `social_accounts_socialaccount.id` | Destination Meta channel |
| `post_id` | `BIGINT` | FK -> `content_post.id` | Content payload |
| `scheduled_time` | `TIMESTAMPTZ` | NOT NULL | Scheduled publishing time |
| `timezone` | `VARCHAR(50)` | DEFAULT 'UTC' | Target publisher timezone |
| `status` | `VARCHAR(20)` | DEFAULT 'queued' (`queued`, `processing`, `published`, `failed`, `cancelled`) | Task status |
| `celery_task_id`| `VARCHAR(255)` | DEFAULT '' | Active Celery task UUID |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Queue enqueue timestamp |

#### Table: `scheduling_publishinghistory`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | History log identifier |
| `scheduled_post_id`| `BIGINT` | FK -> `scheduling_scheduledpost.id` | Source scheduled post |
| `platform_post_id` | `VARCHAR(255)` | DEFAULT '' | External Meta Graph post ID |
| `status` | `VARCHAR(20)` | NOT NULL | Final dispatch status |
| `error_message` | `TEXT` | DEFAULT '' | Error payload if failed |
| `published_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Exact broadcast timestamp |

---

### 3.5 Analytics & Intelligence (`apps/analytics` & `apps/ai_assistant`)

#### Table: `analytics_postanalytics`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Metric row identifier |
| `post_id` | `BIGINT` | UNIQUE, FK -> `content_post.id` | Associated post |
| `reach` | `INTEGER` | DEFAULT 0 | Total unique audience reach |
| `impressions` | `INTEGER` | DEFAULT 0 | Total view impressions |
| `likes` | `INTEGER` | DEFAULT 0 | Like count |
| `comments` | `INTEGER` | DEFAULT 0 | Comment count |
| `shares` | `INTEGER` | DEFAULT 0 | Outbound shares |
| `saves` | `INTEGER` | DEFAULT 0 | Bookmark saves |
| `video_views` | `INTEGER` | DEFAULT 0 | 3s+ video views |
| `engagement_rate`| `DECIMAL(5,2)` | DEFAULT 0.00 | Calculated engagement percentage |

#### Table: `analytics_accountanalytics`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Account analytics identifier |
| `social_account_id`| `BIGINT` | FK -> `social_accounts_socialaccount.id` | Associated channel |
| `date` | `DATE` | NOT NULL | Measurement date |
| `followers` | `INTEGER` | DEFAULT 0 | Total follower count |
| `net_growth` | `INTEGER` | DEFAULT 0 | Net daily follower delta |
| `reach` | `INTEGER` | DEFAULT 0 | Cumulative reach |
| `profile_views` | `INTEGER` | DEFAULT 0 | Channel profile visits |

---

### 3.6 Community & Inbox (`apps/comments`)

#### Table: `comments_comment`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Inbound comment ID |
| `social_account_id`| `BIGINT` | FK -> `social_accounts_socialaccount.id` | Source Meta account |
| `platform_comment_id` | `VARCHAR(255)` | UNIQUE, NOT NULL | Meta Graph comment ID |
| `post_title` | `VARCHAR(255)` | DEFAULT '' | Source post reference |
| `author_name` | `VARCHAR(255)` | NOT NULL | Commenter username or handle |
| `author_avatar`| `VARCHAR(500)` | DEFAULT '' | Commenter profile avatar URL |
| `content` | `TEXT` | NOT NULL | Raw comment text |
| `sentiment` | `VARCHAR(50)` | DEFAULT 'neutral' (`positive`, `inquiry`, `neutral`, `negative`, `spam`) | Sentiment classification |
| `is_read` | `BOOLEAN` | DEFAULT FALSE | Status flag |
| `is_hidden` | `BOOLEAN` | DEFAULT FALSE | Content moderation flag |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Ingest timestamp |

#### Table: `comments_commentreply`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Reply identifier |
| `comment_id` | `BIGINT` | FK -> `comments_comment.id` | Target comment |
| `author_id` | `INTEGER` | FK -> `auth_user.id` | User author (NULL if automated) |
| `reply_text` | `TEXT` | NOT NULL | Approved reply content |
| `is_ai_generated` | `BOOLEAN` | DEFAULT FALSE | AI drafted flag |
| `is_approved` | `BOOLEAN` | DEFAULT TRUE | Admin approval confirmation |
| `sent_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Meta dispatch timestamp |

---

### 3.7 Automation, Reports & Notifications (`apps/automation`, `apps/reports`, `apps/notifications`)

#### Table: `automation_automationrule`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Rule identifier |
| `organization_id`| `BIGINT` | FK -> `accounts_organization.id`| Owning organization |
| `name` | `VARCHAR(255)` | NOT NULL | Descriptive rule name |
| `category` | `VARCHAR(100)` | DEFAULT 'Growth & Leads' | Operational cluster |
| `trigger_type` | `VARCHAR(100)` | DEFAULT 'keyword_match' | Event trigger type |
| `trigger_keyword` | `VARCHAR(255)` | NOT NULL | Target matching keywords |
| `action_type` | `VARCHAR(100)` | DEFAULT 'auto_reply_dm' | Execution action |
| `action_payload`| `TEXT` | NOT NULL | Response template or payload |
| `is_active` | `BOOLEAN` | DEFAULT TRUE | Active toggle switch |
| `execution_count`| `INTEGER` | DEFAULT 0 | Lifetime triggered count |

#### Table: `reports_report`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Report job identifier |
| `organization_id`| `BIGINT` | FK -> `accounts_organization.id`| Owning organization |
| `generated_by_id`| `INTEGER` | FK -> `auth_user.id` | Requesting user |
| `title` | `VARCHAR(255)` | NOT NULL | Report title |
| `report_type` | `VARCHAR(100)` | DEFAULT 'Executive Summary' | Report classification |
| `date_range_start` | `DATE` | NOT NULL | Window start date |
| `date_range_end` | `DATE` | NOT NULL | Window end date |
| `format` | `VARCHAR(20)` | DEFAULT 'pdf' (`pdf`, `xlsx`) | Document export format |
| `file` | `VARCHAR(100)` | NULLABLE | Path to compiled report file |
| `file_size` | `VARCHAR(50)` | DEFAULT '' | Human-readable file size string |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Compilation timestamp |

#### Table: `notifications_notification`
| Column | Type | Constraints | Description |
|---|---|---|---|
| `id` | `BIGINT` | PRIMARY KEY, AUTO_INCREMENT | Notification identifier |
| `user_id` | `INTEGER` | FK -> `auth_user.id` | Target recipient user |
| `title` | `VARCHAR(255)` | NOT NULL | Notification headline |
| `description` | `TEXT` | NOT NULL | Detailed message body |
| `notification_type` | `VARCHAR(50)` | DEFAULT 'success' (`success`, `warning`, `ai`, `milestone`) | Icon & urgency tier |
| `category` | `VARCHAR(50)` | DEFAULT 'publishing' | Filterable category |
| `action_link` | `VARCHAR(255)` | DEFAULT '' | Navigation shortcut URL |
| `is_read` | `BOOLEAN` | DEFAULT FALSE | Read state flag |
| `created_at` | `TIMESTAMPTZ` | DEFAULT CURRENT_TIMESTAMP | Alert trigger timestamp |

