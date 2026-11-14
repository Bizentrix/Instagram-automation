import React from 'react';

export const CHANNELS_CONFIG = [
  {
    id: 'instagram',
    name: 'Instagram',
    subtitle: 'Business or Creator account',
    infoTooltip: 'Business & Creator accounts linked to a Facebook Page support automatic publishing & Meta analytics. Personal profiles use Buffer-style Queue & Reminder Mode.',
    brandColor: '#E1306C',
    gradient: 'linear-gradient(135deg, #F58529 0%, #DD2A7B 52%, #8134AF 100%)',
    supportsAutoPublish: true,
    constraints: {
      maxChars: 2200,
      requiresMedia: true,
      supportsCarousel: true,
      supportsReels: true,
      defaultTier: 'business',
    },
    tiers: [
      {
        id: 'business',
        label: 'Business',
        description: 'Auto-publish Reels, Feed & Carousels + Insights via Meta OAuth',
        publishingMode: 'automatic',
      },
      {
        id: 'creator',
        label: 'Creator',
        description: 'Auto-publish content & sync live followers via Meta Graph API',
        publishingMode: 'automatic',
      },
      {
        id: 'personal',
        label: 'Personal',
        description: 'Plan your queue and receive timely reminder alerts to publish',
        publishingMode: 'notification',
      },
    ],
  },
  {
    id: 'threads',
    name: 'Threads',
    subtitle: 'Profile',
    infoTooltip: 'Connect your Threads handle to customize short-form conversational posts (up to 500 chars) and track reminders in your Buffer queue.',
    brandColor: '#111111',
    gradient: '#111111',
    supportsAutoPublish: false,
    constraints: {
      maxChars: 500,
      requiresMedia: false,
      supportsCarousel: true,
      supportsReels: false,
      defaultTier: 'profile',
    },
    tiers: [
      {
        id: 'profile',
        label: 'Threads Profile',
        description: 'Queue & Reminder Mode (500 character limit, cross-post ready)',
        publishingMode: 'notification',
      },
    ],
  },
  {
    id: 'linkedin',
    name: 'LinkedIn',
    subtitle: 'Page or Profile',
    infoTooltip: 'Plan professional posts for your LinkedIn Company Page or Personal Profile with network-tailored captions and schedule slots.',
    brandColor: '#0A66C2',
    gradient: '#0A66C2',
    supportsAutoPublish: false,
    constraints: {
      maxChars: 3000,
      requiresMedia: false,
      supportsCarousel: true,
      supportsReels: false,
      defaultTier: 'page',
    },
    tiers: [
      {
        id: 'page',
        label: 'Company Page',
        description: 'Queue & Reminder workflow for organization updates',
        publishingMode: 'notification',
      },
      {
        id: 'profile',
        label: 'Personal Profile',
        description: 'Queue & Reminder workflow for thought-leadership posts',
        publishingMode: 'notification',
      },
    ],
  },
  {
    id: 'facebook',
    name: 'Facebook',
    subtitle: 'Facebook Page',
    infoTooltip: 'Facebook Pages support Automatic Publishing via Meta OAuth. Facebook Groups connect in Notification / Reminder Mode.',
    brandColor: '#1877F2',
    gradient: '#1877F2',
    supportsAutoPublish: true,
    constraints: {
      maxChars: 63206,
      requiresMedia: false,
      supportsCarousel: true,
      supportsReels: true,
      defaultTier: 'page',
    },
    tiers: [
      {
        id: 'page',
        label: 'Facebook Page',
        description: 'Automatic publishing, fan count sync & insights via Meta OAuth',
        publishingMode: 'automatic',
      },
      {
        id: 'group',
        label: 'Facebook Group',
        description: 'Queue & Reminder Mode (Meta removed direct Group API posting)',
        publishingMode: 'notification',
      },
    ],
  },
  {
    id: 'youtube',
    name: 'YouTube',
    subtitle: 'Channel',
    infoTooltip: 'Plan YouTube Shorts & video release reminders alongside your Instagram Reels queue.',
    brandColor: '#FF0000',
    gradient: '#FF0000',
    supportsAutoPublish: false,
    constraints: {
      maxChars: 5000,
      requiresMedia: true,
      supportsCarousel: false,
      supportsReels: true,
      defaultTier: 'channel',
    },
    tiers: [
      {
        id: 'channel',
        label: 'YouTube Channel',
        description: 'Queue & Reminder Mode for YouTube Shorts & Videos',
        publishingMode: 'notification',
      },
    ],
  },
];

// Channels offered in the UI (connect, compose). Others stay defined so existing data still renders.
export const ENABLED_CHANNEL_IDS = ['instagram', 'facebook'];
export const ENABLED_CHANNELS = CHANNELS_CONFIG.filter((c) => ENABLED_CHANNEL_IDS.includes(c.id));

export const CHANNEL_MAP = CHANNELS_CONFIG.reduce((acc, item) => {
  acc[item.id] = item;
  return acc;
}, {});

export function getChannelConfig(platform) {
  return CHANNEL_MAP[(platform || 'instagram').toLowerCase()] || CHANNELS_CONFIG[0];
}

export function ChannelBrandIcon({ platform = 'instagram', size = 36, rounded = 'rounded-xl' }) {
  const cfg = getChannelConfig(platform);
  const iconSize = Math.round(size * 0.56);

  const renderGlyph = () => {
    switch (cfg.id) {
      case 'instagram':
        return (
          <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
            <rect x="2.5" y="2.5" width="19" height="19" rx="5" />
            <circle cx="12" cy="12" r="4.2" />
            <circle cx="17.5" cy="6.5" r="1" fill="white" stroke="none" />
          </svg>
        );
      case 'threads':
        return (
          <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="none" stroke="white" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <circle cx="12" cy="12" r="4" />
            <path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-3.92 7.94" />
          </svg>
        );
      case 'linkedin':
        return (
          <span className="text-white font-black leading-none tracking-tight" style={{ fontSize: Math.max(11, Math.round(size * 0.44)) }}>
            in
          </span>
        );
      case 'facebook':
        return (
          <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="white">
            <path d="M14 13.5h2.5l1-4H14v-2c0-1.03 0-2 2-2h1.5V2.14c-.326-.043-1.557-.14-2.857-.14C11.928 2 10 3.657 10 6.7v2.8H7v4h3V22h4v-8.5z" />
          </svg>
        );
      case 'youtube':
        return (
          <svg width={iconSize} height={iconSize} viewBox="0 0 24 24" fill="white">
            <polygon points="9,7 18,12 9,17" />
          </svg>
        );
      default:
        return (
          <span className="material-symbols-outlined text-white" style={{ fontSize: iconSize }}>
            hub
          </span>
        );
    }
  };

  return (
    <div
      className={`flex items-center justify-center flex-shrink-0 shadow-xs ${rounded}`}
      style={{
        width: size,
        height: size,
        background: cfg.gradient,
      }}
    >
      {renderGlyph()}
    </div>
  );
}

