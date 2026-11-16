import React, { Suspense, useState, useEffect, useRef } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import ErrorBoundary from '../common/ErrorBoundary';
import Sidebar from './Sidebar';

export default function AppLayout() {
  const location = useLocation();
  const mainScrollRef = useRef(null);
  const [sidebarOpen, setSidebarOpen] = useState(() => {
    try {
      const saved = localStorage.getItem('socialsync_sidebar_open');
      if (saved !== null) return saved === 'true';
      return typeof window !== 'undefined' ? window.innerWidth >= 1024 : true;
    } catch {
      return true;
    }
  });

  const handleToggleSidebar = () => {
    setSidebarOpen((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('socialsync_sidebar_open', String(next));
      } catch {}
      return next;
    });
  };

  // Keyboard shortcut: Ctrl+B or Cmd+B to toggle sidebar
  useEffect(() => {
    const handleKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault();
        handleToggleSidebar();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Clean, instant scroll reset on route or tab change so no page opens at previous offset
  useEffect(() => {
    if (mainScrollRef.current) {
      try {
        mainScrollRef.current.scrollTo({ top: 0, left: 0, behavior: 'instant' });
      } catch {
        mainScrollRef.current.scrollTop = 0;
      }
    }
  }, [location.pathname, location.search]);

  return (
    <div className="h-[100dvh] w-full bg-background text-on-surface flex overflow-hidden font-body-md antialiased">
      {/* Mobile Backdrop */}
      {sidebarOpen && (
        <div
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 bg-black/40 backdrop-blur-xs z-40 lg:hidden"
        />
      )}

      {/* Sidebar Navigation */}
      <Sidebar isOpen={sidebarOpen} onToggle={handleToggleSidebar} />

      {/* Mobile Reopen Button (Only shown on small screens when drawer is closed) */}
      {!sidebarOpen && (
        <button
          type="button"
          onClick={handleToggleSidebar}
          title="Open Sidebar (Ctrl+B)"
          aria-label="Open Sidebar"
          className="fixed bottom-4 left-4 z-50 lg:hidden w-9 h-9 rounded-xl bg-surface-container-lowest border border-outline-variant/45 shadow-md text-on-surface-variant hover:text-primary hover:border-primary/40 flex items-center justify-center transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined text-[19px]">dock_to_left</span>
        </button>
      )}

      {/* Main Content Area (Detached offset matching 300px/76px floating sidebar + 12px gutter) */}
      <div
        className={`h-full flex-1 min-w-0 flex flex-col overflow-hidden transition-[padding] duration-200 ease-in-out ${
          sidebarOpen ? 'pl-0 lg:pl-[312px]' : 'pl-0 lg:pl-[88px]'
        }`}
      >
        <main
          ref={mainScrollRef}
          id="main-scroll-container"
          tabIndex={-1}
          className="flex-1 h-full min-h-0 w-full overflow-y-auto overflow-x-hidden overscroll-contain app-main-scroll p-4 sm:p-6 lg:p-8 outline-none"
        >
          <ErrorBoundary key={location.pathname}>
            <Suspense
              fallback={
                <div className="h-full w-full flex items-center justify-center py-24">
                  <div className="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin" />
                </div>
              }
            >
              <Outlet />
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>
    </div>
  );
}

