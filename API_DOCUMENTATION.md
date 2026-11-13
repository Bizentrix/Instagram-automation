# SocialSync &mdash; RESTful API Documentation

## 1. API Protocol & Global Standards

All SocialSync APIs adhere to RESTful principles and return JSON payloads (except report binary exports).

- **Base URL:** `http://localhost:8000`
- **Content-Type:** `application/json` (or `multipart/form-data` for media upload)
- **Authentication:** `Authorization: Bearer <access_token>` (SimpleJWT)

---

## 2. Authentication Endpoints (`/api/auth/`)

### 2.1 Register New Account
- **Endpoint:** `POST /api/auth/register/`
- **Request Body:**
```json
{
  "fullName": "Sarah Jenkins",
  "email": "sarah@lumina.io",
  "password": "SecurePassword@123",
  "orgName": "Lumina Creative Studio"
}
```
- **Response (201 Created):**
```json
{
  "user": {
    "id": 1,
    "username": "sarah",
    "email": "sarah@lumina.io",
    "first_name": "Sarah Jenkins",
    "role": "Agency Admin",
    "avatar_url": ""
  },
  "access": "eyJhbGciOi...",
  "refresh": "eyJhbGciOi...",
  "tokens": {
    "access": "eyJhbGciOi...",
    "refresh": "eyJhbGciOi..."
  }
}
```

### 2.2 Login User
- **Endpoint:** `POST /api/auth/login/`
- **Request Body:**
```json
{
  "email": "sarah@lumina.io",
  "password": "SecurePassword@123"
}
```
- **Response (200 OK):**
```json
{
  "user": { ... },
  "access": "eyJhbGciOi...",
  "refresh": "eyJhbGciOi..."
}
```

### 2.3 Refresh JWT Token
- **Endpoint:** `POST /api/auth/token/refresh/`
- **Request Body:**
```json
{
  "refresh": "eyJhbGciOi..."
}
```
- **Response (200 OK):**
```json
{
  "access": "eyJhbGciOi..."
}
```

---

## 3. Social Account Management (`/api/social-accounts/`)

### 3.1 List Connected Accounts
- **Endpoint:** `GET /api/social-accounts/`
- **Response (200 OK):**
```json
[
  {
    "id": 1,
    "platform": "instagram",
    "name": "@lumina_studio",
    "account_type": "Instagram Business",
    "followers_count": 124100,
    "profile_image_url": "https://images.unsplash.com/photo-1534528741775-53994a69daeb?w=150",
    "is_active": true,
    "token_days_left": 42,
    "permissions": ["instagram_basic", "instagram_content_publish", "instagram_manage_comments"]
  }
]
```

### 3.2 Connect New Account (OAuth Callback)
- **Endpoint:** `POST /api/social-accounts/connect/`
- **Request Body:**
```json
{
  "platform": "instagram",
  "name": "@lumina_creators",
  "account_type": "Instagram Creator",
  "followers_count": 24190,
  "profile_image_url": "https://images.unsplash.com/photo-1517841905240-472988babdf9?w=150",
  "permissions": ["instagram_basic", "instagram_content_publish"]
}
```
- **Response (201 Created):** Returns connected `SocialAccount` object.

### 3.3 Synchronize Account Metrics
- **Endpoint:** `POST /api/social-accounts/{id}/sync/`
- **Response (200 OK):**
```json
{
  "success": true,
  "message": "Account @lumina_studio successfully synchronized with Meta Graph API."
}
```

---

## 4. Content Library & Post Creation (`/api/content/`)

### 4.1 List Media Files
- **Endpoint:** `GET /api/content/media/?category=campaign`
- **Response (200 OK):** Array of `MediaFile` objects with URL, dimensions, and type.

### 4.2 Upload Media Asset
- **Endpoint:** `POST /api/content/media/`
- **Content-Type:** `multipart/form-data`
- **Form Data:** `file: <Binary>`, `title: "Autumn Lookbook"`, `category: "campaign"`
- **Response (201 Created):** Created `MediaFile` record.

### 4.3 Create Social Post
- **Endpoint:** `POST /api/content/posts/`
- **Request Body:**
```json
{
  "title": "Autumn Drop BTS Reel",
  "caption_text": "Step into deliberate minimalism with our Autumn capsule drop. Link in bio.",
  "post_type": "reel",
  "status": "draft"
}
```
- **Response (201 Created):** Created `Post` object.

---

## 5. Post Scheduling & Calendar (`/api/scheduling/`)

### 5.1 Enqueue Scheduled Post
- **Endpoint:** `POST /api/scheduling/`
- **Request Body:**
```json
{
  "social_account_id": 1,
  "post_id": 2,
  "scheduled_time": "2026-11-15T18:30:00Z",
  "timezone": "America/New_York"
}
```
- **Response (201 Created):**
```json
{
  "id": 14,
  "status": "queued",
  "scheduled_time": "2026-11-15T18:30:00Z",
  "timezone": "America/New_York"
}
```

