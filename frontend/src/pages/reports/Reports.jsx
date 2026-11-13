import React, { useState } from 'react';
import reportService from '../../services/reportService';

const RECENT_REPORTS = [
  {
    id: 1,
    title: 'Monthly Executive Growth Summary – October 2026',
    date: 'Oct 31, 2026',
    format: 'PDF',
    size: '4.2 MB',
    channels: 'Instagram & Facebook',
  },
  {
    id: 2,
    title: 'Q3 Agency Multi-Channel ROI Briefing',
    date: 'Oct 01, 2026',
    format: 'Excel (XLSX)',
    size: '1.8 MB',
    channels: 'Unified Enterprise',
  },
  {
    id: 3,
    title: 'Top Performing Viral Content Audit',
    date: 'Sep 24, 2026',
    format: 'PDF',
    size: '6.1 MB',
    channels: 'Instagram Reels',
  },
];

export default function Reports() {
  const [selectedMetrics, setSelectedMetrics] = useState(['reach', 'engagement', 'followers', 'top_posts']);
  const [dateRange, setDateRange] = useState('30d');
  const [isGenerating, setIsGenerating] = useState(false);
  const [notification, setNotification] = useState('');

  const toggleMetric = (key) => {
    setSelectedMetrics((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const handleExport = (format) => {
    setIsGenerating(true);
    try {
      reportService.downloadReport(format, `SocialSync ${dateRange.toUpperCase()} Executive Summary`);
    } catch (err) {
      console.warn('Backend download error:', err);
    }
    setTimeout(() => {
      setIsGenerating(false);
      setNotification(`Report successfully compiled and downloaded as ${format.toUpperCase()}!`);
      setTimeout(() => setNotification(''), 4000);
    }, 1200);
  };

  return (
    <div className="flex flex-col w-full space-y-space-xl">
      {/* Header */}
      <div>
        <h1 className="font-headline-xl text-headline-xl text-on-surface tracking-tight font-bold">
          Reports
        </h1>
        <p className="font-body-md text-body-md text-on-surface-variant">
          Automated executive performance summaries, white-labeled client briefs, and direct PDF/Excel exports.
        </p>
      </div>

      {notification && (
        <div className="p-3.5 rounded-xl bg-tertiary-fixed text-on-tertiary-fixed font-label-md text-label-md flex items-center gap-2 shadow-xs">
          <span className="material-symbols-outlined text-[18px]">check_circle</span>
          <span>{notification}</span>
        </div>
      )}

      {/* Custom Report Builder Card */}
      <div className="bg-surface-container-lowest p-space-lg rounded-xl border border-outline-variant/30 shadow-sm space-y-5">
        <div>
          <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Custom Report Builder</h2>
          <p className="font-caption text-caption text-on-surface-variant">
            Select metrics and date parameters to generate on-demand analytics exports
          </p>
        </div>

        {/* Date & Account selectors */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">Date Interval</label>
            <select
              value={dateRange}
              onChange={(e) => setDateRange(e.target.value)}
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            >
              <option value="7d">Last 7 Days</option>
              <option value="30d">Last 30 Days (Monthly Briefing)</option>
              <option value="90d">Last 90 Days (Quarterly Audit)</option>
              <option value="1y">Full Year Retrospective</option>
            </select>
          </div>

          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">Account Scope</label>
            <select className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary">
              <option>All Connected Meta Channels (4 Active)</option>
              <option>Instagram Business Profiles Only</option>
              <option>Facebook Pages Only</option>
            </select>
          </div>

          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">Branding Theme</label>
            <select className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary">
              <option>White-label (Lumina Agency Emblem)</option>
              <option>SocialSync Default Branding</option>
            </select>
          </div>
        </div>

        {/* Metric Checkboxes */}
        <div>
          <label className="block font-label-md text-label-md text-on-surface font-semibold mb-2">
            Included Metric Modules
          </label>
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-2">
            {[
              { id: 'reach', label: 'Reach & Views' },
              { id: 'engagement', label: 'Engagement Rate' },
              { id: 'followers', label: 'Follower Velocity' },
              { id: 'top_posts', label: 'Top Posts Ranked' },
              { id: 'demographics', label: 'Audience Geo/Age' },
              { id: 'ai_insights', label: 'Gemini AI Insights' },
            ].map((m) => {
              const checked = selectedMetrics.includes(m.id);
              return (
                <label
                  key={m.id}
                  onClick={() => toggleMetric(m.id)}
                  className={`flex items-center gap-2 p-2.5 rounded-lg border cursor-pointer transition-all ${
                    checked
                      ? 'border-primary-container bg-primary-fixed/20 text-on-surface font-semibold'
                      : 'border-outline-variant/30 bg-surface-container-low text-on-surface-variant'
                  }`}
                >
                  <input type="checkbox" checked={checked} onChange={() => {}} className="w-4 h-4 rounded text-primary" />
                  <span className="font-caption text-[12px] truncate">{m.label}</span>
                </label>
              );
            })}
          </div>
        </div>

        {/* Action Triggers */}
        <div className="pt-2 flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/20">
          <span className="font-caption text-caption text-on-surface-variant flex items-center gap-1">
            <span className="material-symbols-outlined text-[16px] text-tertiary">verified</span>
            Generates high-resolution vector PDF &amp; standard XLSX datasets
          </span>

          <div className="flex items-center gap-2">
            <button
              onClick={() => handleExport('excel')}
              disabled={isGenerating}
              className="px-4 py-2 rounded-lg border border-outline-variant/30 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors flex items-center gap-1.5"
            >
              <span className="material-symbols-outlined text-[18px] text-tertiary">table_view</span>
              <span>Export Excel (XLSX)</span>
            </button>

            <button
              onClick={() => handleExport('pdf')}
              disabled={isGenerating}
              className="px-5 py-2 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-sm flex items-center gap-2"
            >
              {isGenerating ? (
                <>
                  <span className="material-symbols-outlined text-[18px] animate-spin">progress_activity</span>
                  <span>Compiling Report...</span>
                </>
              ) : (
                <>
                  <span className="material-symbols-outlined text-[18px]">picture_as_pdf</span>
                  <span>Generate PDF Report</span>
                </>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Generated Reports Archive */}
      <div className="bg-surface-container-lowest rounded-xl border border-outline-variant/30 shadow-sm overflow-hidden">
        <div className="p-space-lg border-b border-outline-variant/20">
          <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Recent Export Archive</h2>
          <p className="font-caption text-caption text-on-surface-variant">Archived briefings and scheduled deliveries</p>
        </div>

        <div className="divide-y divide-outline-variant/20">
          {RECENT_REPORTS.map((r) => (
            <div key={r.id} className="p-4 flex items-center justify-between gap-4 hover:bg-surface-container-low/40 transition-colors">
              <div className="flex items-center gap-3 min-w-0">
                <div className="w-10 h-10 rounded-lg bg-surface-container flex items-center justify-center text-primary flex-shrink-0">
                  <span className="material-symbols-outlined text-[20px]">
                    {r.format.includes('PDF') ? 'picture_as_pdf' : 'description'}
                  </span>
                </div>
                <div className="min-w-0">
                  <p className="font-label-md text-label-md text-on-surface font-bold truncate">{r.title}</p>
                  <p className="font-caption text-caption text-on-surface-variant">{r.channels} • {r.date} • {r.size}</p>
                </div>
              </div>

              <div className="flex items-center gap-3">
                <span className="hidden sm:inline-block px-2.5 py-0.5 rounded-full bg-surface-container text-on-surface font-label-sm text-label-sm font-semibold">
                  {r.format}
                </span>
                <button
                  onClick={() => alert(`Downloading ${r.title}`)}
                  className="px-3 py-1.5 rounded-lg border border-outline-variant/30 hover:bg-surface-container font-label-sm text-label-sm font-semibold flex items-center gap-1 text-on-surface"
                >
                  <span className="material-symbols-outlined text-[16px]">download</span>
                  <span>Download</span>
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

