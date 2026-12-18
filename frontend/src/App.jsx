import React, { lazy } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { SocialAccountsProvider } from './context/SocialAccountsContext';

// Layout
import AppLayout from './components/layout/AppLayout';

// Public pages load immediately; app pages load on first visit (smaller first download)
import LoginSignup from './pages/authentication/LoginSignup';
import ResetPassword from './pages/authentication/ResetPassword';
const Dashboard = lazy(() => import('./pages/dashboard/Dashboard'));
const SocialAccounts = lazy(() => import('./pages/social-accounts/SocialAccounts'));
const AccountDetail = lazy(() => import('./pages/social-accounts/AccountDetail'));
const AutoDmList = lazy(() => import('./pages/auto-dm/AutoDmList'));
const AutoDmBuilder = lazy(() => import('./pages/auto-dm/AutoDmBuilder'));
const ContentLibrary = lazy(() => import('./pages/content-library/ContentLibrary'));
const CreatePost = lazy(() => import('./pages/create-post/CreatePost'));
const AiImageStudio = lazy(() => import('./pages/ai-images/AiImageStudio'));
const ContentFactory = lazy(() => import('./pages/factory/ContentFactory'));
const ApprovalsQueue = lazy(() => import('./pages/approvals/ApprovalsQueue'));
const AiCaptionGenerator = lazy(() => import('./pages/ai-caption/AiCaptionGenerator'));
const ContentCalendar = lazy(() => import('./pages/calendar/ContentCalendar'));
const SchedulePost = lazy(() => import('./pages/scheduling/SchedulePost'));
const AccountAnalytics = lazy(() => import('./pages/analytics/AccountAnalytics'));
const CommentsInbox = lazy(() => import('./pages/comments/CommentsInbox'));
const Notifications = lazy(() => import('./pages/notifications/Notifications'));
const SettingsProfile = lazy(() => import('./pages/settings/SettingsProfile'));
const AdminUsers = lazy(() => import('./pages/admin/AdminUsers'));

// Protected Route Guard
function ProtectedRoute() {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="h-full w-full flex items-center justify-center bg-background text-on-surface">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-3 border-primary border-t-transparent rounded-full animate-spin"></div>
          <span className="font-label-md text-label-md text-on-surface-variant font-medium">Authenticating...</span>
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  return <AppLayout />;
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <SocialAccountsProvider>
          <BrowserRouter>
          <Routes>
            {/* Public Auth Routes */}
            <Route path="/login" element={<LoginSignup />} />
            <Route path="/signup" element={<Navigate to="/login" replace />} />
            <Route path="/reset-password" element={<ResetPassword />} />

            {/* Authenticated Application Shell protected by Route Guard */}
            <Route element={<ProtectedRoute />}>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/social-accounts" element={<SocialAccounts />} />
              <Route path="/accounts/:id" element={<AccountDetail />} />
              <Route path="/ai-images" element={<AiImageStudio />} />
              <Route path="/factory" element={<ContentFactory />} />
              <Route path="/approvals" element={<ApprovalsQueue />} />
              <Route path="/auto-dm" element={<AutoDmList />} />
              <Route path="/auto-dm/new" element={<AutoDmBuilder />} />
              <Route path="/auto-dm/:id" element={<AutoDmBuilder />} />
              <Route path="/content-library" element={<ContentLibrary />} />
              <Route path="/create-post" element={<CreatePost />} />
              <Route path="/ai-caption-generator" element={<AiCaptionGenerator />} />
              <Route path="/calendar" element={<ContentCalendar />} />
              <Route path="/schedule-post" element={<SchedulePost />} />
              <Route path="/best-time-to-post" element={<Navigate to="/account-analytics?tab=best-time" replace />} />
              <Route path="/post-analytics" element={<Navigate to="/account-analytics?tab=posts" replace />} />
              <Route path="/account-analytics" element={<AccountAnalytics />} />
              <Route path="/ai-insights" element={<Navigate to="/account-analytics" replace />} />
              <Route path="/comments-inbox" element={<CommentsInbox />} />
              <Route path="/ai-comment-assistant" element={<Navigate to="/comments-inbox" replace />} />
              <Route path="/automation" element={<Navigate to="/auto-dm" replace />} />
              <Route path="/reports" element={<Navigate to="/account-analytics?tab=reports" replace />} />
              <Route path="/notifications" element={<Notifications />} />
              <Route path="/settings-profile" element={<SettingsProfile />} />
              <Route path="/users" element={<Navigate to="/manage-users" replace />} />
              <Route path="/manage-users" element={<AdminUsers />} />
            </Route>

            {/* Fallback */}
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </BrowserRouter>
        </SocialAccountsProvider>
      </ToastProvider>
    </AuthProvider>
  );
}
