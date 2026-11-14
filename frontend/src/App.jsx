import React from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import { SocialAccountsProvider } from './context/SocialAccountsContext';

// Layout
import AppLayout from './components/layout/AppLayout';

// Pages
import LoginSignup from './pages/authentication/LoginSignup';
import Dashboard from './pages/dashboard/Dashboard';
import SocialAccounts from './pages/social-accounts/SocialAccounts';
import AccountDetail from './pages/social-accounts/AccountDetail';
import AutoDmList from './pages/auto-dm/AutoDmList';
import AutoDmBuilder from './pages/auto-dm/AutoDmBuilder';
import ContentLibrary from './pages/content-library/ContentLibrary';
import CreatePost from './pages/create-post/CreatePost';
import AiCaptionGenerator from './pages/ai-caption/AiCaptionGenerator';
import ContentCalendar from './pages/calendar/ContentCalendar';
import SchedulePost from './pages/scheduling/SchedulePost';
import AccountAnalytics from './pages/analytics/AccountAnalytics';
import CommentsInbox from './pages/comments/CommentsInbox';
import Notifications from './pages/notifications/Notifications';
import SettingsProfile from './pages/settings/SettingsProfile';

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
            <Route path="/signup" element={<LoginSignup />} />

            {/* Authenticated Application Shell protected by Route Guard */}
            <Route element={<ProtectedRoute />}>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/social-accounts" element={<SocialAccounts />} />
              <Route path="/accounts/:id" element={<AccountDetail />} />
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
              <Route path="/ai-insights" element={<Navigate to="/account-analytics?tab=ai" replace />} />
              <Route path="/comments-inbox" element={<CommentsInbox />} />
              <Route path="/ai-comment-assistant" element={<Navigate to="/comments-inbox?tab=ai-assistant" replace />} />
              <Route path="/automation" element={<Navigate to="/comments-inbox?tab=automation" replace />} />
              <Route path="/reports" element={<Navigate to="/account-analytics?tab=reports" replace />} />
              <Route path="/notifications" element={<Notifications />} />
              <Route path="/settings-profile" element={<SettingsProfile />} />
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
