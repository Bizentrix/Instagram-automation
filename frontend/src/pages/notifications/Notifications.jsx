import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import notificationService from '../../services/notificationService';
import { useToast } from '../../context/ToastContext';

export default function Notifications() {
  const [items, setItems] = useState([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [filter, setFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const { showToast } = useToast();
  const navigate = useNavigate();

  useEffect(() => {
    let isMounted = true;
    notificationService.getNotifications(filter)
      .then((data) => {
        if (!isMounted) return;
        setItems(Array.isArray(data?.results) ? data.results : []);
        setUnreadCount(typeof data?.unread_count === 'number' ? data.unread_count : 0);
        setLoading(false);
      })
      .catch((err) => {
        if (!isMounted) return;
        console.error('Failed to load notifications:', err);
        setLoading(false);
      });
    return () => {
      isMounted = false;
    };
  }, [filter]);

  const markAllAsRead = async () => {
    try {
      await notificationService.markAllAsRead();
      setItems((prev) => prev.map((i) => ({ ...i, unread: false, is_read: true, status: 'read' })));
      setUnreadCount(0);
      showToast('All notifications marked as read', 'success');
    } catch (err) {
      console.error('Failed to mark all as read:', err);
      showToast('Failed to mark all notifications as read', 'error');
    }
  };

  const handleClearAll = async () => {
    if (!items.length) return;
    try {
      await notificationService.clearAllNotifications();
      setItems([]);
      setUnreadCount(0);
      showToast('All notifications cleared', 'success');
    } catch (err) {
      console.error('Failed to clear notifications:', err);
      showToast('Failed to clear notifications', 'error');
    }
  };

  const handleMarkSingleRead = async (id, e) => {
    if (e) e.stopPropagation();
    try {
      await notificationService.markAsRead(id);
      setItems((prev) =>
        prev.map((i) => (i.id === id ? { ...i, unread: false, is_read: true, status: 'read' } : i))
      );
      setUnreadCount((c) => Math.max(0, c - 1));
    } catch (err) {
      console.error('Failed to mark notification as read:', err);
    }
  };

  const handleDeleteNotification = async (id, e) => {
    if (e) e.stopPropagation();
    try {
      await notificationService.deleteNotification(id);
      const target = items.find((i) => i.id === id);
      if (target && (target.unread || !target.is_read)) {
        setUnreadCount((c) => Math.max(0, c - 1));
      }
      setItems((prev) => prev.filter((i) => i.id !== id));
      showToast('Notification dismissed', 'info');
    } catch (err) {
      console.error('Failed to delete notification:', err);
      showToast('Failed to dismiss notification', 'error');
    }
  };

  const handleActionClick = (n) => {
    if (n.unread || !n.is_read) {
      handleMarkSingleRead(n.id);
    }
    if (n.action?.link) {
      navigate(n.action.link);
    }
  };

  const getIconColor = (type) => {
    switch (type) {
      case 'success':
        return 'bg-tertiary-fixed text-on-tertiary-fixed';
      case 'warning':
        return 'bg-amber-100 text-amber-800';
      case 'ai':
        return 'bg-primary-fixed text-on-primary-fixed-variant';
      case 'milestone':
        return 'bg-pink-100 text-pink-700';
      case 'error':
        return 'bg-error-container text-error';
      default:
        return 'bg-surface-container text-primary';
    }
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-space-base">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
              Notifications
            </h1>
            {unreadCount > 0 && (
              <span className="px-2 py-0.5 rounded-full bg-primary-container text-on-primary font-label-sm text-label-sm font-bold">
                {unreadCount} new
              </span>
            )}
          </div>
          <p className="font-body-md text-body-md text-on-surface-variant">
            Publishing dispatches, token alerts, viral engagement triggers &amp; algorithm milestones.
          </p>
        </div>

        <div className="flex items-center gap-2 self-start sm:self-auto">
          {items.length > 0 && (
            <button
              onClick={handleClearAll}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-outline-variant/30 hover:bg-surface-container text-on-surface-variant hover:text-error font-label-md text-label-md font-semibold transition-colors cursor-pointer"
              title="Clear all alerts in this workspace"
            >
              <span className="material-symbols-outlined text-[16px]">clear_all</span>
              <span>Clear All</span>
            </button>
          )}

          <button
            onClick={markAllAsRead}
            disabled={unreadCount === 0}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-outline-variant/30 hover:bg-surface-container text-on-surface font-label-md text-label-md font-semibold transition-colors disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
          >
            <span className="material-symbols-outlined text-[16px]">done_all</span>
            <span>Mark All as Read</span>
          </button>
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="flex items-center gap-1 p-1 bg-surface-container-low rounded-xl overflow-x-auto">
        {[
          { id: 'all', label: 'All Alerts' },
          { id: 'publishing', label: 'Publishing' },
          { id: 'health', label: 'Token Health' },
          { id: 'ai', label: 'AI Insights' },
          { id: 'viral', label: 'Milestones' },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setFilter(tab.id)}
            className={`px-3 py-1.5 rounded-lg font-label-md text-label-md transition-all cursor-pointer ${
              filter === tab.id
                ? 'bg-surface-container-lowest text-primary font-bold shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Loading Skeleton */}
      {loading && (
        <div className="space-y-3">
          {[1, 2, 3].map((n) => (
            <div
              key={n}
              className="p-4 rounded-xl border border-outline-variant/20 bg-surface-container-low/40 animate-pulse flex items-start gap-4"
            >
              <div className="w-10 h-10 rounded-xl bg-surface-container flex-shrink-0" />
              <div className="flex-1 space-y-2">
                <div className="h-4 bg-surface-container rounded w-1/3" />
                <div className="h-3 bg-surface-container rounded w-3/4" />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Empty State */}
      {!loading && items.length === 0 && (
        <div className="p-12 rounded-2xl bg-surface-container-lowest border border-outline-variant/20 text-center space-y-3 shadow-xs">
          <div className="w-14 h-14 mx-auto rounded-full bg-surface-container flex items-center justify-center text-on-surface-variant">
            <span className="material-symbols-outlined text-[28px]">notifications_none</span>
          </div>
          <h3 className="font-headline-md text-headline-md text-on-surface font-bold">
            No alerts found
          </h3>
          <p className="font-body-sm text-body-sm text-on-surface-variant max-w-sm mx-auto">
            {filter === 'all'
              ? 'Your workspace has no pending alerts or notifications. Published dispatches and insights will show up here.'
              : `No alerts found in the "${filter}" category.`}
          </p>
          {filter !== 'all' && (
            <button
              onClick={() => setFilter('all')}
              className="px-4 py-1.5 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-colors cursor-pointer"
            >
              View All Alerts
            </button>
          )}
        </div>
      )}

      {/* Notifications Stream */}
      {!loading && items.length > 0 && (
        <div className="space-y-3">
          {items.map((n) => {
            const isUnread = n.unread || !n.is_read;
            const notifType = n.type || n.notification_type || 'success';
            const iconName = n.icon || 'notifications';
            const title = n.title;
            const desc = n.desc || n.description;
            const timeDisplay = n.time || n.time_ago || 'Recently';

            return (
              <div
                key={n.id}
                className={`p-4 rounded-xl border transition-all flex items-start gap-4 group ${
                  isUnread
                    ? 'bg-surface-container-lowest border-primary-container/40 shadow-sm'
                    : 'bg-surface-container-low/40 border-outline-variant/20'
                }`}
              >
                <div
                  className={`w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 ${getIconColor(
                    notifType
                  )}`}
                >
                  <span className="material-symbols-outlined text-[20px]">{iconName}</span>
                </div>

                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <h3 className="font-label-md text-label-md text-on-surface font-bold">
                        {title}
                      </h3>
                      {isUnread && (
                        <span
                          className="w-2 h-2 rounded-full bg-primary-container flex-shrink-0"
                          title="Unread alert"
                        />
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-caption text-caption text-on-surface-variant flex-shrink-0">
                        {timeDisplay}
                      </span>
                      {isUnread && (
                        <button
                          onClick={(e) => handleMarkSingleRead(n.id, e)}
                          title="Mark as read"
                          className="opacity-0 group-hover:opacity-100 transition-opacity p-1 text-on-surface-variant hover:text-primary rounded cursor-pointer"
                        >
                          <span className="material-symbols-outlined text-[16px]">check</span>
                        </button>
                      )}
                      <button
                        onClick={(e) => handleDeleteNotification(n.id, e)}
                        title="Dismiss notification"
                        className="opacity-0 group-hover:opacity-100 transition-opacity p-1 text-on-surface-variant hover:text-error rounded cursor-pointer"
                      >
                        <span className="material-symbols-outlined text-[16px]">close</span>
                      </button>
                    </div>
                  </div>

                  <p className="font-body-sm text-body-sm text-on-surface-variant leading-relaxed">
                    {desc}
                  </p>

                  {n.action && n.action.link && (
                    <div className="pt-2">
                      <button
                        type="button"
                        onClick={() => handleActionClick(n)}
                        className="inline-flex items-center gap-1 text-primary font-label-sm text-label-sm font-semibold hover:underline cursor-pointer"
                      >
                        <span>{n.action.label || 'View Details'}</span>
                        <span className="material-symbols-outlined text-[14px]">arrow_forward</span>
                      </button>
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
