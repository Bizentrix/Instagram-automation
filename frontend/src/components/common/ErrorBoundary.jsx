import React from 'react';

/** Catches a crash inside one page so the rest of the app (sidebar, other pages) keeps working. */
export class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error('Page crashed:', error, errorInfo);
  }

  render() {
    if (!this.state.hasError) return this.props.children;
    if (this.props.fallback) return this.props.fallback;
    return (
      <div className="max-w-xl mx-auto mt-16 p-8 rounded-2xl bg-surface-container-lowest border border-outline-variant/40 text-center space-y-3">
        <span className="material-symbols-outlined text-[40px] text-amber-500">sentiment_dissatisfied</span>
        <h2 className="text-lg font-bold text-on-surface">Something went wrong on this page</h2>
        <p className="text-sm text-on-surface-variant">Your data is safe. Reload the page, or go back to Home.</p>
        <div className="flex justify-center gap-2 pt-1">
          <button type="button" onClick={() => window.location.reload()}
            className="h-10 px-4 rounded-xl bg-primary text-on-primary text-sm font-semibold cursor-pointer">Reload</button>
          <a href="/dashboard" className="h-10 px-4 rounded-xl border border-outline-variant/50 text-sm font-semibold text-on-surface inline-flex items-center">Home</a>
        </div>
        {this.state.error?.message && (
          <p className="text-[11px] text-on-surface-variant/70 font-mono break-all">{String(this.state.error.message).slice(0, 200)}</p>
        )}
      </div>
    );
  }
}

export default ErrorBoundary;
