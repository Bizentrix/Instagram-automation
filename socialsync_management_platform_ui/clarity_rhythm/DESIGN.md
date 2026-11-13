---
name: Clarity & Rhythm
colors:
  surface: '#fbf8ff'
  surface-dim: '#d9d8f3'
  surface-bright: '#fbf8ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f5f2ff'
  surface-container: '#eeecff'
  surface-container-high: '#e7e6ff'
  surface-container-highest: '#e1e0fb'
  on-surface: '#191a2d'
  on-surface-variant: '#464554'
  inverse-surface: '#2e2f43'
  inverse-on-surface: '#f1efff'
  outline: '#777586'
  outline-variant: '#c7c4d7'
  surface-tint: '#5147d8'
  primary: '#4a3fd1'
  on-primary: '#ffffff'
  primary-container: '#635beb'
  on-primary-container: '#f7f3ff'
  inverse-primary: '#c3c0ff'
  secondary: '#5c4bc3'
  on-secondary: '#ffffff'
  secondary-container: '#9485ff'
  on-secondary-container: '#2a0992'
  tertiary: '#006440'
  on-tertiary: '#ffffff'
  tertiary-container: '#008052'
  on-tertiary-container: '#d2ffe2'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#e3dfff'
  primary-fixed-dim: '#c3c0ff'
  on-primary-fixed: '#100069'
  on-primary-fixed-variant: '#3829c0'
  secondary-fixed: '#e5deff'
  secondary-fixed-dim: '#c7bfff'
  on-secondary-fixed: '#180065'
  on-secondary-fixed-variant: '#4330aa'
  tertiary-fixed: '#86f9bc'
  tertiary-fixed-dim: '#69dca1'
  on-tertiary-fixed: '#002112'
  on-tertiary-fixed-variant: '#005233'
  background: '#fbf8ff'
  on-background: '#191a2d'
  surface-variant: '#e1e0fb'
typography:
  display-hero:
    fontFamily: Inter
    fontSize: 40px
    fontWeight: '600'
    lineHeight: 48px
    letterSpacing: -0.03em
  display-hero-mobile:
    fontFamily: Inter
    fontSize: 30px
    fontWeight: '600'
    lineHeight: 36px
    letterSpacing: -0.025em
  headline-xl:
    fontFamily: Inter
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 34px
    letterSpacing: -0.02em
  headline-lg:
    fontFamily: Inter
    fontSize: 22px
    fontWeight: '600'
    lineHeight: 28px
    letterSpacing: -0.015em
  headline-md:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 24px
    letterSpacing: -0.01em
  body-lg:
    fontFamily: Inter
    fontSize: 16px
    fontWeight: '400'
    lineHeight: 24px
    letterSpacing: -0.005em
  body-md:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '400'
    lineHeight: 20px
    letterSpacing: 0em
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: 0em
  label-md:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 18px
    letterSpacing: 0.005em
  label-sm:
    fontFamily: Inter
    fontSize: 11px
    fontWeight: '600'
    lineHeight: 14px
    letterSpacing: 0.03em
  caption:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '400'
    lineHeight: 16px
    letterSpacing: 0em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  gutter: 1.25rem
  gutter-desktop: 1.5rem
  margin: 1rem
  margin-tablet: 1.5rem
  margin-desktop: 2.5rem
  space-2xs: 0.25rem
  space-xs: 0.375rem
  space-sm: 0.5rem
  space-md: 0.75rem
  space-base: 1rem
  space-lg: 1.25rem
  space-xl: 1.5rem
  space-2xl: 2rem
  space-3xl: 3rem
---

## Brand & Style

The design system is engineered for social media managers, growth agencies, and digital operators managing high-throughput content across Instagram and Facebook. It marries the precision utility of modern developer tooling with the warm, approachable ergonomics of collaborative workspace software.

