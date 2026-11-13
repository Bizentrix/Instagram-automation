import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';

const ToastContext = createContext(null);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);

  const removeToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback((message, type = 'success', duration = 3500) => {
    const id = Date.now() + Math.random().toString(36).substring(2, 9);
    setToasts((prev) => [...prev, { id, message, type }]);

    if (duration > 0) {
      setTimeout(() => {
        removeToast(id);
      }, duration);
    }
  }, [removeToast]);

  // Check for queued flash toasts (e.g. from redirect)
  useEffect(() => {
    try {
      const flash = sessionStorage.getItem('socialsync_toast');
      if (flash) {
        sessionStorage.removeItem('socialsync_toast');
        const parsed = JSON.parse(flash);
        if (parsed?.message) {
          showToast(parsed.message, parsed.type || 'success');
        }
      }
    } catch (e) {
      // ignore parsing error
    }
  }, [showToast]);

  return (
    <ToastContext.Provider value={{ showToast, removeToast }}>
      {children}

      {/* Floating Toast Container */}
      <div className="fixed top-5 right-5 z-[99999] flex flex-col gap-2.5 max-w-sm w-full pointer-events-none px-4 sm:px-0">
        {toasts.map((toast) => {
          const isSuccess = toast.type === 'success';
          const isError = toast.type === 'error';

          return (
            <div
              key={toast.id}
              role="alert"
              className={`pointer-events-auto flex items-center justify-between gap-3 p-3.5 rounded-xl shadow-xl border backdrop-blur-md transition-all duration-200 transform translate-y-0 ${
                isSuccess
                  ? 'bg-surface-container-lowest text-on-surface border-tertiary-container/30 shadow-[0_8px_30px_rgba(0,128,82,0.12)]'
                  : isError
                  ? 'bg-surface-container-lowest text-on-surface border-error/30 shadow-[0_8px_30px_rgba(186,26,26,0.12)]'
                  : 'bg-surface-container-lowest text-on-surface border-outline-variant/30 shadow-lg'
              }`}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <div
                  className={`w-7 h-7 rounded-lg flex items-center justify-center flex-shrink-0 ${
                    isSuccess
                      ? 'bg-tertiary-container/15 text-tertiary'
                      : isError
                      ? 'bg-error/15 text-error'
                      : 'bg-primary/15 text-primary'
                  }`}
                >
                  <span className="material-symbols-outlined text-[18px]">
                    {isSuccess ? 'check_circle' : isError ? 'error' : 'info'}
                  </span>
                </div>
                <p className="font-label-md text-label-md font-medium text-on-surface truncate">
                  {toast.message}
                </p>
              </div>

              <button
                type="button"
                onClick={() => removeToast(toast.id)}
                className="text-outline hover:text-on-surface p-1 rounded-md transition-colors flex-shrink-0 cursor-pointer"
                aria-label="Dismiss toast"
              >
                <span className="material-symbols-outlined text-[16px]">close</span>
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) {
    return {
      showToast: (msg) => console.log('Toast:', msg),
      removeToast: () => {},
    };
  }
  return context;
}
