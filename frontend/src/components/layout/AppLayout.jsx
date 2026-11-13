import React, { useState, useEffect } from 'react';
import { Outlet } from 'react-router-dom';
import Sidebar from './Sidebar';

export default function AppLayout() {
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

  return (
    <div className="min-h-screen bg-background text-on-surface flex flex-col font-body-md antialiased">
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
        className={`min-h-screen flex flex-col flex-1 transition-[padding] duration-200 ease-in-out ${
          sidebarOpen ? 'pl-0 lg:pl-[312px]' : 'pl-0 lg:pl-[88px]'
        }`}
      >
        <main className="flex-1 w-full p-4 sm:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

