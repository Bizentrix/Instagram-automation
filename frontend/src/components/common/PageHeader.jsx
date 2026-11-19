import React from 'react';

/**
 * Consistent page header used on every screen.
 *
 * Props:
 *  - title, subtitle
 *  - actions: right-aligned buttons (ReactNode)
 *  - meta: small inline content under the title (badges, status)
 *  - tabs: [{ id, label, icon?, count? }] rendered as an underline tab bar
 *  - activeTab, onTabChange
 *  - compact: smaller heading for sections embedded inside another page
 */
export default function PageHeader({
  title,
  subtitle,
  actions = null,
  meta = null,
  tabs = null,
  activeTab,
  onTabChange,
  compact = false,
}) {
  return (
    <div className="w-full space-y-4">
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4">
        <div className="min-w-0 flex-1">
          {compact ? (
            <h2 className="text-lg font-bold tracking-tight text-on-surface">{title}</h2>
          ) : (
            <h1 className="text-2xl sm:text-[28px] font-bold tracking-tight text-on-surface">{title}</h1>
          )}
          {(subtitle || meta) && (
            <div className="mt-1 flex items-center gap-2 flex-wrap text-sm text-on-surface-variant">
              {subtitle && <span>{subtitle}</span>}
              {meta}
            </div>
          )}
        </div>
        {actions && <div className="flex items-center gap-2 flex-wrap min-w-0 max-w-full xl:shrink-0 xl:justify-end">{actions}</div>}
      </div>

      {Array.isArray(tabs) && tabs.length > 0 && (
        <div role="tablist" className="flex items-center gap-1 border-b border-outline-variant/30 overflow-x-auto">
          {tabs.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => onTabChange && onTabChange(tab.id)}
                className={`relative -mb-px inline-flex items-center gap-2 px-3 py-2.5 text-sm font-semibold whitespace-nowrap border-b-2 transition-colors cursor-pointer ${
                  active
                    ? 'border-primary text-primary'
                    : 'border-transparent text-on-surface-variant hover:text-on-surface'
                }`}
              >
                {tab.icon && <span className="material-symbols-outlined text-[18px]">{tab.icon}</span>}
                {tab.label}
                {tab.count !== undefined && tab.count !== null && (
                  <span className={`px-1.5 rounded-md text-[11px] ${active ? 'bg-primary/10' : 'bg-surface-container'}`}>
                    {tab.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

/** Standard button styles so every page matches */
export const btnPrimary =
  'inline-flex items-center gap-1.5 h-10 px-4 rounded-lg bg-primary text-on-primary text-sm font-semibold shadow-sm hover:opacity-95 transition-opacity cursor-pointer disabled:opacity-50';
export const btnSecondary =
  'inline-flex items-center gap-1.5 h-10 px-4 rounded-lg border border-outline-variant/50 bg-surface-container-lowest text-on-surface text-sm font-semibold hover:bg-surface-container transition-colors cursor-pointer disabled:opacity-50';