### Visual Style
- **Aesthetic Movement:** Modern Clean SaaS with hyper-refined tactile feedback.
- **Atmosphere:** Focused, airy, structured, and calm. Clutter is aggressively eliminated through strict hierarchy and intentional negative space.
- **Personality:** Decisive, dependable, fluid, and polite. Complex scheduling matrices and multi-account analytics feel weightless and manageable.
- **Motion & Micro-interactions:** Swift transitions (120ms to 200ms cubic-bezier), gentle hover elevations, and crisp boundary highlights evoke confidence and operational velocity.

## Colors

The palette uses high-chroma violet accents anchored by an ultra-clean neutral scale and structural off-white foundations.

### Palette Architecture
- **Primary (`#635BEB`):** Drives key calls to action, active campaign indicators, and high-priority states.
- **Secondary (`#8B7CF6`):** Used for supporting visual tags, selected navigation items, and focus glow accents.
- **Success / Functional Affirmative (`#22A06B`):** Published status, live connections, and positive metric deltas.
- **Warning / Functional Caution (`#F5A623`):** Approaching limits, token expirations, and scheduled review alerts.
- **Error / Functional Critical (`#E5484D`):** Failed publishing triggers, disconnected channels, and destructive confirmations.
- **Canvas Base:** `#F7F8FC` provides a soft, non-fatiguing backdrop.
- **Surface & Cards:** `#FFFFFF` creates crisp figure-ground separation against the base canvas.
- **Borders & Dividers:** `#E9EAF0` maintains structure without visual noise.
- **Primary Text:** `#25263A` delivers sharp legibility while avoiding the harshness of pure black.
- **Muted Text:** `#85879A` delivers balanced secondary context, metadata, and timestamps.

## Typography

Inter handles all typographic needs across data grids, compose editors, calendar timelines, and high-level analytics. Tight optical letter spacing is enforced on headings to ensure an uncluttered appearance, while small labels use slightly open tracking for clear scanability.

### Rules of Application
- Reserve `display-hero` strictly for marketing surfaces, high-level dashboards, and empty-state orientations.
- Use `headline-lg` and `headline-md` for panel titles, modal headers, and calendar week groupings.
- Default to `body-md` for standard table rows, post preview captions, and message streams.
- Set uppercase styling on `label-sm` when designating feed channels (e.g., `INSTAGRAM REEL`, `FACEBOOK PAGE`).

## Layout & Spacing

The layout is built on a 4px/8px modular scale within a flexible 12-column grid. It supports asymmetric split views, such as an interactive social feed preview next to an inline schedule planner.

### Breakpoints & Structure
- **Mobile (< 768px):** 4-column flow. Content margins are fixed at `1rem`. Secondary rails and analytics sidebars fold into tab bar surfaces or sliding sheets.
- **Tablet (768px – 1024px):** 8-column layout. Margin increases to `1.5rem`. Side navigation collapses into an icon-only docking strip.
- **Desktop (1024px+):** 12-column workspace layout with maximum canvas container widths capped at `1440px`. Margin widens to `2.5rem` with a fixed `1.5rem` gutter.

### Rhythm & Alignment
- Post composer and multi-account timelines maintain `1.5rem` internal card padding to preserve breathing room.
- Control groupings, button clusters, and filter segments maintain a tight `0.5rem` (`space-sm`) gap to keep functional actions related.

## Elevation & Depth

Depth is established through soft, diffused ambient light and thin bounding lines, avoiding heavy drop shadows.

### Elevation Hierarchy
- **Level 0 (Flat Canvas):** `#F7F8FC`. Clean foundation plane.
- **Level 1 (Card & Content Surface):** `#FFFFFF` paired with a 1px border (`#E9EAF0`) and a subtle ambient shadow: `0 1px 3px rgba(37, 38, 58, 0.03), 0 4px 12px rgba(37, 38, 58, 0.02)`.
- **Level 2 (Hovered Surface / Dropdown Menu):** `#FFFFFF` with border (`#E9EAF0`) and expanded shadow: `0 4px 6px -1px rgba(37, 38, 58, 0.05), 0 10px 24px -3px rgba(37, 38, 58, 0.04)`.
- **Level 3 (Modals / Post Schedulers / Flyouts):** `#FFFFFF` with a focused elevation profile: `0 12px 32px -4px rgba(37, 38, 58, 0.08), 0 4px 12px -2px rgba(37, 38, 58, 0.03)`. Backdrops use `rgba(37, 38, 58, 0.25)` accompanied by a `4px` blur filter.

