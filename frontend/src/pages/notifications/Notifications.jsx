import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import notificationService from '../../services/notificationService';

const INITIAL_NOTIFICATIONS = [
  {
    id: 1,
    title: 'Carousel Published Successfully',
    desc: 'Autumn Fashion Campaign Cover deployed across Instagram Feed & Facebook Page with zero latency.',
    type: 'success',
    category: 'publishing',
    time: '12m ago',
    unread: true,
    icon: 'check_circle',
  },
  {
    id: 2,
    title: 'Meta OAuth Token Expiring in 48 Hours',
    desc: 'The Long-Lived Access Token for Facebook Page "Creative Pulse Studio" expires in 48 hours. Please re-authorize.',
    type: 'warning',
    category: 'health',
    time: '1h ago',
    unread: true,
    action: { label: 'Re-authorize Channel', link: '/social-accounts' },
    icon: 'warning',
  },
  {
    id: 3,
    title: 'Algorithmic Sweetspot Detected',
    desc: 'Gemini detected optimal audience concentration on Wednesday 6:00 PM – 8:00 PM. Schedule now for +34% higher reach.',
    type: 'ai',
    category: 'ai',
    time: '3h ago',
    unread: false,
    action: { label: 'View Insights', link: '/best-time-to-post' },
    icon: 'psychology',
  },
  {
    id: 4,
    title: 'Viral Post Milestone Reached',
    desc: 'Your Reel "Autumn Drop BTS Series" surpassed 48,000 views and 2,400 saves! Engagement rate is at 8.4%.',
    type: 'milestone',
    category: 'viral',
    time: '6h ago',
    unread: false,
    action: { label: 'View Analytics', link: '/post-analytics' },
    icon: 'celebration',
  },
];

export default function Notifications() {
  const [items, setItems] = useState(INITIAL_NOTIFICATIONS);
  const [filter, setFilter] = useState('all');

  const filteredItems = items.filter((n) => filter === 'all' || n.category === filter);

  const markAllAsRead = () => {
    setItems(items.map((i) => ({ ...i, unread: false })));
    notificationService.markAllAsRead().catch((err) => console.warn('Sync notice read status:', err));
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
      default:
        return 'bg-surface-container text-primary';
    }
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-space-base">
        <div>
          <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
            Notifications
          </h1>
          <p className="font-body-md text-body-md text-on-surface-variant">
            Publishing dispatches, token alerts, viral engagement triggers &amp; algorithm milestones.
          </p>
        </div>

        <button
          onClick={markAllAsRead}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-outline-variant/30 hover:bg-surface-container text-on-surface font-label-md text-label-md font-semibold transition-colors self-start sm:self-auto"
        >
          <span className="material-symbols-outlined text-[16px]">done_all</span>
          <span>Mark All as Read</span>
        </button>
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
            className={`px-3 py-1.5 rounded-lg font-label-md text-label-md transition-all ${
              filter === tab.id
                ? 'bg-surface-container-lowest text-primary font-bold shadow-xs'
                : 'text-on-surface-variant hover:text-on-surface'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Notifications Stream */}
      <div className="space-y-3">
        {filteredItems.map((n) => (
          <div
            key={n.id}
            className={`p-4 rounded-xl border transition-all flex items-start gap-4 ${
              n.unread
                ? 'bg-surface-container-lowest border-primary-container/40 shadow-sm'
                : 'bg-surface-container-low/40 border-outline-variant/20'
            }`}
          >
            <div className={`w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0 ${getIconColor(n.type)}`}>
              <span className="material-symbols-outlined text-[20px]">{n.icon}</span>
            </div>

            <div className="min-w-0 flex-1 space-y-1">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <h3 className="font-label-md text-label-md text-on-surface font-bold">{n.title}</h3>
                  {n.unread && <span className="w-2 h-2 rounded-full bg-primary-container"></span>}
                </div>
                <span className="font-caption text-caption text-on-surface-variant">{n.time}</span>
              </div>
              <p className="font-body-sm text-body-sm text-on-surface-variant leading-relaxed">{n.desc}</p>

              {n.action && (
                <div className="pt-2">
                  <NavLink
                    to={n.action.link}
                    className="inline-flex items-center gap-1 text-primary font-label-sm text-label-sm font-semibold hover:underline"
                  >
                    <span>{n.action.label}</span>
                    <span className="material-symbols-outlined text-[14px]">arrow_forward</span>
                  </NavLink>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

