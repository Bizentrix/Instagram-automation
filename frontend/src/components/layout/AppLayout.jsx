import React, { Suspense, useState, useEffect, useRef } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import logo from '../../assets/logo.png';
import ErrorBoundary from '../common/ErrorBoundary';
import Sidebar from './Sidebar';

export default function AppLayout() {
  const location = useLocation();
  const mainScrollRef = useRef(null);
  const [sidebarOpen, setSidebarOpen] = useState(() => {
    try {
      // Phones / tablets: the menu is a drawer and always starts closed
      if (typeof window !== 'undefined' && window.innerWidth < 1024) return false;
      const saved = localStorage.getItem('socialsync_sidebar_open');
      if (saved !== null) return saved === 'true';
      return true;
    } catch {
      return true;
    }
  });

  const isSmall = () => typeof window !== 'undefined' && window.innerWidth < 1024;

  const handleToggleSidebar = () => {
    setSidebarOpen((prev) => {
      const next = !prev;
      if (!isSmall()) {
        try {
          localStorage.setItem('socialsync_sidebar_open', String(next));
        } catch {}
      }
      return next;
    });
  };

  // On phones/tablets close the drawer after choosing a page
  useEffect(() => {
    if (isSmall()) setSidebarOpen(false);
  }, [location.pathname, location.search]);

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


      {/* Main Content Area (Detached offset matching 300px/76px floating sidebar + 12px gutter) */}
      <div
        className={`h-full flex-1 min-w-0 flex flex-col overflow-hidden transition-[padding] duration-200 ease-in-out ${
          sidebarOpen ? 'pl-0 lg:pl-[312px]' : 'pl-0 lg:pl-[88px]'
        }`}
      >
        {/* Mobile / tablet top bar with the menu button */}
        <header className="lg:hidden flex-shrink-0 h-14 px-3 flex items-center justify-between gap-2 bg-surface-container-lowest/95 backdrop-blur border-b border-outline-variant/30 z-30">
          <button
            type="button"
            onClick={handleToggleSidebar}
            aria-label="Open menu"
            className="w-10 h-10 rounded-xl flex items-center justify-center text-on-surface hover:bg-surface-container cursor-pointer"
          >
            <span className="material-symbols-outlined text-[24px]">menu</span>
          </button>
          <NavLink to="/dashboard" className="flex items-center gap-2 min-w-0">
            <img src={logo} alt="" className="h-7 w-7 object-contain rounded-md" />
            <span className="text-base font-bold tracking-tight text-on-surface truncate">SocialSync</span>
          </NavLink>
          <NavLink
            to="/notifications"
            aria-label="Notifications"
            className="w-10 h-10 rounded-xl flex items-center justify-center text-on-surface-variant hover:bg-surface-container"
          >
            <span className="material-symbols-outlined text-[22px]">notifications</span>
          </NavLink>
        </header>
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