### Outlines
- All interactive elevations feature a 1px border (`#E9EAF0`) that shifts to `#8B7CF6` at 35% opacity when focused.

## Shapes

The design uses generous, smooth radii to soften dense enterprise layouts and create a modern, welcoming feel.

### Geometric Rules
- **Standard Controls & Small Badges (`rounded-md`):** `0.5rem` (8px) for buttons, text inputs, segmented pills, and status tags.
- **Cards & Primary Modules (`rounded-xl`):** `1rem` (16px) for social feed post wrappers, calendar date cells, and analytics widgets.
- **Major Panes & Floating Panels (`rounded-2xl`):** `1.5rem` (24px) for global composer modals, preview stage wrappers, and account switchers.
- **Circular Utilities (`rounded-full`):** Avatars, social platform channel emblems, and icon-only floating action triggers.

## Components

### Buttons
- **Primary:** Solid `#635BEB` fill, text `#FFFFFF`, font weight 500, `rounded-md`, 1px border of `rgba(255, 255, 255, 0.1)`. Subtle top highlight; shifts to `#544CD0` on hover.
- **Secondary:** Surface `#FFFFFF`, border 1px `#E9EAF0`, text `#25263A`. On hover, background shifts to `#F7F8FC` with border `#DADBEC`.
- **Ghost/Tertiary:** No fill or border, text `#85879A`. Background becomes `rgba(99, 91, 235, 0.06)` with text `#635BEB` on hover.
- **Destructive:** Solid or outlined with `#E5484D`. Used exclusively for account disconnections and post deletion confirmations.

### Chips & Status Tags
- Height: 24px to 28px. Font size: 11px to 13px, weight 500. Radius: `0.5rem` or full pill.
- **Instagram Badge:** Soft background `#FDF2F8`, text `#C026D3`, subtle border `rgba(192, 38, 211, 0.15)`.
- **Facebook Badge:** Soft background `#EFF6FF`, text `#1D4ED8`, subtle border `rgba(29, 78, 216, 0.15)`.
- **Scheduled Status:** Soft background `rgba(99, 91, 235, 0.08)`, text `#635BEB`.

### Form Fields & Inputs
- Height: 40px for standard inputs; text areas allow free vertical expansion.
- Surface `#FFFFFF`, border 1px `#E9EAF0`, text `#25263A`, placeholder text `#85879A`.
- Active focus state: border shifts to `#635BEB`, accompanied by an outer halo of `0 0 0 3px rgba(99, 91, 235, 0.15)`.

### Cards & Feed Tiles
- Structural white `#FFFFFF` surface with 1px border `#E9EAF0` and `rounded-xl` corners.
- Internal padding matches `1.25rem` to `1.5rem`.
- In interactive calendar views, feed cards display an author avatar, network badge icon, publication time stamp, and thumbnail preview.

### Checkboxes & Radios
- Size: 18px × 18px. Radius: 4px for checkboxes, circular for radios.
- Unchecked: `#FFFFFF` fill, 1.5px border `#E9EAF0`. Hover shifts border to `#8B7CF6`.
- Checked: `#635BEB` fill with an inset `#FFFFFF` checkmark icon or radio dot.

### Specialized Suite Components
- **Media Schedule Slot:** A dashed border container (`#E9EAF0`) set against `#F7F8FC`. Expands to solid `#FFFFFF` with primary glow on drag-and-drop hover.
- **Simulated Device Frame:** A minimalist preview card designed for Instagram Feed/Reels and Facebook Pages. It features a muted system bar, exact typography matching mobile environments, and real-time caption rendering.