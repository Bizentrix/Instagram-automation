# SocialSync &mdash; AI-Powered Social Media Management Platform

[![Stack](https://img.shields.io/badge/Stack-React%20%7C%20Django%20%7C%20PostgreSQL%20%7C%20Celery-blue)](#technology-stack)
[![Design](https://img.shields.io/badge/UI-Google%20Stitch%2019%20Screens-purple)](#original-design-fidelity)
[![Status](https://img.shields.io/badge/Verification-100%25%20Passing-success)](#automated-testing)

SocialSync is an enterprise-grade, full-stack social media orchestration and intelligence platform built to convert 19 pixel-perfect Google Stitch design screens into a production-ready, automated web application. 

It powers automated publishing, multi-account Meta Graph API integration (Instagram & Facebook), AI-generated captions and comment replies with Google Gemini API, interactive scheduling with Celery background task queues, real-time analytics, and automated PDF & Excel executive report exports.

---

## Table of Contents
- [Executive Overview](#executive-overview)
- [Strict Technology Stack](#strict-technology-stack)
- [Stitch Design Fidelity & Screen Inventory](#stitch-design-fidelity--screen-inventory)
- [Core Feature Modules](#core-feature-modules)
- [Quick Start](#quick-start)
- [Documentation Index](#documentation-index)

---

## Executive Overview
Modern social marketing agencies handle dozens of client brands across multi-region timezones. SocialSync provides a centralized, unified command center that eliminates manual friction:
- **Unified Meta Channel Control:** Connect multiple Instagram Creator/Business accounts and Facebook Pages with OAuth tokens.
- **AI Caption & Reply Engine:** Generate high-converting hooks, audience-specific tones, viral scoring, and contextual comment replies using Google Gemini API.
- **Visual Drag-and-Drop Calendar:** Manage publication schedules using FullCalendar with interactive day/week/month views.
- **Audience Heatmaps & Algorithmic Timing:** 24x7 audience activity analysis to automatically predict the optimal posting time slot.
- **Automated Workflow Rules:** Trigger keyword-matched DMs and auto-moderation links to safeguard brand reputation.
- **Executive Performance Exports:** Instant ReportLab PDF documents and OpenPyXL Excel spreadsheets.

---

## Strict Technology Stack

| Layer | Approved Technology | Purpose & Implementation |
|---|---|---|
| **Frontend Framework** | React.js (JavaScript, Vite) | Component-driven SPA, fast HMR bundling |
| **Routing** | React Router DOM v7 | Declarative nested routing with authentication guards |
| **Styling & Tokens** | Tailwind CSS + Google Stitch Tokens | Pixel-perfect implementation of `Clarity & Rhythm` design system |
| **Data Fetching** | Axios Client with Interceptors | Automatic JWT Bearer authorization and token refresh |
| **Visual Charts** | Recharts | Smooth area charts, retention dropoffs, and demographic bars |
| **Interactive Calendar**| FullCalendar | DayGrid, TimeGrid, and interactive drag-and-drop scheduling |
| **Backend Framework** | Python 3.12, Django 6.0 | Modular architecture with 10 decoupled business apps |
| **API Architecture** | Django REST Framework | RESTful endpoints, serializers, permissions, and validations |
| **Relational Database** | PostgreSQL 18 | `socialsync_db` with foreign keys, indexes, and organizations |
| **AI Intelligence** | Google Gemini API (`google-genai`) | Free-tier multimodal content generation & sentiment parsing |
| **Task Queue & Worker** | Celery + Redis | Idempotent background task execution and timed dispatch |
| **Reporting Engine** | ReportLab + OpenPyXL | Automated PDF generation and multi-tab Excel workbooks |

---

## Stitch Design Fidelity & Screen Inventory

All 19 screens designed in Google Stitch are implemented 1:1 without alteration of layout, typography, or styling:

| Screen Number | Design Screen Reference | React Route | Description |
|---|---|---|---|
| **Page 01** | `page_01_login_signup` | `/login` | Dual-mode login & signup with auth state management |
| **Page 02** | `page_02_dashboard` | `/dashboard` | High-level KPI metrics, audience charts, and live queue |
| **Page 03** | `page_03_social_accounts`| `/social-accounts` | Meta OAuth connection cards, token expiry warnings |
| **Page 04** | `page_04_content_library` | `/content-library` | Asset storage gauge, drag-and-drop uploader, grid/list view |
| **Page 05** | `page_05_create_post` | `/create-post` | Multi-platform composer with device simulation preview |
| **Page 05m**| `page_05_mobile_create` | `/create-post` | Responsive mobile composition layout with toggle frames |
| **Page 06** | `page_06_ai_caption_generator` | `/ai-caption` | Tone presets, viral score prediction, Gemini captioning |
| **Page 07** | `page_07_content_calendar` | `/calendar` | Interactive FullCalendar view with drag-drop reschedule |
| **Page 08** | `page_08_schedule_post` | `/schedule-post` | Dispatch modes, timezone selectors, and Celery scheduling |
| **Page 09** | `page_09_best_time_to_post` | `/best-time-to-post`| 24x7 audience activity heatmap and sweetspot detection |
| **Page 10** | `page_10_post_analytics` | `/post-analytics` | Velocity trajectories, retention dropoff curve, leaderboard |
| **Page 11** | `page_11_account_analytics`| `/account-analytics`| Follower growth, demographic breakdowns, top metro hubs |
| **Page 12** | `page_12_ai_insights` | `/ai-insights` | Positive momentum vs bottlenecks, AI content strategy |
| **Page 13** | `page_13_comments_and_inbox`| `/comments` | 3-column unified inbox, sentiment filtering, reply composer|
| **Page 14** | `page_14_ai_comment_assistant`| `/ai-comment-assistant`| AI suggested reply approval queue with brand tone matching |
| **Page 15** | `page_15_automation` | `/automation` | Rule-based trigger actions, keyword DM triggers, link shields |
| **Page 16** | `page_16_reports` | `/reports` | Custom report builder, ReportLab PDF and OpenPyXL Excel |
| **Page 17** | `page_17_notifications` | `/notifications` | Live system alerts, publishing confirmations, token health |
| **Page 18** | `page_18_settings_and_profile`| `/settings` | Workspace teams, brand voice AI prompts, Meta credentials |

---

## Core Feature Modules
1. **Authentication & Multi-Tenancy:** JWT authentication, user profile management, organization-scoped permissions.
2. **Social Channels (Meta Graph API):** Connect and synchronize Facebook Pages and Instagram Professional accounts.
3. **Content Engine & Composer:** Upload media assets, manage media library, and preview posts in real-time.
4. **AI Social Suite (Gemini API):** Intelligent caption generation with customizable tones (Viral, Educational, Minimalist), hashtag clustering, and contextual reply drafting.
5. **Background Scheduling:** Distributed scheduling with Celery and Redis to dispatch posts accurately at specific dates, times, and timezones.
6. **Unified Customer Inbox:** Real-time sentiment tagging (Positive, Inquiry, Spam, Neutral) with 1-click approvals for AI suggested replies.
7. **Documented Verification:** 100% automated test suite passing all 8 core workflows.

---

## Quick Start

### 1. Backend Setup
```powershell
# Activate Python virtual environment
.\backend_venv\Scripts\Activate.ps1

# Run database migrations
python backend\manage.py migrate

# Seed database with sample agency records
python backend\seed_data.py

# Launch Django development server
python backend\manage.py runserver 8000
```

### 2. Frontend Setup
```powershell
cd frontend
npm install
npm run dev
```
Open [http://localhost:5173](http://localhost:5173) in your browser.

---

## Documentation Index
Comprehensive project architecture and implementation guides:
- [PROJECT_ARCHITECTURE.md](file:///c:/Users/Vennila/Desktop/pages/PROJECT_ARCHITECTURE.md) &mdash; Detailed system design & architectural patterns
- [DATABASE_SCHEMA.md](file:///c:/Users/Vennila/Desktop/pages/DATABASE_SCHEMA.md) &mdash; Relational PostgreSQL schema, indexes & ERD
- [API_DOCUMENTATION.md](file:///c:/Users/Vennila/Desktop/pages/API_DOCUMENTATION.md) &mdash; Complete RESTful API endpoints and contracts
- [INSTALLATION_GUIDE.md](file:///c:/Users/Vennila/Desktop/pages/INSTALLATION_GUIDE.md) &mdash; Step-by-step installation instructions
- [ENVIRONMENT_SETUP.md](file:///c:/Users/Vennila/Desktop/pages/ENVIRONMENT_SETUP.md) &mdash; Database, Redis, Celery & Gemini configuration
- [TESTING_GUIDE.md](file:///c:/Users/Vennila/Desktop/pages/TESTING_GUIDE.md) &mdash; Verification suite execution and test cases

---
*Developed with strict adherence to Google Stitch visual specifications and clean enterprise architecture.*

#   i n s t a g r a m  
 #   i n s t a g r a m  
 