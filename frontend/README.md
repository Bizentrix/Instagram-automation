# SocialSync — Web app (React)

React 19 + Vite + Tailwind front end for SocialSync. See the main [README](../README.md) for features and setup.

## Commands

```powershell
npm install
npm run dev:https    # https://localhost:5173 (needed for Meta login)
npm run dev          # http://localhost:5173
npm run build        # production build -> dist/ (served by Django/Waitress on :8000)
npm run lint         # oxlint
```

The dev server forwards `/api` and `/media` to the Django backend on `http://127.0.0.1:8000` (`vite.config.js`), so start the backend first.
Set `VITE_API_URL` only if the API lives on a different address.

## Layout

| Folder | Contents |
|---|---|
| `src/App.jsx` | Routes; pages are lazy-loaded |
| `src/pages/` | One folder per screen (create-post, auto-dm, comments, analytics, admin…) |
| `src/components/` | Layout (sidebar), connect modal, composer (post preview, location picker, emoji picker) |
| `src/context/` | `AuthContext` (user, `isAdmin`), `SocialAccountsContext`, `ToastContext` |
| `src/services/` | `api.js` (axios + JWT refresh) and one service per API area |
| `src/config/` | Brand icons, avatars, account labels |

Details: [PROJECT_STRUCTURE.md](../PROJECT_STRUCTURE.md) · [PROJECT_ARCHITECTURE.md](../PROJECT_ARCHITECTURE.md)
