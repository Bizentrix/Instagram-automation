import React, { useEffect, useState, useCallback, useRef } from 'react';
import reportService from '../../services/reportService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';

export default function Reports() {
  const { accounts } = useSocialAccounts();
  const { showToast } = useToast();

  const [reports, setReports] = useState([]);
  const [loading, setLoading] = useState(true);
  const [reportTitle, setReportTitle] = useState('');
  const [selectedMetrics, setSelectedMetrics] = useState(['reach', 'engagement', 'followers', 'top_posts']);
  const [dateRange, setDateRange] = useState('30d');
  const [selectedAccount, setSelectedAccount] = useState('all');
  const [brandingTheme, setBrandingTheme] = useState('white_label');
  const [isGenerating, setIsGenerating] = useState(false);
  const [generatingFormat, setGeneratingFormat] = useState(null);
  const [notification, setNotification] = useState('');

  const pollIntervalRef = useRef(null);

  const fetchReports = useCallback(async () => {
    try {
      const data = await reportService.getReports();
      setReports(data || []);
      return data;
    } catch (err) {
      console.error('Failed to fetch reports:', err);
      return [];
    }
  }, []);

  useEffect(() => {
    let isMounted = true;
    reportService
      .getReports()
      .then((data) => {
        if (isMounted) {
          setReports(data || []);
          setLoading(false);
        }
      })
      .catch((err) => {
        console.error('Failed to load initial reports:', err);
        if (isMounted) setLoading(false);
      });
    return () => {
      isMounted = false;
    };
  }, []);

  // Polling for processing reports
  useEffect(() => {
    const hasPending = reports.some(
      (r) => r.status === 'queued' || r.status === 'processing'
    );
    if (hasPending) {
      if (!pollIntervalRef.current) {
        pollIntervalRef.current = setInterval(() => {
          fetchReports();
        }, 2500);
      }
    } else if (pollIntervalRef.current) {
      clearInterval(pollIntervalRef.current);
      pollIntervalRef.current = null;
    }
    return () => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
    };
  }, [reports, fetchReports]);

  const toggleMetric = (key) => {
    setSelectedMetrics((prev) =>
      prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]
    );
  };

  const handleExport = async (format) => {
    setIsGenerating(true);
    setGeneratingFormat(format);
    setNotification('');

    try {
      const payload = {
        title: reportTitle.trim() || undefined,
        format,
        date_range: dateRange,
        report_type: 'Executive Summary',
        metrics: selectedMetrics,
        accounts: selectedAccount !== 'all' ? [parseInt(selectedAccount, 10)] : undefined,
      };

      const newReport = await reportService.generateReport(payload);
      showToast(`Generating ${format.toUpperCase()} report...`, 'info');

      // Refresh list
      const updatedList = await fetchReports();
      const readyReport = updatedList.find((r) => r.id === newReport.id) || newReport;

      // If already ready, download right away
      if (readyReport.status === 'ready' && readyReport.file_url) {
        await reportService.downloadReportFile(readyReport);
        setNotification(`Report "${readyReport.title}" successfully compiled and downloaded!`);
        showToast('Report downloaded successfully!', 'success');
      } else {
        setNotification(`Report generation queued. It will appear in your archive shortly.`);
      }
      setTimeout(() => setNotification(''), 5000);
    } catch (err) {
      console.error('Report compilation error:', err);
      const msg = err.response?.data?.detail || 'Failed to compile report. Please try again.';
      showToast(msg, 'error');
    } finally {
      setIsGenerating(false);
      setGeneratingFormat(null);
    }
  };

  const handleDownload = async (report) => {
    try {
      showToast(`Downloading ${report.title}...`, 'info');
      await reportService.downloadReportFile(report);
      showToast('Download complete!', 'success');
    } catch (err) {
      console.error('Download error:', err);
      showToast('Could not download report file.', 'error');
    }
  };

  const handleDelete = async (reportId) => {
    try {
      await reportService.deleteReport(reportId);
      setReports((prev) => prev.filter((r) => r.id !== reportId));
      showToast('Report deleted from archive.', 'success');
    } catch (err) {
      console.error('Delete error:', err);
      showToast('Could not delete report.', 'error');
    }
  };

  const formatDisplayDate = (dStr) => {
    if (!dStr) return '';
    try {
      const d = new Date(dStr);
      return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    } catch {
      return dStr;
    }
  };

  const getChannelsDisplay = (report) => {
    if (!report.accounts_info || report.accounts_info.length === 0) {
      return 'All Connected Channels';
    }
    return report.accounts_info.map((a) => `@${a.username || a.display_name || a.platform}`).join(', ');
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

        {/* Title & Parameter Grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
              Report Title (Optional)
            </label>
            <input
              type="text"
              placeholder="e.g. Monthly Executive Briefing"
              value={reportTitle}
              onChange={(e) => setReportTitle(e.target.value)}
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            />
          </div>

          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
              Date Interval
            </label>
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
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
              Account Scope
            </label>
            <select
              value={selectedAccount}
              onChange={(e) => setSelectedAccount(e.target.value)}
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            >
              <option value="all">
                All Connected Meta Channels ({accounts.length} Active)
              </option>
              {accounts.map((acc) => (
                <option key={acc.id} value={acc.id}>
                  {acc.platform.toUpperCase()} — @{acc.username || acc.display_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block font-label-md text-label-md text-on-surface font-semibold mb-1">
              Branding Theme
            </label>
            <select
              value={brandingTheme}
              onChange={(e) => setBrandingTheme(e.target.value)}
              className="w-full p-2.5 rounded-lg border border-outline-variant/30 bg-surface-container-lowest text-on-surface font-body-sm text-body-sm focus:outline-none focus:border-primary"
            >
              <option value="white_label">White-label (Lumina Agency Emblem)</option>
              <option value="default">SocialSync Default Branding</option>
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
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={() => {}}
                    className="w-4 h-4 rounded text-primary"
                  />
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
            Generates high-resolution vector PDF &amp; multi-sheet XLSX datasets
          </span>

          <div className="flex items-center gap-2">
            <button
              onClick={() => handleExport('xlsx')}
              disabled={isGenerating}
              className="px-4 py-2 rounded-lg border border-outline-variant/30 hover:bg-surface-container font-label-md text-label-md font-semibold text-on-surface transition-colors flex items-center gap-1.5 cursor-pointer disabled:opacity-60"
            >
              {isGenerating && generatingFormat === 'xlsx' ? (
                <>
                  <span className="material-symbols-outlined text-[18px] animate-spin">progress_activity</span>
                  <span>Compiling...</span>
                </>
              ) : (
                <>
                  <span className="material-symbols-outlined text-[18px] text-tertiary">table_view</span>
                  <span>Export Excel (XLSX)</span>
                </>
              )}
            </button>

            <button
              onClick={() => handleExport('pdf')}
              disabled={isGenerating}
              className="px-5 py-2 rounded-lg bg-primary-container text-on-primary font-label-md text-label-md font-semibold hover:bg-primary transition-all duration-150 shadow-sm flex items-center gap-2 cursor-pointer disabled:opacity-60"
            >
              {isGenerating && generatingFormat === 'pdf' ? (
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
        <div className="p-space-lg border-b border-outline-variant/20 flex items-center justify-between">
          <div>
            <h2 className="font-headline-md text-headline-md text-on-surface font-bold">Recent Export Archive</h2>
            <p className="font-caption text-caption text-on-surface-variant">
              Archived briefings and scheduled deliveries ({reports.length} total)
            </p>
          </div>
          <button
            onClick={fetchReports}
            className="p-2 rounded-lg hover:bg-surface-container text-on-surface-variant hover:text-on-surface transition-colors"
            title="Refresh Archive"
          >
            <span className="material-symbols-outlined text-[18px]">refresh</span>
          </button>
        </div>

        {loading ? (
          <div className="p-12 text-center text-on-surface-variant flex flex-col items-center gap-2">
            <span className="material-symbols-outlined text-3xl animate-spin text-primary">progress_activity</span>
            <p className="font-body-sm text-body-sm">Loading archived reports...</p>
          </div>
        ) : reports.length === 0 ? (
          <div className="p-12 text-center text-on-surface-variant flex flex-col items-center gap-2">
            <span className="material-symbols-outlined text-4xl text-outline-variant">description</span>
            <p className="font-label-md text-label-md font-semibold text-on-surface">No reports generated yet</p>
            <p className="font-caption text-caption text-on-surface-variant max-w-sm">
              Use the Custom Report Builder above to compile your first executive summary or campaign audit.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-outline-variant/20">
            {reports.map((r) => {
              const isPdf = (r.format || 'pdf').toLowerCase() === 'pdf';
              const isReady = r.status === 'ready';
              const isProcessing = r.status === 'queued' || r.status === 'processing';
              const isFailed = r.status === 'failed';

              return (
                <div
                  key={r.id}
                  className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-surface-container-low/40 transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="w-10 h-10 rounded-lg bg-surface-container flex items-center justify-center text-primary flex-shrink-0">
                      <span className="material-symbols-outlined text-[20px]">
                        {isPdf ? 'picture_as_pdf' : 'table_view'}
                      </span>
                    </div>
                    <div className="min-w-0">
                      <p className="font-label-md text-label-md text-on-surface font-bold truncate">
                        {r.title}
                      </p>
                      <p className="font-caption text-caption text-on-surface-variant truncate">
                        {getChannelsDisplay(r)} &bull; {formatDisplayDate(r.created_at)}
                        {r.file_size ? ` &bull; ${r.file_size}` : ''}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 self-end sm:self-center flex-shrink-0">
                    {/* Status Badge */}
                    {isProcessing && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-amber-500/10 text-amber-600 font-label-sm text-[11px] font-semibold">
                        <span className="material-symbols-outlined text-[14px] animate-spin">progress_activity</span>
                        <span>Processing</span>
                      </span>
                    )}
                    {isFailed && (
                      <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-error-container text-error font-label-sm text-[11px] font-semibold">
                        <span className="material-symbols-outlined text-[14px]">error</span>
                        <span>Failed</span>
                      </span>
                    )}

                    <span className="hidden md:inline-block px-2.5 py-0.5 rounded-full bg-surface-container text-on-surface font-label-sm text-label-sm font-semibold uppercase">
                      {r.format || 'pdf'}
                    </span>

                    {/* Download Button */}
                    <button
                      onClick={() => handleDownload(r)}
                      disabled={!isReady}
                      className="px-3 py-1.5 rounded-lg border border-outline-variant/30 hover:bg-surface-container font-label-sm text-label-sm font-semibold flex items-center gap-1 text-on-surface disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
                      title={isReady ? 'Download Report' : 'Generating report...'}
                    >
                      <span className="material-symbols-outlined text-[16px]">download</span>
                      <span>Download</span>
                    </button>

                    {/* Delete Button */}
                    <button
                      onClick={() => handleDelete(r.id)}
                      className="p-1.5 rounded-lg hover:bg-error-container/40 text-on-surface-variant hover:text-error transition-colors cursor-pointer"
                      title="Delete Report"
                    >
                      <span className="material-symbols-outlined text-[17px]">delete</span>
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
