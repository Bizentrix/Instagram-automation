# SocialSync &mdash; Testing & Quality Assurance Guide

This guide details both the **automated test suite** and the **manual verification procedures** covering all 18 Google Stitch design screens and backend API services.

---

## 1. Automated Verification Suite (`test_workflows.py`)

SocialSync includes a comprehensive end-to-end automated verification script that verifies all 8 mandatory workflows against the PostgreSQL database and Django REST Framework endpoints.

### Running the Suite:
```powershell
.\backend_venv\Scripts\python.exe backend\test_workflows.py
```

### Expected Output:
```text
============================================================
SOCIALSYNC END-TO-END AUTOMATED VERIFICATION SUITE
============================================================

[TEST 1] Register -> Login -> Dashboard Access...
  ✓ PASS: Registered 'creator_20276@lumina.io', logged in, retrieved dashboard KPIs successfully.

[TEST 2] Connect Instagram -> View Social Accounts...
  ✓ PASS: Connected Meta channel, retrieved 5 active accounts.

[TEST 3] Upload Image -> Generate AI Caption -> Save Post...
  ✓ PASS: Media saved, AI caption generated, Post ID #3 saved.

[TEST 4] Select Account -> Schedule Post -> Verify Queued Status...
  ✓ PASS: Post scheduled with Celery background queue. Status='queued'.

[TEST 5] Retrieve Analytics -> View Performance & Best Time...
  ✓ PASS: Analytics retrieved (Best Day: Wednesday).

[TEST 6] Analyse Performance -> Generate AI Insights...
  ✓ PASS: AI Insights generated with 3 momentum highlights and 2 content ideas.

[TEST 7] Retrieve Comments -> Generate Reply -> Approve & Send...
  ✓ PASS: Comment replied & approved. Inbound comment marked as read.

[TEST 8] Generate Performance Report -> Export PDF & Excel...
  ✓ PASS: Generated PDF (3152 bytes) and Excel (5648 bytes) reports.

============================================================
TEST RESULTS: 8 / 8 SUITES PASSED (100.0%)
============================================================
```

---

## 2. Page-by-Page Manual Testing Checklist

| Page # | Page Name | User Actions to Test | Expected Result |
|---|---|---|---|
| **01** | `LoginSignup` | Toggle between "Sign In" and "Create Account", submit credentials. | Successful redirect to `/dashboard`, JWT stored in `localStorage`. |
| **02** | `Dashboard` | Toggle date range (`7d`, `30d`, `90d`), inspect Recharts area graph, click "Create Post". | Area graph updates smoothly, KPI stats display growth percentages. |
| **03** | `SocialAccounts` | Click "Sync Channel" on `@lumina_studio` or "Disconnect". | Loading spinner activates, green sync alert appears, token validity persists. |
| **04** | `ContentLibrary` | Toggle filter pills (`All Media`, `Campaigns`, `Reels`), switch between Grid and List view. | View instantly reformats, storage gauge shows allocated GBs accurately. |
| **05** | `CreatePost` | Edit caption text, toggle platform chips (`IG Feed`, `FB Post`), switch preview mode (`Instagram` / `Facebook`). | Device simulation frame re-renders live mockup matching target platform. |
| **05m**| `CreatePost Mobile` | Narrow browser viewport (< 1024px), toggle `Edit Content` / `Live Preview` tabs. | Clean tab switching without horizontal overflow. |
| **06** | `AiCaptionGenerator` | Enter prompt topic, select "Viral Hook", click "Generate AI Captions", click "Copy". | Gemini engine returns structured hooks with viral scores (e.g. 96); copy toast confirms clipboard action. |
| **07** | `ContentCalendar` | Toggle between Month, Week, and Day views; inspect scheduled post badges. | FullCalendar renders scheduled drops color-coded by channel. |
| **08** | `SchedulePost` | Choose target date, time (`18:00`), and dispatch mode (`Smart Optimal Timing`), click "Confirm & Queue Dispatch". | Success banner confirms Celery queue synchronization, redirects to `/calendar`. |
| **09** | `BestTimeToPost` | Hover over 24x7 activity heatmap tiles, inspect Sunday 7:00 PM sweetspot. | Interactive tooltips show audience concentration percentages. |
| **10** | `PostAnalytics` | Inspect Velocity Trajectory chart, 45-second retention dropoff curve, and post leaderboard. | High-resolution charts illustrate reach velocity and bookmark ratios. |
| **11** | `AccountAnalytics`| View Follower Expansion curve and Demographic Age/Gender bar chart. | Combined follower metric (148,290) and geographic hubs display clearly. |
| **12** | `AiInsights` | Review Positive Momentum vs Bottlenecks cards; inspect AI Content Strategy ideas. | Actionable recommendations highlight reel duration and hashtag clustering. |
| **13** | `CommentsInbox` | Filter by sentiment (`Positive`, `Inquiry`, `Spam`), select thread, type reply and click "Send". | Comment thread updates with user reply, marked as read. |
| **14** | `AiCommentAssistant`| Click "Approve & Send" on suggested AI reply, or click "Edit" to modify phrasing. | Card animates out of approval queue; green notification confirms Meta API dispatch. |
| **15** | `WorkflowAutomation`| Toggle rule switch (e.g. "Viral Keyword DM & Comment Trigger") from ON to OFF. | Rule toggles state, toast confirms pause/activation, execution count persists. |
| **16** | `Reports` | Select date range (`30d`), click "Export PDF" or "Export Excel". | Browser immediately downloads real ReportLab `.pdf` or OpenPyXL `.xlsx` binary file. |
| **17** | `Notifications` | Filter by category (`Publishing`, `Account Alerts`), click "Mark all as read". | Unread badges clear, notification counters update. |
| **18** | `SettingsProfile` | Update Agency Brand Voice textarea, inspect connected Meta App ID and API secret. | Settings save with confirmation notice. |

---

## 3. Regression Prevention Rules
- Always run `backend/test_workflows.py` before deploying any changes.
- Ensure `npm run build` runs with 0 errors in `frontend/`.
- Verify that `ReportLab` and `OpenPyXL` export binary responses with valid HTTP content-disposition headers.

