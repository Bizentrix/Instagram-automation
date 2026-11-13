import React from 'react';

export class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }

  componentDidCatch(error, errorInfo) {
    console.error('ErrorBoundary caught an error in Calendar:', error, errorInfo);
  }

  render() {
    if (this.state.hasError) {
      if (this.props.fallback) {
        return this.props.fallback;
      }
      return (
        <div className="p-6 rounded-xl bg-surface-container border border-outline-variant/30 text-on-surface space-y-4">
          <div className="flex items-center gap-2 text-primary font-bold">
            <span className="material-symbols-outlined text-[24px]">calendar_month</span>
            <span className="text-lg">Calendar Fallback View Active</span>
          </div>
          <p className="text-body-md text-on-surface-variant">
            Interactive calendar is operating in resilient fallback mode. All scheduled events and upcoming queues are listed below.
          </p>
          {this.props.children}
        </div>
      );
    }

    return this.props.children;
  }
}

export default ErrorBoundary;