### 5.2 FullCalendar Event Feed
- **Endpoint:** `GET /api/scheduling/calendar/?start=2026-11-01&end=2026-11-30`
- **Response (200 OK):**
```json
[
  {
    "id": 14,
    "title": "Autumn Drop BTS Reel",
    "start": "2026-11-15T18:30:00Z",
    "platform": "instagram",
    "status": "queued",
    "color": "#635beb"
  }
]
```

---

## 6. AI Intelligence Suite (`/api/ai/`)

### 6.1 Generate AI Captions
- **Endpoint:** `POST /api/ai/caption/`
- **Request Body:**
```json
{
  "topic": "Minimalist luxury tailoring for autumn",
  "tone": "Viral Hook",
  "platform": "Instagram Reel"
}
```
- **Response (200 OK):**
```json
{
  "caption": "Most fashion brands overcomplicate layering. Here is how deliberate minimalism cuts through the noise.",
  "hashtags": ["#MinimalistStyle", "#LuminaStudio", "#EditorialDrop"],
  "variations": [
    {
      "id": 1,
      "tone": "Viral Hook",
      "score": 96,
      "caption": "...",
      "hashtags": ["..."]
    }
  ]
}
```

### 6.2 Generate AI Comment Reply
- **Endpoint:** `POST /api/ai/reply/`
- **Request Body:**
```json
{
  "comment": "Where can we find the studio lighting setup details?",
  "sentiment": "inquiry"
}
```
- **Response (200 OK):**
```json
{
  "suggested_reply": "Hey! We broke down the exact 3-point aperture setup in our latest guide. Dropping the breakdown link in your DM right now! ✨"
}
```

### 6.3 AI Algorithmic Insights
- **Endpoint:** `GET /api/ai/insights/`
- **Response (200 OK):** High-density performance diagnosis with positive momentum, bottlenecks, content ideas, and recommended schedules.

---

## 7. Community Comments & Inbox (`/api/comments/`)

### 7.1 Unified Inbox Feed
- **Endpoint:** `GET /api/comments/?sentiment=all`
- **Response (200 OK):** Filtered list of inbound comments with author metadata, avatars, post thumbnails, and conversation threads.

### 7.2 Submit Reply
- **Endpoint:** `POST /api/comments/{id}/reply/`
- **Request Body:**
```json
{
  "reply_text": "Thank you! Our guide is available directly in our bio link."
}
```
- **Response (201 Created):** Creates `CommentReply` record and updates parent comment `is_read = true`.

---

## 8. Workflow Automation Rules (`/api/automation/`)

### 8.1 List Rules
- **Endpoint:** `GET /api/automation/rules/?category=All%20Triggers`
- **Response (200 OK):** Array of active and paused rules.

### 8.2 Toggle Rule Active State
- **Endpoint:** `POST /api/automation/rules/{id}/toggle/`
- **Response (200 OK):**
```json
{
  "id": 1,
  "name": "Viral Keyword DM & Comment Trigger",
  "is_active": false,
  "message": "Rule 'Viral Keyword DM & Comment Trigger' is now paused."
}
```

---

## 9. Performance Reports & Exports (`/api/reports/`)

### 9.1 List Archived Reports
- **Endpoint:** `GET /api/reports/`
- **Response (200 OK):** Historical reports with file sizes, types, and timestamps.

### 9.2 Direct Document Download (Binary Stream)
- **Endpoint:** `GET /api/reports/export/?format=pdf&title=Monthly%20Audit`
- **Query Parameters:**
  - `format`: `pdf` or `xlsx`
  - `title`: Report title string
  - `date_range_start`: `YYYY-MM-DD`
  - `date_range_end`: `YYYY-MM-DD`
- **Response Headers:**
  - `Content-Type: application/pdf` (or `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`)
  - `Content-Disposition: attachment; filename="socialsync_report_....pdf"`

---

## 10. Notifications Stream (`/api/notifications/`)

### 10.1 List Notifications
- **Endpoint:** `GET /api/notifications/?category=All%20Alerts`
- **Response (200 OK):**
```json
{
  "unread_count": 2,
  "results": [
    {
      "id": 1,
      "title": "Carousel Published Successfully",
      "description": "Autumn Fashion Campaign Cover deployed across Instagram Feed & Facebook Page.",
      "notification_type": "success",
      "category": "publishing",
      "is_read": false
    }
  ]
}
```

### 10.2 Mark All As Read
- **Endpoint:** `POST /api/notifications/mark-all-read/`
- **Response (200 OK):**
```json
{
  "success": true,
  "message": "All notifications marked as read"
}
```

