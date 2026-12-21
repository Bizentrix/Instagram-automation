import React, { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../../services/api';
import { contentService } from '../../services/contentService';
import factoryService from '../../services/factoryService';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import GooglePhotosPickerModal from '../../components/factory/GooglePhotosPickerModal';
import CreatorTwinModal from '../../components/factory/CreatorTwinModal';

const STAGES = [
  { id: 'idea', label: '1. Idea & Script', statuses: ['idea', 'script'] },
  { id: 'footage', label: '2. RAW & Edit Bay', statuses: ['footage', 'edited'] },
  { id: 'qc', label: '3. QC Ready', statuses: ['qc_ready'] },
  { id: 'ok', label: '4. Waiting OK / Locked', statuses: ['pending_approval', 'approved'] },
  { id: 'live', label: '5. Scheduled & Posted', statuses: ['scheduled', 'posted', 'learned'] },
];

export default function ContentFactory() {
  const { showToast } = useToast();
  const { accounts, homeSummary, refreshSummary } = useSocialAccounts();
  const [tab, setTab] = useState('pipeline');
  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  // Pipeline state
  const [items, setItems] = useState([]);
  const [loadingItems, setLoadingItems] = useState(true);
  const [newTitle, setNewTitle] = useState('');
  const [newSource, setNewSource] = useState('');
  const [newFormat, setNewFormat] = useState('reel');
  const [activeItem, setActiveItem] = useState(null);
  const [gpOpen, setGpOpen] = useState(false);
  const [busyAction, setBusyAction] = useState('');
  const [safeZone, setSafeZone] = useState(true);
  const [schedDate, setSchedDate] = useState('');
  const [selectedAccounts, setSelectedAccounts] = useState([]);
  const [generatingReel, setGeneratingReel] = useState(false);

  // Trend Radar state
  const [trends, setTrends] = useState([]);
  const [trendQuery, setTrendQuery] = useState('');
  const [scanningTrends, setScanningTrends] = useState(false);

  // Brand Voice sample scripts
  const [voiceSamples, setVoiceSamples] = useState(['', '', '']);
  const [voiceTone, setVoiceTone] = useState('');
  const [voiceAudience, setVoiceAudience] = useState('');
  const [voiceCta, setVoiceCta] = useState('');
  const [savingVoice, setSavingVoice] = useState(false);

  // Weekly Learning Loop
  const [weeklyData, setWeeklyData] = useState(null);
  const [runningWeekly, setRunningWeekly] = useState(false);
  const [newLessonText, setNewLessonText] = useState('');

  // Pro 60s AI Video Studio (Hugging Face / Pexels / Voice + Subtitles)
  const [providersInfo, setProvidersInfo] = useState(null);
  const [proTopic, setProTopic] = useState('');
  const [proStyle, setProStyle] = useState('pixar_story');
  const [proVoice, setProVoice] = useState('en-US-AndrewNeural');
  const [proProvider, setProProvider] = useState('auto');
  const [proTargetSec, setProTargetSec] = useState(65);
  const [proJobs, setProJobs] = useState([]);
  const [activeProJob, setActiveProJob] = useState(null);
  const [proSubmittingId, setProSubmittingId] = useState(null);
  const [proTargetAccounts, setProTargetAccounts] = useState([]);
  const [seriesList, setSeriesList] = useState([]);
  const [selectedSeriesId, setSelectedSeriesId] = useState('');
  const [newSeriesTitle, setNewSeriesTitle] = useState('');
  const [newSeriesCharacter, setNewSeriesCharacter] = useState('');
  const [newAcctProvider, setNewAcctProvider] = useState('huggingface');
  const [newAcctLabel, setNewAcctLabel] = useState('');
  const [newAcctToken, setNewAcctToken] = useState('');
  const [addingAcct, setAddingAcct] = useState(false);
  const [refreshingPool, setRefreshingPool] = useState(false);

  // Claude Autonomous Page Strategist + Google Photos People/Original Video state
  const [strategyAccountId, setStrategyAccountId] = useState('');
  const [loadingStrategy, setLoadingStrategy] = useState(false);
  const [strategyData, setStrategyData] = useState(null);
  const [studioMedia, setStudioMedia] = useState([]);
  const [selectedRefIds, setSelectedRefIds] = useState([]);
  const [personLabel, setPersonLabel] = useState('');
  const [editingMediaId, setEditingMediaId] = useState(null);
  const [editedClipResult, setEditedClipResult] = useState(null);
  const [uploadingStudioClip, setUploadingStudioClip] = useState(false);
  const [creatorAvatars, setCreatorAvatars] = useState([]);
  const [selectedAvatarId, setSelectedAvatarId] = useState('');
  const [twinModalOpen, setTwinModalOpen] = useState(false);
  const [selectedPipelineId, setSelectedPipelineId] = useState('');

  const loadPipeline = async () => {
    setLoadingItems(true);
    try {
      const res = await factoryService.getPipelineItems('all');
      setItems(res.items || []);
      if (activeItem) {
        const refreshed = (res.items || []).find((x) => x.id === activeItem.id);
        if (refreshed) setActiveItem(refreshed);
      }
    } catch {
      showToast('Could not load pipeline items.', 'error');
    } finally {
      setLoadingItems(false);
    }
  };

  const loadTrends = async () => {
    try {
      const res = await factoryService.getTrends('new');
      setTrends(res.trends || []);
    } catch {}
  };

  const loadVoice = async () => {
    try {
      const res = await factoryService.getVoiceSamples();
      const arr = res.sample_scripts || [];
      setVoiceSamples([arr[0] || '', arr[1] || '', arr[2] || '']);
      setVoiceTone(res.tone || '');
      setVoiceAudience(res.target_audience || '');
      setVoiceCta(res.cta_style || '');
    } catch {}
  };

  const loadWeekly = async () => {
    try {
      const res = await factoryService.getWeeklyLoop();
      setWeeklyData(res);
    } catch {}
  };

  const pollRef = useRef(0);

  const watchProJob = async (initialJob) => {
    let job = initialJob;
    const myRun = ++pollRef.current;
    for (let i = 0; i < 400; i += 1) {
      if (!job || job.status === 'completed' || job.status === 'failed') break;
      await new Promise((ok) => setTimeout(ok, 3000));
      if (!mountedRef.current || pollRef.current !== myRun) return;
      try {
        job = await factoryService.getProVideo(job.id);
        if (!mountedRef.current || pollRef.current !== myRun) return;
        // Only refresh the preview panel if the user is still looking at this job;
        // they may have clicked an older render meanwhile.
        const polled = job;
        setActiveProJob((prev) => (prev && prev.id !== polled.id ? prev : polled));
        setProJobs((prev) => [job, ...prev.filter((x) => x.id !== job.id)]);
      } catch {
        // tolerate transient network poll error
      }
    }
    if (!mountedRef.current || pollRef.current !== myRun) return;
    if (job?.status === 'completed') {
      showToast('Animated Reel MP4 ready! Review preview before posting.', 'success');
      loadProStudio();
    } else if (job?.status === 'failed') {
      showToast(job.error || 'Video render failed.', 'error');
    }
  };

  const loadStudioMedia = async () => {
    try {
      const data = await contentService.getMediaFiles('all');
      const list = Array.isArray(data) ? data : (data?.results || data?.media || []);
      setStudioMedia(list.slice(0, 30));
    } catch {}
  };

  const loadProStudio = async (refreshCredits = false) => {
    try {
      const [p, v, s, av] = await Promise.all([
        factoryService.getVideoProviders(refreshCredits),
        factoryService.getProVideos(),
        factoryService.getVideoSeries().catch(() => ({ series: [] })),
        factoryService.getCreatorAvatars().catch(() => ({ avatars: [] })),
      ]);
      setProvidersInfo(p);
      setSeriesList(s.series || []);
      setCreatorAvatars(av.avatars || []);
      const jobs = v.jobs || [];
      setProJobs(jobs);
      if (!activeProJob && jobs.length > 0) {
        setActiveProJob(jobs[0]);
        if (!['completed', 'failed'].includes(jobs[0].status)) {
          watchProJob(jobs[0]);
        }
      }
      loadStudioMedia();
    } catch {}
  };

  useEffect(() => {
    loadPipeline();
    loadTrends();
    loadVoice();
    loadWeekly();
    loadProStudio();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!activeItem) return;
    setSelectedAccounts(
      (activeItem.target_account_ids && activeItem.target_account_ids.length)
        ? activeItem.target_account_ids
        : accounts.slice(0, 2).map((a) => a.id)
    );
    setSchedDate('');
  }, [activeItem?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleCreateIdea = async (e) => {
    e.preventDefault();
    if (!newTitle.trim()) return;
    try {
      const created = await factoryService.createPipelineItem({
        title: newTitle.trim(),
        source_url: newSource.trim(),
        target_format: newFormat,
      });
      setNewTitle('');
      setNewSource('');
      setItems((prev) => [created, ...prev]);
      setActiveItem(created);
      showToast('Added card to Content Pipeline.', 'success');
    } catch (err) {
      showToast(err?.response?.data?.error || 'Could not create idea.', 'error');
    }
  };

  const handleScanTrends = async () => {
    setScanningTrends(true);
    try {
      const res = await factoryService.refreshTrends(trendQuery, 12);
      setTrends(res.trends || []);
      showToast(`Found ${res.added_count || 0} fresh verified trend(s).`, 'success');
    } catch {
      showToast('Could not fetch trends right now.', 'error');
    } finally {
      setScanningTrends(false);
    }
  };

  const handlePromoteTrend = async (trendId) => {
    try {
      const created = await factoryService.promoteTrend(trendId, 'reel');
      setTrends((prev) => prev.filter((t) => t.id !== trendId));
      setItems((prev) => [created, ...prev]);
      setTab('pipeline');
      setActiveItem(created);
      showToast('Promoted to Content Pipeline — ready to write script.', 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not promote trend.', 'error');
    }
  };

  const handleGenerateScript = async (item) => {
    setBusyAction('script');
    try {
      const updated = await factoryService.generateScript(item.id);
      setActiveItem(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      showToast('Generated 3 <12-word hooks + script + [CHECK] items.', 'success');
    } catch {
      showToast('Script generation failed.', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleDirectUploadRaw = async (item, file) => {
    if (!file) return;
    setBusyAction('upload');
    try {
      const fd = new FormData();
      fd.append('file', file);
      const up = await api.post('/api/content/media/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      const updated = await factoryService.updatePipelineItem(item.id, { raw_media_id: up.data.id });
      setActiveItem(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      showToast('RAW video/photo uploaded & attached.', 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Upload failed.', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleRunEditBay = async (item) => {
    setBusyAction('edit');
    try {
      let updated = await factoryService.runEditBay(item.id, {
        edit_options: item.edit_options || {
          trim_silence: true,
          noise_clean: true,
          normalize_audio: true,
          fit_reels_9x16: true,
        },
      });
      setActiveItem(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      if (updated.edit_job_status === 'queued' || updated.edit_job_status === 'processing') {
        showToast('Edit Bay started (silence cut + noise clean + 9:16 fit)...', 'info');
        for (let i = 0; i < 45; i += 1) {
          await new Promise((ok) => setTimeout(ok, 3000));
          if (!mountedRef.current) return;
          try {
            const latest = await api.get(`/api/factory/items/${item.id}/`).then((r) => r.data);
            if (!mountedRef.current) return;
            // Keep unsaved local edits (script/caption/hooks) and don't steal focus from another card.
            setActiveItem((prev) => (prev?.id === latest.id
              ? { ...latest, body_script: prev.body_script, caption: prev.caption, hooks: prev.hooks, fact_checks: prev.fact_checks }
              : prev));
            setItems((prev) => prev.map((x) => (x.id === latest.id ? latest : x)));
            if (latest.edit_job_status === 'completed' || latest.edit_job_status === 'failed') {
              updated = latest;
              break;
            }
          } catch {
            // tolerate transient poll errors
          }
        }
      }
      if (updated.edit_job_status === 'completed') {
        showToast('Edited draft ready in S3!', 'success');
      } else if (updated.edit_job_status === 'failed') {
        showToast(updated.edit_job_error || 'Edit Bay failed.', 'error');
      }
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not start Edit Bay.', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleRunQc = async (item) => {
    setBusyAction('qc');
    try {
      const updated = await factoryService.runQcAudit(item.id);
      setActiveItem(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      showToast(`QC completed: ${updated.qc_status}`, updated.qc_status === 'passed' ? 'success' : 'info');
    } catch (e) {
      showToast(e?.response?.data?.error || 'QC check failed.', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleSaveDraftEdits = async (item) => {
    setBusyAction('save');
    try {
      const updated = await factoryService.updatePipelineItem(item.id, {
        hooks: item.hooks,
        selected_hook_index: item.selected_hook_index,
        body_script: item.body_script,
        caption: item.caption,
        fact_checks: item.fact_checks,
        edit_options: item.edit_options,
      });
      setActiveItem(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      showToast('Pipeline card saved.', 'success');
    } catch {
      showToast('Could not save changes.', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleSubmitForApproval = async (item) => {
    if (!selectedAccounts.length) {
      showToast('Pick at least one target account.', 'error');
      return;
    }
    setBusyAction('submit');
    try {
      const res = await factoryService.submitItemForApproval(item.id, {
        account_ids: selectedAccounts,
        scheduled_time: schedDate || undefined,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      });
      const updated = res.item;
      setActiveItem(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      if (refreshSummary) refreshSummary();
      showToast('Submitted to In-App Approval Queue (Needs Your OK).', 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not submit for approval.', 'error');
    } finally {
      setBusyAction('');
    }
  };

  const handleSaveVoice = async () => {
    setSavingVoice(true);
    try {
      await factoryService.saveVoiceSamples({
        sample_scripts: voiceSamples.filter((s) => s.trim()),
        tone: voiceTone,
        target_audience: voiceAudience,
        cta_style: voiceCta,
      });
      showToast('Brand Voice & sample scripts saved.', 'success');
    } catch {
      showToast('Could not save voice settings.', 'error');
    } finally {
      setSavingVoice(false);
    }
  };

  const handleRunWeekly = async () => {
    setRunningWeekly(true);
    try {
      const res = await factoryService.runWeeklyLoop();
      setWeeklyData(res);
      showToast('Weekly Self-Learning analysis updated.', 'success');
    } catch {
      showToast('Could not run weekly loop.', 'error');
    } finally {
      setRunningWeekly(false);
    }
  };

  const handleAddLesson = async (e) => {
    e.preventDefault();
    if (!newLessonText.trim()) return;
    try {
      await factoryService.addLesson({ lesson_text: newLessonText.trim(), is_active: true });
      setNewLessonText('');
      await loadWeekly();
      showToast('Lesson saved to Script Writer memory.', 'success');
    } catch {
      showToast('Could not add lesson.', 'error');
    }
  };

  return (
    <div className="p-4 sm:p-6 max-w-7xl mx-auto space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-on-surface flex items-center gap-2">
            <span className="material-symbols-outlined text-primary">precision_manufacturing</span>
            AI Content Factory
          </h1>
          <p className="text-sm text-on-surface-variant">
            Trend Radar → 3-Hook Script → Google Photos RAW → FFmpeg Edit Bay &amp; QC → In-App Approval Lock → Weekly Learning Loop
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setGpOpen(true)}
            className="px-3.5 py-2 rounded-xl bg-surface-container-lowest border border-outline-variant/40 text-xs font-bold text-on-surface hover:bg-surface-container flex items-center gap-1.5 cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px] text-primary">photo_camera_back</span>
            Google Photos RAW
          </button>
          <Link
            to="/approvals"
            className="px-3.5 py-2 rounded-xl bg-primary text-on-primary text-xs font-bold flex items-center gap-1.5"
          >
            <span className="material-symbols-outlined text-[18px]">verified_user</span>
            Approvals ({homeSummary?.pending_approvals_count || 0})
          </Link>
        </div>
      </div>

      {/* Navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-outline-variant/30 pb-2">
        {[
          { id: 'pipeline', label: 'Pipeline Kanban', icon: 'view_kanban' },
          { id: 'video_studio', label: '60s AI Video Studio', icon: 'movie_edit' },
          { id: 'trends', label: 'Room 1: Trend Radar', icon: 'trending_up' },
          { id: 'voice', label: 'Voice & Sample Scripts', icon: 'record_voice_over' },
          { id: 'weekly', label: 'Room 7: Weekly Learning Loop', icon: 'psychology' },
        ].map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => setTab(t.id)}
            className={`px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 cursor-pointer transition ${
              tab === t.id
                ? 'bg-primary text-on-primary'
                : 'bg-surface-container-lowest text-on-surface-variant hover:text-on-surface border border-outline-variant/30'
            }`}
          >
            <span className="material-symbols-outlined text-[17px]">{t.icon}</span>
            {t.label}
          </button>
        ))}
      </div>

      {/* TAB 1: PIPELINE KANBAN */}
      {tab === 'pipeline' && (
        <div className="space-y-4">
          <form onSubmit={handleCreateIdea} className="p-3.5 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 flex flex-wrap gap-2 items-center">
            <input
              type="text"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="New Reel/Post idea title..."
              className="flex-1 min-w-[200px] px-3 py-2 rounded-xl bg-surface-container text-sm border border-outline-variant/30"
            />
            <input
              type="url"
              value={newSource}
              onChange={(e) => setNewSource(e.target.value)}
              placeholder="Source link https://... (recommended)"
              className="flex-1 min-w-[220px] px-3 py-2 rounded-xl bg-surface-container text-sm border border-outline-variant/30"
            />
            <select
              value={newFormat}
              onChange={(e) => setNewFormat(e.target.value)}
              className="px-3 py-2 rounded-xl bg-surface-container text-sm border border-outline-variant/30"
            >
              <option value="reel">Reel</option>
              <option value="feed">Feed</option>
              <option value="carousel">Carousel</option>
            </select>
            <button
              type="submit"
              className="px-4 py-2 rounded-xl bg-primary text-on-primary text-sm font-bold cursor-pointer"
            >
              + Add Card
            </button>
          </form>

          {loadingItems ? (
            <p className="text-sm text-on-surface-variant p-6 text-center">Loading pipeline...</p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3">
              {STAGES.map((stage) => {
                const cards = items.filter((it) => stage.statuses.includes(it.status));
                return (
                  <div key={stage.id} className="p-3 rounded-2xl bg-surface-container/50 border border-outline-variant/30 space-y-2.5 min-h-[260px]">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold text-on-surface">{stage.label}</span>
                      <span className="px-2 py-0.5 rounded-full bg-surface-container-highest text-[11px] font-bold">
                        {cards.length}
                      </span>
                    </div>
                    <div className="space-y-2">
                      {cards.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => setActiveItem(c)}
                          className={`w-full text-left p-3 rounded-xl border transition cursor-pointer space-y-1.5 ${
                            activeItem?.id === c.id
                              ? 'bg-primary/10 border-primary'
                              : 'bg-surface-container-lowest border-outline-variant/30 hover:border-primary/50'
                          }`}
                        >
                          <p className="text-[13px] font-bold text-on-surface line-clamp-2">{c.title}</p>
                          <div className="flex flex-wrap gap-1">
                            <span className="px-1.5 py-0.5 rounded bg-surface-container text-[10px] font-semibold uppercase">
                              {c.target_format}
                            </span>
                            {c.raw_media_detail && (
                              <span className="px-1.5 py-0.5 rounded bg-blue-500/15 text-blue-700 dark:text-blue-300 text-[10px] font-semibold">
                                RAW
                              </span>
                            )}
                            {c.edited_media_detail && (
                              <span className="px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-700 dark:text-purple-300 text-[10px] font-semibold">
                                Edited
                              </span>
                            )}
                            {c.qc_status !== 'pending' && (
                              <span className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                                c.qc_status === 'passed' ? 'bg-emerald-500/15 text-emerald-700' : 'bg-amber-500/15 text-amber-700'
                              }`}>
                                QC: {c.qc_status}
                              </span>
                            )}
                          </div>
                        </button>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          {/* Selected Card Workstation */}
          {activeItem && (
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-primary/30 shadow-md space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant/20 pb-3">
                <div>
                  <span className="text-[11px] font-bold uppercase text-primary">Room Workstation · {activeItem.status}</span>
                  <h2 className="text-lg font-bold text-on-surface">{activeItem.title}</h2>
                  {activeItem.source_url && (
                    <a href={activeItem.source_url} target="_blank" rel="noreferrer" className="text-xs text-primary hover:underline">
                      Verified Source: {activeItem.source_url}
                    </a>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => handleSaveDraftEdits(activeItem)}
                    disabled={busyAction === 'save'}
                    className="px-3 py-1.5 rounded-xl bg-surface-container text-xs font-bold cursor-pointer"
                  >
                    Save Card
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveItem(null)}
                    className="px-2.5 py-1.5 rounded-xl text-xs text-on-surface-variant hover:bg-surface-container cursor-pointer"
                  >
                    Close
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
                {/* Left Column: Room 1b Script Studio */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-bold text-on-surface">Room 1b · Script Studio (3 Hooks &lt;12w + Body + [CHECK])</h3>
                    <button
                      type="button"
                      disabled={busyAction === 'script'}
                      onClick={() => handleGenerateScript(activeItem)}
                      className="px-3 py-1.5 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer disabled:opacity-60"
                    >
                      {busyAction === 'script' ? 'Writing...' : 'Generate Script'}
                    </button>
                  </div>

                  {activeItem.hooks?.length > 0 && (
                    <div className="space-y-1.5">
                      <p className="text-xs font-semibold text-on-surface-variant">Pick Hook (&lt;12 words):</p>
                      {activeItem.hooks.map((h, idx) => (
                        <label
                          key={idx}
                          className={`flex items-center justify-between gap-2 p-2.5 rounded-xl border text-xs cursor-pointer ${
                            activeItem.selected_hook_index === idx ? 'border-primary bg-primary/5' : 'border-outline-variant/30'
                          }`}
                        >
                          <div className="flex items-center gap-2">
                            <input
                              type="radio"
                              checked={activeItem.selected_hook_index === idx}
                              onChange={() => setActiveItem({ ...activeItem, selected_hook_index: idx })}
                            />
                            <span className="font-bold uppercase text-[10px] text-primary">{h.type}</span>
                            <span>{h.text}</span>
                          </div>
                          <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                            (h.words || h.text?.split(' ').length || 0) < 12 ? 'bg-emerald-500/15 text-emerald-700' : 'bg-error/15 text-error'
                          }`}>
                            {h.words || h.text?.split(' ').length || 0}w
                          </span>
                        </label>
                      ))}
                    </div>
                  )}

                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Spoken Script + [WHAT THE VIEWER SEES]</label>
                    <textarea
                      rows={7}
                      value={activeItem.body_script || ''}
                      onChange={(e) => setActiveItem({ ...activeItem, body_script: e.target.value })}
                      className="w-full mt-1 p-3 rounded-xl bg-surface-container text-xs font-mono border border-outline-variant/30"
                      placeholder="Click Generate Script or write your 35-60s script..."
                    />
                  </div>

                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Caption &amp; Hashtags</label>
                    <textarea
                      rows={4}
                      value={activeItem.caption || ''}
                      onChange={(e) => setActiveItem({ ...activeItem, caption: e.target.value })}
                      className="w-full mt-1 p-3 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                    />
                  </div>

                  {activeItem.fact_checks?.length > 0 && (
                    <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-1.5">
                      <p className="text-xs font-bold text-amber-800 dark:text-amber-300">Fact Checks ([CHECK])</p>
                      {activeItem.fact_checks.map((fc, idx) => (
                        <label key={idx} className="flex items-start gap-2 text-xs cursor-pointer">
                          <input
                            type="checkbox"
                            checked={fc.status === 'verified'}
                            onChange={(e) => {
                              const next = [...activeItem.fact_checks];
                              next[idx] = { ...fc, status: e.target.checked ? 'verified' : 'pending' };
                              setActiveItem({ ...activeItem, fact_checks: next });
                            }}
                          />
                          <span className={fc.status === 'verified' ? 'line-through opacity-70' : ''}>{fc.claim}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </div>

                {/* Right Column: Rooms 2-5 RAW Google Photos + Edit Bay + QC + Submit OK */}
                <div className="space-y-4">
                  <div className="p-3.5 rounded-xl bg-surface-container/60 border border-outline-variant/30 space-y-2.5">
                    <h3 className="text-sm font-bold text-on-surface">Room 2 · RAW Footage In</h3>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => setGpOpen(true)}
                        className="px-3 py-2 rounded-xl bg-primary text-on-primary text-xs font-bold flex items-center gap-1.5 cursor-pointer"
                      >
                        <span className="material-symbols-outlined text-[17px]">photo_camera_back</span>
                        Select Photos &amp; Videos (Google Photos RAW)
                      </button>
                      <label className="px-3 py-2 rounded-xl bg-surface-container-lowest border border-outline-variant/40 text-xs font-bold cursor-pointer hover:bg-surface-container">
                        {busyAction === 'upload' ? 'Uploading...' : 'Upload Local Clip'}
                        <input
                          type="file"
                          accept="video/*,image/*"
                          className="hidden"
                          onChange={(e) => handleDirectUploadRaw(activeItem, e.target.files?.[0])}
                        />
                      </label>
                    </div>
                    {activeItem.raw_media_detail && (
                      <p className="text-xs text-emerald-700 dark:text-emerald-300 font-semibold">
                        RAW Attached: {activeItem.raw_media_detail.filename} ({activeItem.raw_media_detail.duration || activeItem.raw_media_detail.dimensions})
                      </p>
                    )}
                  </div>

                  {/* Rooms 3 & 4: Edit Bay + Sound Booth */}
                  <div className="p-3.5 rounded-xl bg-surface-container/60 border border-outline-variant/30 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-bold text-on-surface">Rooms 3 &amp; 4 · FFmpeg Edit Bay &amp; Sound Booth</h3>
                      <button
                        type="button"
                        disabled={!activeItem.raw_media_detail || busyAction === 'edit'}
                        onClick={() => handleRunEditBay(activeItem)}
                        className="px-3 py-1.5 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer disabled:opacity-50"
                      >
                        {busyAction === 'edit' ? 'Editing...' : 'Auto-Edit Video'}
                      </button>
                    </div>
                    <div className="grid grid-cols-2 gap-1.5 text-xs">
                      {[
                        ['trim_silence', 'Auto-cut dead silence'],
                        ['noise_clean', 'Room noise & pop clean'],
                        ['normalize_audio', 'Loudness level (-14 LUFS)'],
                        ['fit_reels_9x16', 'Fit 9:16 Reels (1080x1920)'],
                      ].map(([k, lbl]) => {
                        const opts = activeItem.edit_options || {};
                        const checked = opts[k] !== undefined ? opts[k] : true;
                        return (
                          <label key={k} className="flex items-center gap-1.5 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) =>
                                setActiveItem({
                                  ...activeItem,
                                  edit_options: { ...opts, [k]: e.target.checked },
                                })
                              }
                            />
                            <span>{lbl}</span>
                          </label>
                        );
                      })}
                    </div>

                    {(activeItem.edited_media_detail || activeItem.raw_media_detail) && (
                      <div className="relative rounded-xl overflow-hidden bg-black aspect-[9/16] max-h-64 mx-auto">
                        <video
                          src={(activeItem.edited_media_detail || activeItem.raw_media_detail).file_url}
                          controls
                          className="w-full h-full object-contain"
                        />
                        {safeZone && (
                          <div className="pointer-events-none absolute inset-0 border border-dashed border-amber-400/70">
                            <div className="absolute right-1 bottom-14 w-9 h-32 rounded bg-red-500/30 border border-red-400 text-[8px] text-white flex items-center justify-center text-center">
                              IG UI
                            </div>
                            <div className="absolute left-2 right-12 bottom-2 h-12 rounded bg-red-500/30 border border-red-400 text-[9px] text-white flex items-center justify-center">
                              Caption Zone
                            </div>
                          </div>
                        )}
                        <button
                          type="button"
                          onClick={() => setSafeZone((s) => !s)}
                          className="absolute top-2 right-2 px-2 py-0.5 rounded bg-black/70 text-white text-[10px] cursor-pointer"
                        >
                          {safeZone ? 'Hide Safe Zone' : 'Show Safe Zone'}
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Room 3 QC Audit */}
                  <div className="p-3.5 rounded-xl bg-surface-container/60 border border-outline-variant/30 space-y-2">
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-bold text-on-surface">Room 3 · Listen &amp; Look QC Gate</h3>
                      <button
                        type="button"
                        disabled={(!activeItem.raw_media_detail && !activeItem.edited_media_detail) || busyAction === 'qc'}
                        onClick={() => handleRunQc(activeItem)}
                        className="px-3 py-1.5 rounded-xl bg-surface-container-lowest border border-outline-variant/40 text-xs font-bold cursor-pointer"
                      >
                        {busyAction === 'qc' ? 'Auditing...' : 'Run Pre-Flight QC'}
                      </button>
                    </div>
                    {activeItem.qc_report && (activeItem.qc_report.look || activeItem.qc_report.listen) && (
                      <div className="space-y-1 text-[11.5px]">
                        {[...(activeItem.qc_report.look || []), ...(activeItem.qc_report.listen || [])].map((c, idx) => (
                          <div key={idx} className="flex items-center justify-between gap-2">
                            <span className="font-medium">{c.name}: <span className="text-on-surface-variant font-normal">{c.detail}</span></span>
                            <span className={`px-1.5 py-0.5 rounded font-bold uppercase text-[10px] ${
                              c.status === 'pass' ? 'bg-emerald-500/15 text-emerald-700' : c.status === 'warn' ? 'bg-amber-500/15 text-amber-700' : 'bg-error/15 text-error'
                            }`}>{c.status}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Room 5 Submit for In-App OK */}
                  <div className="p-3.5 rounded-xl bg-primary/5 border border-primary/25 space-y-2.5">
                    <h3 className="text-sm font-bold text-on-surface">Room 5 · Submit for In-App OK</h3>
                    <div className="flex flex-wrap gap-1.5">
                      {accounts.map((acc) => {
                        const checked = selectedAccounts.includes(acc.id);
                        return (
                          <button
                            key={acc.id}
                            type="button"
                            onClick={() =>
                              setSelectedAccounts((prev) =>
                                checked ? prev.filter((x) => x !== acc.id) : [...prev, acc.id]
                              )
                            }
                            className={`px-2.5 py-1 rounded-lg text-xs font-semibold cursor-pointer border ${
                              checked ? 'bg-primary text-on-primary border-primary' : 'bg-surface-container-lowest border-outline-variant/40'
                            }`}
                          >
                            {acc.platform}: @{String(acc.username || '').replace(/^@/, '')}
                          </button>
                        );
                      })}
                    </div>
                    <div className="flex flex-wrap gap-2 items-center">
                      <input
                        type="datetime-local"
                        value={schedDate}
                        onChange={(e) => setSchedDate(e.target.value)}
                        className="px-2.5 py-1.5 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                      />
                      <button
                        type="button"
                        disabled={busyAction === 'submit'}
                        onClick={() => handleSubmitForApproval(activeItem)}
                        className="flex-1 py-2 px-4 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 cursor-pointer"
                      >
                        {busyAction === 'submit' ? 'Submitting...' : 'Submit for In-App Approval'}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 2: TREND RADAR */}
      {tab === 'trends' && (
        <div className="space-y-4">
          <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 flex flex-wrap gap-2 items-center">
            <input
              type="text"
              value={trendQuery}
              onChange={(e) => setTrendQuery(e.target.value)}
              placeholder="Optional niche keyword (e.g. AI Agents, SaaS, Fintech)..."
              className="flex-1 min-w-[240px] px-3 py-2 rounded-xl bg-surface-container text-sm border border-outline-variant/30"
            />
            <button
              type="button"
              disabled={scanningTrends}
              onClick={handleScanTrends}
              className="px-4 py-2 rounded-xl bg-primary text-on-primary text-sm font-bold cursor-pointer disabled:opacity-60 flex items-center gap-1.5"
            >
              <span className="material-symbols-outlined text-[18px]">radar</span>
              {scanningTrends ? 'Scanning Google News + HN...' : 'Scan Trends Now'}
            </button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {trends.map((t) => (
              <div key={t.id} className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-2.5 flex flex-col justify-between">
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="px-2.5 py-0.5 rounded-full bg-primary/15 text-primary text-xs font-bold">
                      Score {t.score}/100 · {t.score_breakdown?.velocity_multiplier || '1.0x'}
                    </span>
                    <span className="text-[11px] text-on-surface-variant">{t.source_name} · {t.site_count} site(s)</span>
                  </div>
                  <h3 className="text-[15px] font-bold text-on-surface">{t.title}</h3>
                  {t.summary && <p className="text-xs text-on-surface-variant line-clamp-2">{t.summary}</p>}
                  <a href={t.source_url} target="_blank" rel="noreferrer" className="text-[11.5px] text-primary hover:underline block truncate">
                    {t.source_url}
                  </a>
                </div>
                <div className="flex items-center gap-2 pt-2 border-t border-outline-variant/20">
                  <button
                    type="button"
                    onClick={() => handlePromoteTrend(t.id)}
                    className="flex-1 py-2 px-3 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer"
                  >
                    Draft Reel Idea
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      await factoryService.dismissTrend(t.id);
                      setTrends((prev) => prev.filter((x) => x.id !== t.id));
                    }}
                    className="py-2 px-3 rounded-xl bg-surface-container text-xs font-semibold cursor-pointer"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* TAB 3: BRAND VOICE & SAMPLE SCRIPTS */}
      {tab === 'voice' && (
        <div className="max-w-3xl p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-4">
          <div>
            <h2 className="text-lg font-bold text-on-surface">Creator Voice Cloning (2–3 Past Scripts)</h2>
            <p className="text-xs text-on-surface-variant">
              Paste 2 or 3 of your real scripts below. Room 1b uses them alongside your Brand Voice and Room 7 Lessons so every new script sounds like you.
            </p>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <input
              type="text"
              value={voiceTone}
              onChange={(e) => setVoiceTone(e.target.value)}
              placeholder="Tone (e.g. Direct & practical)"
              className="px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
            />
            <input
              type="text"
              value={voiceAudience}
              onChange={(e) => setVoiceAudience(e.target.value)}
              placeholder="Target audience"
              className="px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
            />
            <input
              type="text"
              value={voiceCta}
              onChange={(e) => setVoiceCta(e.target.value)}
              placeholder="CTA style (e.g. Save & DM)"
              className="px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
            />
          </div>
          {voiceSamples.map((val, idx) => (
            <div key={idx}>
              <label className="text-xs font-semibold text-on-surface-variant">Past Script Sample #{idx + 1}</label>
              <textarea
                rows={4}
                value={val}
                onChange={(e) => {
                  const next = [...voiceSamples];
                  next[idx] = e.target.value;
                  setVoiceSamples(next);
                }}
                placeholder="Paste a real Reel script you performed well on..."
                className="w-full mt-1 p-3 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
              />
            </div>
          ))}
          <button
            type="button"
            disabled={savingVoice}
            onClick={handleSaveVoice}
            className="px-5 py-2.5 rounded-xl bg-primary text-on-primary text-sm font-bold cursor-pointer"
          >
            {savingVoice ? 'Saving...' : 'Save Voice & Sample Scripts'}
          </button>
        </div>
      )}

      {/* TAB 4: WEEKLY SELF-LEARNING LOOP */}
      {tab === 'weekly' && (
        <div className="space-y-4">
          <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-bold text-on-surface">Weekly Self-Learning Loop (Times Your Average)</h2>
              <p className="text-xs text-on-surface-variant">
                Benchmarks Reels against your own baseline (Strong &gt;= 1.5x). Lessons activate automatically in Script Studio after &gt;= 3 supporting posts.
              </p>
            </div>
            <button
              type="button"
              disabled={runningWeekly}
              onClick={handleRunWeekly}
              className="px-4 py-2 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer"
            >
              {runningWeekly ? 'Analyzing...' : 'Run Weekly Learning Check'}
            </button>
          </div>

          {weeklyData?.live && (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30">
                <p className="text-xs text-on-surface-variant font-bold">Your Baseline Reach</p>
                <p className="text-2xl font-bold text-on-surface mt-1">{weeklyData.live.baseline_avg_reach}</p>
                <p className="text-[11px] text-on-surface-variant">{weeklyData.live.reels_analyzed} post(s) analyzed</p>
              </div>
              <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30">
                <p className="text-xs text-on-surface-variant font-bold">Baseline Engagement</p>
                <p className="text-2xl font-bold text-on-surface mt-1">{weeklyData.live.baseline_avg_engagement}</p>
              </div>
              <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30">
                <p className="text-xs text-on-surface-variant font-bold">Personal Best Posting Slot</p>
                <p className="text-base font-bold text-on-surface mt-1">
                  {weeklyData.live.best_time_recommendation
                    ? `${weeklyData.live.best_time_recommendation.weekday} ${weeklyData.live.best_time_recommendation.time}`
                    : 'Need more post history'}
                </p>
              </div>
            </div>
          )}

          {/* Lessons Memory */}
          <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-3">
            <h3 className="text-sm font-bold text-on-surface">Proven Lessons Memory (Fed Into Script Writer)</h3>
            <form onSubmit={handleAddLesson} className="flex gap-2">
              <input
                type="text"
                value={newLessonText}
                onChange={(e) => setNewLessonText(e.target.value)}
                placeholder="Add manual rule (e.g. Open with screen recording result in first 2s)..."
                className="flex-1 px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
              />
              <button type="submit" className="px-4 py-2 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer">
                Add Lesson
              </button>
            </form>
            <div className="space-y-2">
              {(weeklyData?.lessons || []).map((ls) => (
                <div key={ls.id} className="p-3 rounded-xl bg-surface-container/60 flex items-center justify-between gap-3">
                  <div>
                    <p className="text-xs font-semibold text-on-surface">{ls.lesson_text}</p>
                    <p className="text-[11px] text-on-surface-variant">
                      Focus: {ls.metric_focus} · Evidence: {ls.evidence_count} Reel(s) {ls.threshold_met ? '(>=3 threshold met)' : '(<3 waiting)'}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={async () => {
                      await factoryService.toggleLesson(ls.id, !ls.is_active);
                      await loadWeekly();
                    }}
                    className={`px-3 py-1 rounded-lg text-[11px] font-bold cursor-pointer ${
                      ls.is_active ? 'bg-emerald-600 text-white' : 'bg-surface-container-highest text-on-surface-variant'
                    }`}
                  >
                    {ls.is_active ? 'Active in Prompts' : 'Paused'}
                  </button>
                </div>
              ))}
            </div>
          </div>

          {weeklyData?.live?.posts?.length > 0 && (
            <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="border-b border-outline-variant/30 text-on-surface-variant">
                    <th className="py-2 pr-3">Post</th>
                    <th className="py-2 pr-3">Reach</th>
                    <th className="py-2 pr-3">Multiplier</th>
                    <th className="py-2 pr-3">Verdict</th>
                    <th className="py-2">Action Map</th>
                  </tr>
                </thead>
                <tbody>
                  {weeklyData.live.posts.map((p) => (
                    <tr key={p.post_id} className="border-b border-outline-variant/20">
                      <td className="py-2 pr-3 font-semibold">{p.title}</td>
                      <td className="py-2 pr-3">{p.reach}</td>
                      <td className="py-2 pr-3 font-bold">{p.multiplier}x</td>
                      <td className="py-2 pr-3">
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          p.verdict === 'Strong' ? 'bg-emerald-500/15 text-emerald-700' : p.verdict === 'Needs Work' ? 'bg-error/15 text-error' : 'bg-surface-container'
                        }`}>{p.verdict}</span>
                      </td>
                      <td className="py-2 text-on-surface-variant">{p.action_tip}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB: PRO 60s AI VIDEO STUDIO */}
      {tab === 'video_studio' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-7 space-y-4">
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-4">
              <div>
                <h2 className="text-lg font-bold text-on-surface flex items-center gap-2">
                  <span className="material-symbols-outlined text-primary">movie_edit</span>
                  Multi-Scene Narrated AI Reel &amp; Episode Studio
                </h2>
                <p className="text-xs text-on-surface-variant mt-0.5">
                  Renders fast-cut 14–24 scene animated stories (~4.5s per visual beat) with optional Episode 1 → Episode N continuity, multi-account Hugging Face auto-failover, neural voiceover, and clean lower-third subtitles.
                </p>
              </div>

              {/* Episodic Storytelling Series & Continuity Selector */}
              {(() => {
                const activeSeriesObj = seriesList.find((sr) => String(sr.id) === String(selectedSeriesId));
                return (
                  <div className="p-3.5 rounded-xl bg-surface-container border border-outline-variant/30 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="text-xs font-bold text-on-surface flex items-center gap-1.5">
                        <span className="material-symbols-outlined text-[16px] text-primary">auto_stories</span>
                        Story Continuity Mode
                      </label>
                      {activeSeriesObj && (
                        <span className="px-2 py-0.5 rounded-full bg-primary/15 text-primary text-[11px] font-bold">
                          Next: Episode {(activeSeriesObj.episodes_count || 0) + 1}
                        </span>
                      )}
                    </div>
                    <select
                      value={selectedSeriesId}
                      onChange={(e) => setSelectedSeriesId(e.target.value)}
                      className="w-full px-3 py-2 rounded-xl bg-surface-container-lowest text-xs border border-outline-variant/30"
                    >
                      <option value="">Standalone Story Reel (Single Episode)</option>
                      <option value="__new__">+ Start a New Episodic Series (Episode 1 → 2 → 3...)</option>
                      {seriesList.map((sr) => (
                        <option key={sr.id} value={String(sr.id)}>
                          Series: {sr.title} ({sr.episodes_count || 0} episode{sr.episodes_count === 1 ? '' : 's'} — Create Ep {(sr.episodes_count || 0) + 1})
                        </option>
                      ))}
                    </select>

                    {selectedSeriesId === '__new__' && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                        <input
                          type="text"
                          value={newSeriesTitle}
                          onChange={(e) => setNewSeriesTitle(e.target.value)}
                          placeholder="Series Title (e.g. The Silent Builder)"
                          className="px-3 py-2 rounded-xl bg-surface-container-lowest text-xs border border-outline-variant/30"
                        />
                        <input
                          type="text"
                          value={newSeriesCharacter}
                          onChange={(e) => setNewSeriesCharacter(e.target.value)}
                          placeholder="Main Character Look (optional — auto-locked from Ep 1)"
                          className="px-3 py-2 rounded-xl bg-surface-container-lowest text-xs border border-outline-variant/30"
                        />
                      </div>
                    )}

                    {activeSeriesObj && (
                      <div className="text-[11px] space-y-1.5 pt-1 text-on-surface-variant">
                        {activeSeriesObj.last_cliffhanger && (
                          <div className="p-2 rounded-lg bg-surface-container-lowest border border-outline-variant/30">
                            <strong className="text-on-surface">Continuing from previous episode:</strong> {activeSeriesObj.last_cliffhanger}
                          </div>
                        )}
                        {(activeSeriesObj.episodes_summary || []).length > 0 && (
                          <div className="flex flex-wrap gap-1.5">
                            {activeSeriesObj.episodes_summary.map((ep) => (
                              <span key={ep.id} className="px-2 py-0.5 rounded-md bg-surface-container-lowest border border-outline-variant/30 font-semibold">
                                Ep {ep.episode_number}: {ep.status}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })()}

              <div className="space-y-3">
                {/* Realistic AI Creator Twin (Camera Face + Cloned Voice Lip-Sync) */}
                <div className="p-3 rounded-xl bg-primary/5 border border-primary/25 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-bold text-on-surface flex items-center gap-1.5">
                        <span className="material-symbols-outlined text-[16px] text-primary">record_voice_over</span>
                        AI Creator Twin (Record Face + Voice → Realistic Talking Reels)
                      </p>
                      <p className="text-[11px] text-on-surface-variant">
                        Record a live camera video or pick a talking clip to build your digital Twin (e.g. Harsha). Then generate any storytelling Reel or custom script as that person!
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => setTwinModalOpen(true)}
                      className="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-[11px] font-bold cursor-pointer flex items-center gap-1"
                    >
                      <span className="material-symbols-outlined text-[15px]">videocam</span>
                      + Record Face &amp; Voice Twin
                    </button>
                  </div>
                  {creatorAvatars.length > 0 && (
                    <div className="flex flex-wrap gap-2 pt-1">
                      {creatorAvatars.map((av) => {
                        const isSel = String(selectedAvatarId) === String(av.id);
                        return (
                          <div
                            key={av.id}
                            className={`inline-flex items-center gap-2 px-2.5 py-1.5 rounded-xl border text-xs ${isSel ? 'bg-emerald-500/15 border-emerald-500 text-on-surface font-bold' : 'bg-surface-container-lowest border-outline-variant/30 text-on-surface-variant'}`}
                          >
                            <button
                              type="button"
                              onClick={() => {
                                if (isSel) {
                                  setSelectedAvatarId('');
                                } else {
                                  setSelectedAvatarId(String(av.id));
                                  setProStyle('talking_avatar');
                                  if (!personLabel.trim()) {
                                    setPersonLabel(av.role_title ? `${av.name} · ${av.role_title}` : av.name);
                                  }
                                  showToast(`Selected "${av.name}" AI Twin — switched style to Talking Twin Avatar!`, 'success');
                                }
                              }}
                              className="flex items-center gap-2 cursor-pointer text-left"
                            >
                              {av.face_image_detail?.file_url ? (
                                <img src={av.face_image_detail.file_url} alt={av.name} className="w-7 h-7 rounded-full object-cover border border-outline-variant/40" />
                              ) : (
                                <span className="material-symbols-outlined text-[18px] text-primary">person</span>
                              )}
                              <div>
                                <div className="text-[11px] font-bold text-on-surface leading-tight">
                                  {isSel ? '✓ ' : ''}{av.name} {av.role_title ? `· ${av.role_title}` : ''}
                                </div>
                                <div className="text-[9.5px] text-on-surface-variant">
                                  {av.elevenlabs_voice_id ? 'ElevenLabs Cloned' : 'F5-TTS Voice Twin'} · {av.face_image ? 'Face Ready' : 'Clip Ready'}
                                </div>
                              </div>
                            </button>
                            <button
                              type="button"
                              title="Delete Twin"
                              onClick={async () => {
                                if (!window.confirm(`Remove "${av.name}" AI Twin?`)) return;
                                await factoryService.deleteCreatorAvatar(av.id);
                                setCreatorAvatars((prev) => prev.filter((x) => x.id !== av.id));
                                if (String(selectedAvatarId) === String(av.id)) setSelectedAvatarId('');
                              }}
                              className="text-[11px] text-error hover:underline cursor-pointer px-1"
                            >
                              ×
                            </button>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className="p-3 rounded-xl bg-surface-container/60 border border-outline-variant/30 space-y-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-xs font-bold text-on-surface flex items-center gap-1.5">
                        <span className="material-symbols-outlined text-[16px] text-primary">photo_camera_back</span>
                        Google Photos · Select People Photos &amp; Original Videos
                      </p>
                      <p className="text-[11px] text-on-surface-variant">
                        Import from Google Photos (use People &amp; Albums inside Picker) or upload directly — select People to animate into Veo/After Effects Reels, or auto-edit original clips to 9:16.
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      <button
                        type="button"
                        onClick={() => { setActiveItem(null); setGpOpen(true); }}
                        className="px-2.5 py-1.5 rounded-lg bg-primary text-on-primary text-[11px] font-bold cursor-pointer flex items-center gap-1"
                      >
                        <span className="material-symbols-outlined text-[15px]">photo_library</span>
                        Google Photos
                      </button>
                      <label className="px-2.5 py-1.5 rounded-lg bg-surface-container-lowest border border-outline-variant/30 text-[11px] font-bold cursor-pointer hover:bg-surface-container">
                        {uploadingStudioClip ? 'Uploading...' : '+ Upload Photo/Video'}
                        <input
                          type="file"
                          accept="image/*,video/*"
                          className="hidden"
                          onChange={async (e) => {
                            const f = e.target.files?.[0];
                            if (!f) return;
                            setUploadingStudioClip(true);
                            try {
                              await contentService.uploadMedia(f, f.name, 'studio');
                              await loadStudioMedia();
                              showToast('Uploaded to Studio Library!', 'success');
                            } catch {
                              showToast('Upload failed.', 'error');
                            } finally {
                              setUploadingStudioClip(false);
                            }
                          }}
                        />
                      </label>
                    </div>
                  </div>

                  {/* Select People Photos for Video Generation */}
                  {studioMedia.some((m) => m.file_type === 'image') && (
                    <div className="space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11px] font-bold text-on-surface">
                          Select People Photos ({selectedRefIds.length}/10 Photos &amp; Clips selected for Montage/Veo)
                        </span>
                        <input
                          type="text"
                          value={personLabel}
                          onChange={(e) => setPersonLabel(e.target.value)}
                          placeholder="Person Name / Role (e.g. Harsha · Founder)"
                          className="px-2.5 py-1 rounded-lg bg-surface-container-lowest text-[11px] border border-outline-variant/30 w-60"
                        />
                      </div>
                      <div className="flex gap-2 overflow-x-auto pb-1">
                        {studioMedia.filter((m) => m.file_type === 'image').slice(0, 12).map((img) => {
                          const sel = selectedRefIds.includes(img.id);
                          return (
                            <button
                              key={img.id}
                              type="button"
                              onClick={() => setSelectedRefIds((prev) => (sel ? prev.filter((x) => x !== img.id) : [...prev.slice(-9), img.id]))}
                              className={`relative shrink-0 w-14 h-14 rounded-lg overflow-hidden border-2 cursor-pointer ${sel ? 'border-emerald-500 ring-2 ring-emerald-500/40' : 'border-outline-variant/30'}`}
                              title={img.filename}
                            >
                              <img src={img.thumbnail_url || img.file_url} alt={img.filename} className="w-full h-full object-cover" />
                              {sel && (
                                <span className="absolute top-0.5 right-0.5 w-4 h-4 rounded-full bg-emerald-500 text-white text-[10px] font-bold flex items-center justify-center">✓</span>
                              )}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Auto-Edit Selected Original Videos */}
                  {studioMedia.some((m) => m.file_type === 'video') && (
                    <div className="space-y-1.5 pt-1 border-t border-outline-variant/20">
                      <span className="text-[11px] font-bold text-on-surface">
                        Original Raw Videos (Auto-Edit Silence, Noise, 9:16 Reels + Groq Whisper Captions)
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {studioMedia.filter((m) => m.file_type === 'video').slice(0, 6).map((vid) => {
                          const vidSel = selectedRefIds.includes(vid.id);
                          return (
                            <div key={vid.id} className="inline-flex items-center rounded-lg bg-surface-container-lowest border border-outline-variant/30 overflow-hidden">
                              <button
                                type="button"
                                onClick={() => setSelectedRefIds((prev) => (vidSel ? prev.filter((x) => x !== vid.id) : [...prev.slice(-9), vid.id]))}
                                className={`px-2 py-1 text-[10.5px] font-bold cursor-pointer ${vidSel ? 'bg-emerald-500 text-white' : 'hover:bg-primary/10 text-on-surface-variant'}`}
                                title="Include this raw clip inside multi-scene AI Montage"
                              >
                                {vidSel ? '✓ Montage' : '+ Montage'}
                              </button>
                              <button
                                type="button"
                                disabled={editingMediaId === vid.id}
                                onClick={async () => {
                                  setEditingMediaId(vid.id);
                                  try {
                                    const res = await factoryService.autoEditMedia(vid.id, { trim_silence: true, noise_clean: true, normalize_audio: true, fit_reels_9x16: true });
                                    const it = res.item;
                                    if (it?.edited_media_detail) {
                                      setEditedClipResult(it);
                                      showToast('Original video auto-edited & ready!', 'success');
                                    } else {
                                      showToast('Auto-editing original video in background — check Pipeline in a moment.', 'info');
                                      loadPipeline();
                                    }
                                  } catch (e) {
                                    showToast(e?.response?.data?.error || 'Could not edit original video.', 'error');
                                  } finally {
                                    setEditingMediaId(null);
                                  }
                                }}
                                className="px-2.5 py-1 border-l border-outline-variant/30 text-[11px] font-semibold hover:bg-primary/10 cursor-pointer flex items-center gap-1 disabled:opacity-50"
                              >
                                <span className="material-symbols-outlined text-[14px] text-primary">movie_edit</span>
                                {editingMediaId === vid.id ? 'Editing...' : `Auto-Edit: ${(vid.filename || `Video #${vid.id}`).slice(0, 20)}`}
                              </button>
                            </div>
                          );
                        })}
                      </div>
                      {editedClipResult?.edited_media_detail && (
                        <div className="p-2 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex flex-wrap items-center justify-between gap-2 text-xs">
                          <span className="font-bold text-emerald-800">
                            Edited Ready: {editedClipResult.edited_media_detail.filename} ({editedClipResult.edited_media_detail.dimensions})
                          </span>
                          <a href={editedClipResult.edited_media_detail.file_url} target="_blank" rel="noreferrer" className="text-primary font-bold underline">
                            Open Edited Video ↗
                          </a>
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {items.some((it) => (it.body_script || '').trim().length > 0) && (
                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Attach Saved Pipeline Script (Optional · Uses exact lines)</label>
                    <select
                      value={selectedPipelineId}
                      onChange={(e) => {
                        const val = e.target.value;
                        setSelectedPipelineId(val);
                        const found = items.find((x) => String(x.id) === val);
                        if (found && !proTopic.trim()) setProTopic(found.title || '');
                      }}
                      className="w-full mt-1 px-2.5 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                    >
                      <option value="">-- Generate fresh script from Topic Prompt below --</option>
                      {items.filter((it) => (it.body_script || '').trim()).map((it) => (
                        <option key={it.id} value={String(it.id)}>Script: {it.title}</option>
                      ))}
                    </select>
                  </div>
                )}

                <div>
                  <label className="text-xs font-semibold text-on-surface-variant">Topic or Reel Prompt</label>
                  <textarea
                    rows={3}
                    value={proTopic}
                    onChange={(e) => setProTopic(e.target.value)}
                    placeholder="e.g. 5 AI tools that save software founders 10 hours a week in 2026"
                    className="w-full mt-1 p-3 rounded-xl bg-surface-container text-sm border border-outline-variant/30"
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Story Visual Style</label>
                    <select
                      value={proStyle}
                      onChange={(e) => setProStyle(e.target.value)}
                      className="w-full mt-1 px-2.5 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                    >
                      {(providersInfo?.styles || [
                        { id: 'talking_avatar', label: '★ Realistic Talking Twin Avatar (Camera Face + Voice Lip-Sync)' },
                        { id: 'hybrid_director', label: '★ Hybrid Montage Director (Your Photos + Raw Clips + Dark UI)' },
                        { id: 'dark_ui_avatar', label: 'Dark Tech UI + 2D Avatar Explainer (IG Viral Style)' },
                        { id: 'pixar_story', label: '3D Pixar Storytelling (Sample-Abaa)' },
                        { id: 'cinematic_doc', label: '35mm IMAX Cinematic Documentary' },
                        { id: 'anime_studio', label: 'Makoto Shinkai / Ghibli Anime Cinema' },
                        { id: 'tech_modern', label: 'Futuristic Tech & AI Documentary' },
                      ]).map((st) => (
                        <option key={st.id} value={st.id}>{st.label}</option>
                      ))}
                    </select>
                    {proStyle === 'talking_avatar' && (
                      <p className="text-[10.5px] text-emerald-700 font-semibold mt-1">
                        Uses your captured AI Twin face + cloned/studio voice with SadTalker / EchoMimic / Hallo2 lip-sync.
                      </p>
                    )}
                    {proStyle === 'hybrid_director' && (
                      <p className="text-[10.5px] text-emerald-700 font-semibold mt-1">
                        Alternates your fullscreen Google Photos, raw .MOV clips &amp; Dark Tech UI explainer cards seamlessly.
                      </p>
                    )}
                    {proStyle === 'dark_ui_avatar' && (
                      <p className="text-[10.5px] text-emerald-700 font-semibold mt-1">
                        Dark engineering grid + glowing neon lime UI cards + talking 2D creator avatar + Figma word-box subtitles (0 HF credits).
                      </p>
                    )}
                  </div>
                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Open-Source AI Engine</label>
                    <select
                      value={proProvider}
                      onChange={(e) => setProProvider(e.target.value)}
                      className="w-full mt-1 px-2.5 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                    >
                      {(providersInfo?.providers || [
                        { id: 'auto', label: 'Auto Best Stack (Gemini Veo + ElevenLabs + fal.ai + Replicate + Wan 2.2 + Pexels HD)' },
                        { id: 'gemini_veo', label: 'Google Gemini Veo AI Video + Imagen (Uses Connected Gemini Keys)' },
                        { id: 'fal_ai', label: 'fal.ai Cloud GPU Video (Wan 2.2 / Kling / LTX-Video API)' },
                        { id: 'replicate', label: 'Replicate AI Video (Wan 2.2 Fast / Minimax Hailuo API)' },
                        { id: 'pollinations_flux', label: 'Credit-Saver AI Video + Keyframes (Pollinations Sana + ZeroGPU Video Fleet)' },
                        { id: 'ai_horde', label: 'AI Horde Community GPUs + Multi-Model Video Animation' },
                        { id: 'wikimedia', label: 'Wikimedia Commons Open CC Video + Motion (Zero Credits)' },
                        { id: 'huggingface', label: 'Hugging Face Multi-Account Video Fleet (Wan 2.2 / Hunyuan 1.5 / CogVideoX / LTX)' },
                        { id: 'pexels', label: 'Pexels & Pixabay HD Vertical Stock B-Roll' },
                        { id: 'motion_ai', label: 'Cinema Gradient + Voice + Clean Subtitles (Instant)' },
                      ]).map((p) => (
                        <option key={p.id} value={p.id}>{p.label}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Narrator Voice</label>
                    <select
                      value={proVoice}
                      onChange={(e) => setProVoice(e.target.value)}
                      className="w-full mt-1 px-2.5 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                    >
                      {(providersInfo?.voices || [
                        { id: 'en-US-AndrewNeural', label: 'Andrew (US Male)' },
                        { id: 'en-IN-PrabhatNeural', label: 'Prabhat (India Male)' },
                        { id: 'en-IN-NeerjaNeural', label: 'Neerja (India Female)' },
                        { id: 'en-US-AvaNeural', label: 'Ava (US Female)' },
                      ]).map((v) => (
                        <option key={v.id} value={v.id}>{v.label}</option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="text-xs font-semibold text-on-surface-variant">Target Length</label>
                    <select
                      value={proTargetSec}
                      onChange={(e) => setProTargetSec(Number(e.target.value))}
                      className="w-full mt-1 px-2.5 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                    >
                      <option value={30}>~30 seconds (7 snappy scenes · Fast Hook)</option>
                      <option value={45}>~45 seconds (9 tight scenes · Optimal IG Reach)</option>
                      <option value={65}>~65 seconds (14 scenes · 4.5s/beat)</option>
                      <option value={90}>~90 seconds (19 scenes · 1.5 min)</option>
                      <option value={115}>~115 seconds (24 scenes · ~2 min)</option>
                    </select>
                  </div>
                </div>

                <button
                  type="button"
                  disabled={
                    generatingReel
                    || !proTopic.trim()
                    || (selectedSeriesId === '__new__' && !newSeriesTitle.trim())
                    || (activeProJob && !['completed', 'failed'].includes(activeProJob.status))
                  }
                  onClick={async () => {
                    if (generatingReel) return;
                    setGeneratingReel(true);
                    try {
                      const payload = {
                        topic: proTopic.trim(),
                        style: proStyle,
                        provider: proProvider,
                        voice: proVoice,
                        target_seconds: proTargetSec,
                        reference_media_ids: selectedRefIds,
                        person_label: personLabel.trim(),
                        avatar_id: selectedAvatarId ? Number(selectedAvatarId) : undefined,
                        pipeline_item_id: selectedPipelineId ? Number(selectedPipelineId) : undefined,
                      };
                      if (selectedSeriesId === '__new__' && newSeriesTitle.trim()) {
                        payload.create_series_title = newSeriesTitle.trim();
                        if (newSeriesCharacter.trim()) payload.series_character_sheet = newSeriesCharacter.trim();
                      } else if (selectedSeriesId && selectedSeriesId !== '__new__') {
                        payload.series_id = Number(selectedSeriesId);
                      }
                      let job = await factoryService.generateProVideo(payload);
                      if (job.series && selectedSeriesId === '__new__') {
                        // Reload series so the new one exists as an option before selecting it.
                        try {
                          const s = await factoryService.getVideoSeries();
                          setSeriesList(s.series || []);
                        } catch {
                          // non-fatal
                        }
                        setSelectedSeriesId(String(job.series));
                        setNewSeriesTitle('');
                        setNewSeriesCharacter('');
                      }
                      setActiveProJob(job);
                      setProJobs((prev) => [job, ...prev.filter((x) => x.id !== job.id)]);
                      setGeneratingReel(false);
                      showToast('Rendering multi-scene animated AI Reel in background...', 'info');
                      await watchProJob(job);
                    } catch (e) {
                      showToast(e?.response?.data?.error || 'Could not start video render.', 'error');
                    } finally {
                      setGeneratingReel(false);
                    }
                  }}
                  className="w-full py-3 px-4 rounded-xl bg-gradient-to-r from-primary to-fuchsia-600 text-white text-sm font-bold cursor-pointer disabled:opacity-60 flex items-center justify-center gap-2"
                >
                  <span className="material-symbols-outlined text-[20px]">auto_awesome</span>
                  {selectedSeriesId ? 'Generate Next Episode Reel' : 'Generate Multi-Scene Animated Reel'}
                </button>
              </div>
            </div>

            {/* Multi-Account AI Pool & Live Leftover Credits Monitor */}
            <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-on-surface flex items-center gap-1.5">
                    <span className="material-symbols-outlined text-[18px] text-primary">hub</span>
                    Multi-Account AI Pool &amp; Leftover Credits
                  </h3>
                  <p className="text-[11px] text-on-surface-variant">
                    Link ElevenLabs AI Voice, fal.ai / Replicate / Hugging Face Video APIs, or Pexels / Pixabay HD Stock — with live leftover credits and automatic multi-account failover.
                  </p>
                </div>
                <button
                  type="button"
                  disabled={refreshingPool}
                  onClick={async () => {
                    setRefreshingPool(true);
                    try {
                      const res = await factoryService.refreshProviderAccount(0);
                      setProvidersInfo((prev) => ({ ...(prev || {}), pool: res.pool }));
                      showToast('Refreshed ElevenLabs, Video AI & HF credit balances.', 'success');
                    } catch {
                      showToast('Could not refresh credit status.', 'error');
                    } finally {
                      setRefreshingPool(false);
                    }
                  }}
                  className="px-2.5 py-1.5 rounded-lg bg-surface-container text-[11px] font-bold text-on-surface hover:bg-surface-container-high cursor-pointer disabled:opacity-50"
                >
                  {refreshingPool ? 'Checking...' : 'Refresh Credits'}
                </button>
              </div>

              {/* Combined Aggregate Pool Capacity & Reset Meter */}
              {providersInfo?.pool?.summary && (
                <div className="space-y-2.5">
                  <div className="p-3 rounded-xl bg-surface-container border border-outline-variant/30 flex flex-wrap items-center justify-between gap-2 text-xs">
                    <div className="space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold text-on-surface">
                          Connected Accounts: {providersInfo.pool.summary.active_total_accounts || 0} active / {providersInfo.pool.summary.total_connected_accounts || 0} total
                        </span>
                        <span className="text-on-surface-variant">·</span>
                        <span className="font-bold text-on-surface">
                          Claude: {providersInfo.pool.summary.active_claude_accounts || 0} · Gemini: {providersInfo.pool.summary.active_gemini_accounts || 0} · Groq: {providersInfo.pool.summary.active_groq_accounts || 0} · OpenRouter: {providersInfo.pool.summary.active_openrouter_accounts || 0} · CF AI: {providersInfo.pool.summary.active_cloudflare_accounts || 0}
                        </span>
                        <span className="text-on-surface-variant">·</span>
                        <span className="font-bold text-on-surface">
                          ElevenLabs: {(providersInfo.pool.summary.elevenlabs_chars_left || 0).toLocaleString()} chars · Freesound: {providersInfo.pool.summary.active_freesound_accounts || 0} · YouTube: {providersInfo.pool.summary.active_youtube_accounts || 0} · Sarvam: {providersInfo.pool.summary.active_sarvam_accounts || 0}
                        </span>
                      </div>
                      <p className="text-[11px] text-on-surface-variant">
                        HF ZeroGPU: <strong>~{providersInfo.pool.summary.total_estimated_scenes_left} scenes</strong> ({providersInfo.pool.summary.total_remaining_gpu_sec}s GPU) · Auto-Failover: <strong className="text-emerald-600">ON</strong>
                      </p>
                    </div>
                    <span className="px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-700 text-[11px] font-bold">
                      ~{providersInfo.pool.summary.combined_video_reels_left || 0} AI Video Reels + Unlimited UI/Stock
                    </span>
                  </div>

                  {/* Per-Provider Combined Capacity Cards (Antigravity Usage Meter style) */}
                  {providersInfo?.pool?.by_provider && Object.keys(providersInfo.pool.by_provider).length > 0 && (
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {Object.values(providersInfo.pool.by_provider).map((pb) => (
                        <div key={pb.provider} className="p-2.5 rounded-xl bg-surface-container/70 border border-outline-variant/25 space-y-1">
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="font-bold text-on-surface truncate">{pb.label}</span>
                            <span className="font-bold text-emerald-700">{pb.pct_left}% left</span>
                          </div>
                          <div className="w-full h-1.5 rounded-full bg-surface-container-highest overflow-hidden">
                            <div className={`h-full ${pb.pct_left > 35 ? 'bg-emerald-500' : pb.pct_left > 10 ? 'bg-amber-500' : 'bg-error'}`} style={{ width: `${pb.pct_left || 0}%` }} />
                          </div>
                          <div className="flex items-center justify-between text-[10px] text-on-surface-variant">
                            <span>{pb.active_accounts}/{pb.total_accounts} accts · ~{pb.estimated_reels_left} Reels</span>
                            {pb.reset_in_label && <span className="text-amber-700 font-semibold">{pb.reset_in_label}</span>}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Claude Autonomous Page Strategist Card */}
              <div className="p-3.5 rounded-xl bg-primary/5 border border-primary/25 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h4 className="text-xs font-bold text-on-surface flex items-center gap-1.5">
                      <span className="material-symbols-outlined text-[16px] text-primary">psychology</span>
                      Claude Page Strategist (Plan + Drafts to Approvals Only)
                    </h4>
                    <p className="text-[11px] text-on-surface-variant">
                      Audits your Page insights, best posting hours &amp; past posts to propose high-reach viral Reel concepts.
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    {accounts.length > 0 && (
                      <select
                        value={strategyAccountId}
                        onChange={(e) => setStrategyAccountId(e.target.value)}
                        className="px-2 py-1.5 rounded-lg bg-surface-container-lowest text-[11px] border border-outline-variant/30"
                      >
                        <option value="">All Connected Pages</option>
                        {accounts.map((a) => (
                          <option key={a.id} value={String(a.id)}>@{String(a.username || '').replace(/^@/, '')}</option>
                        ))}
                      </select>
                    )}
                    <button
                      type="button"
                      disabled={loadingStrategy}
                      onClick={async () => {
                        setLoadingStrategy(true);
                        try {
                          const res = await factoryService.planPageStrategy({ account_id: strategyAccountId || undefined });
                          setStrategyData(res.strategy);
                          showToast(`Page Growth Plan generated via ${res.strategy?.engine_used || 'Strategist'}!`, 'success');
                        } catch {
                          showToast('Could not generate Page strategy.', 'error');
                        } finally {
                          setLoadingStrategy(false);
                        }
                      }}
                      className="px-3 py-1.5 rounded-lg bg-primary text-on-primary text-[11px] font-bold cursor-pointer disabled:opacity-50"
                    >
                      {loadingStrategy ? 'Analyzing Page...' : 'Plan Next Week'}
                    </button>
                  </div>
                </div>
                {strategyData && (
                  <div className="space-y-2 text-xs">
                    <div className="p-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/30 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-bold text-on-surface">{strategyData.account_handle} · Growth Score: {strategyData.growth_score}/100</span>
                        <span className="px-2 py-0.5 rounded-full bg-primary/15 text-primary text-[10px] font-bold">{strategyData.engine_used}</span>
                      </div>
                      <p className="text-[11px] text-on-surface-variant">{strategyData.diagnosis}</p>
                      <p className="text-[11px] font-semibold text-emerald-700">Best Reach Window: {strategyData.best_posting_window}</p>
                    </div>
                    <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                      {(strategyData.weekly_plan || []).map((c, ci) => (
                        <div key={ci} className="p-2.5 rounded-xl bg-surface-container-lowest border border-outline-variant/30 flex flex-col justify-between gap-2">
                          <div className="space-y-1">
                            <div className="flex items-center justify-between text-[10px] font-bold text-primary">
                              <span>{c.day}</span>
                              <span>{c.style}</span>
                            </div>
                            <p className="font-bold text-on-surface text-[11.5px] leading-snug">{c.title}</p>
                            <p className="text-[10.5px] text-on-surface-variant line-clamp-2">&ldquo;{c.hook}&rdquo;</p>
                            <p className="text-[10px] text-emerald-700 font-semibold">{c.predicted_reach}</p>
                          </div>
                          <div className="flex gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setProTopic(c.topic_prompt || c.title);
                                if (c.style) setProStyle(c.style);
                                showToast('Loaded concept into Video Studio — click Generate when ready!', 'info');
                              }}
                              className="flex-1 py-1 px-2 rounded-lg bg-primary text-on-primary text-[10.5px] font-bold cursor-pointer"
                            >
                              Load Studio
                            </button>
                            <button
                              type="button"
                              onClick={async () => {
                                try {
                                  await factoryService.draftStrategyToFactory(c, strategyAccountId ? [Number(strategyAccountId)] : []);
                                  await loadPipeline();
                                  showToast('Saved draft to Pipeline (requires your Approval OK).', 'success');
                                } catch {
                                  showToast('Could not save draft.', 'error');
                                }
                              }}
                              className="py-1 px-2 rounded-lg bg-surface-container border border-outline-variant/30 text-[10.5px] font-semibold cursor-pointer"
                            >
                              + Draft
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Connected Accounts List with Individual Quota Bars */}
              {(providersInfo?.pool?.accounts || []).length > 0 && (
                <div className="space-y-2">
                  {providersInfo.pool.accounts.map((acc) => (
                    <div key={acc.id} className="p-2.5 rounded-xl bg-surface-container/60 border border-outline-variant/30 space-y-1.5">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="px-1.5 py-0.5 rounded bg-primary/15 text-primary text-[10px] font-bold uppercase">{acc.provider}</span>
                          <span className="font-bold text-on-surface truncate">
                            {acc.account_username ? `@${acc.account_username}` : acc.label}
                          </span>
                          <span className="text-[10.5px] text-on-surface-variant">{acc.masked_token}</span>
                          <span className="px-1.5 py-0.5 rounded bg-surface-container-highest text-[10px] font-semibold uppercase">{acc.plan_tier || 'free'}</span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            acc.status === 'active' && acc.is_active
                              ? 'bg-emerald-500/15 text-emerald-700'
                              : acc.status === 'cooldown'
                                ? 'bg-amber-500/15 text-amber-700'
                                : 'bg-error/15 text-error'
                          }`}>
                            {!acc.is_active ? 'Paused' : acc.status === 'active' ? `${acc.quota_pct_left}% Left (~${acc.estimated_scenes_left} scenes)` : `${acc.status}${acc.reset_in_label ? ` · ${acc.reset_in_label}` : ''}`}
                          </span>
                          {providersInfo?.can_edit && (
                            <>
                              <button
                                type="button"
                                onClick={async () => {
                                  try {
                                    const res = await factoryService.updateProviderAccount(acc.id, {
                                      is_active: !acc.is_active,
                                      reset_cooldown: acc.status === 'cooldown',
                                    });
                                    setProvidersInfo((prev) => ({ ...(prev || {}), pool: res.pool }));
                                  } catch (e) {
                                    showToast(e?.response?.data?.error || 'Could not update provider account.', 'error');
                                  }
                                }}
                                className="px-2 py-0.5 rounded bg-surface-container-highest text-[10.5px] font-semibold cursor-pointer"
                              >
                                {acc.is_active ? 'Pause' : 'Enable'}
                              </button>
                              <button
                                type="button"
                                onClick={async () => {
                                  if (!window.confirm(`Remove this ${acc.provider || 'provider'} key from the pool? This cannot be undone.`)) return;
                                  try {
                                    const res = await factoryService.deleteProviderAccount(acc.id);
                                    setProvidersInfo((prev) => ({ ...(prev || {}), pool: res.pool }));
                                    showToast('Removed provider account.', 'info');
                                  } catch (e) {
                                    showToast(e?.response?.data?.error || 'Could not remove provider account.', 'error');
                                  }
                                }}
                                className="px-2 py-0.5 rounded bg-error/10 text-error text-[10.5px] font-semibold cursor-pointer"
                              >
                                Remove
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                      <div className="w-full h-1.5 rounded-full bg-surface-container-highest overflow-hidden">
                        <div
                          className={`h-full transition-all ${acc.quota_pct_left > 35 ? 'bg-emerald-500' : acc.quota_pct_left > 10 ? 'bg-amber-500' : 'bg-error'}`}
                          style={{ width: `${acc.quota_pct_left || 0}%` }}
                        />
                      </div>
                      <div className="flex flex-wrap justify-between text-[10.5px] text-on-surface-variant">
                        <span>
                          Quota: {acc.quota_label || `${acc.gpu_seconds_used_today}s / ${acc.daily_gpu_quota_sec}s`} · Runs: {acc.scenes_generated}
                          {acc.billing_credits_usd !== null && acc.billing_credits_usd !== undefined ? ` · Billing Credits: $${acc.billing_credits_usd}` : ''}
                        </span>
                        {acc.last_error && <span className="text-amber-700 truncate max-w-xs">{acc.last_error}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {/* Add Another Account Form */}
              <div className="pt-2 border-t border-outline-variant/20 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-on-surface">+ Link Voice AI, Cloud Video AI, or Stock Video API Key</p>
                  <a
                    href={(({
                      anthropic: 'https://console.anthropic.com/settings/keys',
                      gemini: 'https://aistudio.google.com/apikey',
                      groq: 'https://console.groq.com/keys',
                      openrouter: 'https://openrouter.ai/keys',
                      cloudflare_ai: 'https://dash.cloudflare.com/profile/api-tokens',
                      elevenlabs: 'https://elevenlabs.io/app/settings/api-keys',
                      sarvam: 'https://dashboard.sarvam.ai/',
                      freesound: 'https://freesound.org/apiv2/apply/',
                      youtube: 'https://console.cloud.google.com/apis/library/youtube.googleapis.com',
                      fal_ai: 'https://fal.ai/dashboard/keys',
                      replicate: 'https://replicate.com/account/api-tokens',
                      pexels: 'https://www.pexels.com/api/new/',
                      pixabay: 'https://pixabay.com/api/docs/',
                      huggingface: 'https://huggingface.co/settings/tokens',
                    })[newAcctProvider] || 'https://huggingface.co/settings/tokens')}
                    target="_blank"
                    rel="noreferrer"
                    className="text-[11px] font-bold text-primary hover:underline"
                  >
                    Get {({
                      anthropic: 'Claude',
                      gemini: 'Google Gemini',
                      groq: 'Groq Free (gsk_...)',
                      openrouter: 'OpenRouter Free',
                      cloudflare_ai: 'Cloudflare Workers AI',
                      elevenlabs: 'ElevenLabs',
                      sarvam: 'Sarvam AI Voice',
                      freesound: 'Freesound SFX/Music',
                      youtube: 'YouTube Data v3',
                    }[newAcctProvider] || newAcctProvider.replace('_', '.'))} API Key ↗
                  </a>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
                  <select
                    value={newAcctProvider}
                    onChange={(e) => setNewAcctProvider(e.target.value)}
                    className="px-2.5 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                  >
                    <option value="groq">Groq Free ($0 · Whisper Auto-Captions + Llama 3.3)</option>
                    <option value="openrouter">OpenRouter ($0 `:free` DeepSeek / Qwen / Llama)</option>
                    <option value="cloudflare_ai">Cloudflare Workers AI ($0 · 10k Neurons/d FLUX)</option>
                    <option value="freesound">Freesound ($0 · Royalty-Free Music &amp; SFX)</option>
                    <option value="sarvam">Sarvam AI Voice (Indian English / Tamil / Hindi)</option>
                    <option value="youtube">YouTube Data v3 ($0 · Live Viral Trends Radar)</option>
                    <option value="pexels">Pexels Free 4K Video B-Roll ($0)</option>
                    <option value="pixabay">Pixabay Free HD Stock Video ($0)</option>
                    <option value="huggingface">Hugging Face ZeroGPU + Kokoro + LivePortrait (hf_...)</option>
                    <option value="gemini">Google Gemini AI (AIza... · Flash &amp; Imagen)</option>
                    <option value="elevenlabs">ElevenLabs Voice AI (10k free chars/mo)</option>
                    <option value="anthropic">Claude AI (Anthropic · sk-ant-...)</option>
                    <option value="fal_ai">fal.ai Cloud Video (Wan 2.2 / Kling / LTX)</option>
                    <option value="replicate">Replicate AI Video (Wan 2.2 / Minimax)</option>
                  </select>
                  <input
                    type="text"
                    value={newAcctLabel}
                    onChange={(e) => setNewAcctLabel(e.target.value)}
                    placeholder="Label (e.g. Groq Free #1)"
                    className="px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                  />
                  <input
                    type="password"
                    value={newAcctToken}
                    onChange={(e) => setNewAcctToken(e.target.value)}
                    placeholder={
                      newAcctProvider === 'cloudflare_ai'
                        ? 'Paste <account_id>:<api_token> or bare token'
                        : 'Paste gsk_... / sk-or-... / AIza... / hf_...'
                    }
                    className="sm:col-span-2 px-3 py-2 rounded-xl bg-surface-container text-xs border border-outline-variant/30"
                  />
                </div>
                <button
                  type="button"
                  disabled={addingAcct || !newAcctToken.trim() || !providersInfo?.can_edit}
                  onClick={async () => {
                    setAddingAcct(true);
                    try {
                      const res = await factoryService.addProviderAccount({
                        provider: newAcctProvider,
                        label: newAcctLabel.trim(),
                        token: newAcctToken.trim(),
                      });
                      setProvidersInfo((prev) => ({
                        ...(prev || {}),
                        hf_configured: res.pool?.summary?.active_hf_accounts > 0 || prev?.hf_configured,
                        claude_configured: res.pool?.summary?.active_claude_accounts > 0 || prev?.claude_configured,
                        gemini_configured: res.pool?.summary?.active_gemini_accounts > 0 || prev?.gemini_configured,
                        elevenlabs_configured: res.pool?.summary?.active_elevenlabs_accounts > 0 || prev?.elevenlabs_configured,
                        pool: res.pool,
                      }));
                      setNewAcctLabel('');
                      setNewAcctToken('');
                      showToast(
                        `Connected ${res.account_username ? `@${res.account_username}` : 'account'} (${res.plan_tier || 'active'}) to auto-failover pool!`,
                        'success',
                      );
                    } catch (e) {
                      showToast(e?.response?.data?.error || 'Could not add account.', 'error');
                    } finally {
                      setAddingAcct(false);
                    }
                  }}
                  className="px-4 py-2 rounded-xl bg-primary text-on-primary text-xs font-bold cursor-pointer disabled:opacity-50"
                >
                  {addingAcct ? 'Verifying & Linking...' : 'Connect Account to Pool'}
                </button>
              </div>
            </div>
          </div>

          {/* Right Column: Live Render Preview & Queue to Approvals */}
          <div className="lg:col-span-5 space-y-4">
            <div className="p-5 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-3">
              <h3 className="text-sm font-bold text-on-surface">Preview &amp; Send to Approvals</h3>
              {!activeProJob ? (
                <p className="text-xs text-on-surface-variant py-8 text-center">
                  Generate a 60-second Reel on the left to watch it here before publishing.
                </p>
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-bold text-on-surface truncate">{activeProJob.storyboard?.title || activeProJob.topic_prompt}</span>
                    <span className="px-2 py-0.5 rounded-full bg-primary/15 text-primary font-bold">{activeProJob.progress_pct}%</span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-surface-container overflow-hidden">
                    <div className="h-full bg-primary transition-all" style={{ width: `${activeProJob.progress_pct || 0}%` }} />
                  </div>
                  <p className="text-xs text-on-surface-variant">{activeProJob.step_label}</p>
                  {activeProJob.error && (
                    <p className="text-xs text-error bg-error/10 p-2.5 rounded-xl">{activeProJob.error}</p>
                  )}

                  {/* Live Scene-by-Scene Visual Preview While Rendering */}
                  {!activeProJob.output_media_detail?.file_url && (activeProJob.storyboard?.live_previews || []).length > 0 && (
                    <div className="p-3 rounded-xl bg-surface-container border border-outline-variant/30 space-y-2">
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="font-bold text-on-surface flex items-center gap-1">
                          <span className="material-symbols-outlined text-[15px] text-primary animate-pulse">live_tv</span>
                          Live Scene Previews ({activeProJob.storyboard.live_previews.length} / {(activeProJob.storyboard.scenes || []).length || 14} ready)
                        </span>
                        <span className="text-on-surface-variant">Streaming while rendering...</span>
                      </div>
                      <div className="grid grid-cols-3 gap-2 max-h-72 overflow-y-auto pr-1">
                        {activeProJob.storyboard.live_previews.map((lp) => (
                          <div key={lp.scene_idx} className="rounded-lg overflow-hidden bg-surface-container-lowest border border-outline-variant/30 flex flex-col">
                            <div className="relative aspect-[9/16] bg-black">
                              {lp.preview_url ? (
                                <img src={lp.preview_url} alt={`Scene ${lp.scene_idx + 1}`} className="w-full h-full object-cover" />
                              ) : (
                                <div className="w-full h-full flex items-center justify-center text-[10px] text-white/60">Rendering</div>
                              )}
                              <span className="absolute top-1 left-1 px-1.5 py-0.5 rounded bg-black/75 text-white text-[9px] font-bold">
                                #{lp.scene_idx + 1} · {lp.is_video ? 'VIDEO' : 'MOTION'}
                              </span>
                            </div>
                            <p className="p-1 text-[9.5px] text-on-surface-variant truncate" title={lp.engine}>
                              {lp.engine}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {activeProJob.output_media_detail?.file_url && (
                    <>
                      <div className="relative rounded-xl overflow-hidden bg-black aspect-[9/16] max-h-80 mx-auto">
                        <video src={activeProJob.output_media_detail.file_url} controls className="w-full h-full object-contain" />
                      </div>
                      <p className="text-[11px] text-on-surface-variant">
                        Duration: <strong>{activeProJob.output_media_detail.duration || '~60s'}</strong> · {activeProJob.output_media_detail.dimensions}
                        {activeProJob.series_title ? ` · ${activeProJob.series_title} (Ep ${activeProJob.episode_number || 1})` : ''}
                      </p>
                      {(activeProJob.episode_recap || activeProJob.cliffhanger_hook) && (
                        <div className="p-2.5 rounded-xl bg-surface-container border border-outline-variant/30 text-[11px] space-y-1">
                          {activeProJob.episode_recap && (
                            <p><strong>Episode Recap:</strong> {activeProJob.episode_recap}</p>
                          )}
                          {activeProJob.cliffhanger_hook && (
                            <p className="text-primary"><strong>Next Episode Hook:</strong> {activeProJob.cliffhanger_hook}</p>
                          )}
                          {activeProJob.series && (
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedSeriesId(String(activeProJob.series));
                                setProTopic(`Continue from Episode ${activeProJob.episode_number || 1}: ${activeProJob.cliffhanger_hook || activeProJob.topic_prompt}`);
                                showToast(`Loaded Series Episode ${(activeProJob.episode_number || 1) + 1} continuation!`, 'info');
                              }}
                              className="mt-1 px-2.5 py-1 rounded-lg bg-primary text-on-primary text-[11px] font-bold cursor-pointer"
                            >
                              + Continue Story (Episode {(activeProJob.episode_number || 1) + 1})
                            </button>
                          )}
                        </div>
                      )}
                      <div className="flex flex-wrap gap-1.5">
                        {accounts.map((acc) => {
                          const on = proTargetAccounts.includes(acc.id);
                          return (
                            <button
                              key={acc.id}
                              type="button"
                              onClick={() =>
                                setProTargetAccounts((prev) => (on ? prev.filter((x) => x !== acc.id) : [...prev, acc.id]))
                              }
                              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold cursor-pointer border ${
                                on ? 'bg-primary text-on-primary border-primary' : 'bg-surface-container border-outline-variant/40'
                              }`}
                            >
                              {acc.platform}: @{String(acc.username || '').replace(/^@/, '')}
                            </button>
                          );
                        })}
                      </div>
                      <button
                        type="button"
                        disabled={proSubmittingId === activeProJob.id || proTargetAccounts.length === 0}
                        onClick={async () => {
                          setProSubmittingId(activeProJob.id);
                          try {
                            await api.post('/api/posts/', {
                              mode: 'schedule',
                              dispatch_type: 'queue',
                              submit_for_approval: true,
                              title: (activeProJob.storyboard?.title || activeProJob.topic_prompt).slice(0, 100),
                              caption: activeProJob.storyboard?.caption || activeProJob.topic_prompt,
                              format_type: 'reel',
                              media_id: activeProJob.output_media_detail.id,
                              account_ids: proTargetAccounts,
                            });
                            if (refreshSummary) refreshSummary();
                            showToast('Sent to Approvals Queue (Needs Your OK before posting)!', 'success');
                          } catch (e) {
                            showToast(e?.response?.data?.error || 'Could not queue for approval.', 'error');
                          } finally {
                            setProSubmittingId(null);
                          }
                        }}
                        className="w-full py-2.5 px-4 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 cursor-pointer disabled:opacity-50"
                      >
                        {proSubmittingId === activeProJob.id ? 'Queuing...' : 'Send to Approvals Queue (Needs Your OK)'}
                      </button>
                    </>
                  )}
                </div>
              )}
            </div>

            {proJobs.length > 1 && (
              <div className="p-4 rounded-2xl bg-surface-container-lowest border border-outline-variant/30 space-y-2">
                <p className="text-xs font-bold text-on-surface-variant">Recent 60s Renders</p>
                {proJobs.slice(0, 5).map((j) => (
                  <button
                    key={j.id}
                    type="button"
                    onClick={async () => {
                      setActiveProJob(j);
                      try {
                        const fresh = await factoryService.getProVideo(j.id);
                        setActiveProJob(fresh);
                        setProJobs((prev) => prev.map((x) => (x.id === fresh.id ? fresh : x)));
                        if (!['completed', 'failed'].includes(fresh.status)) {
                          watchProJob(fresh);
                        }
                      } catch {}
                    }}
                    className="w-full text-left p-2 rounded-xl hover:bg-surface-container text-xs flex items-center justify-between gap-2 cursor-pointer"
                  >
                    <span className="truncate font-medium">{j.storyboard?.title || j.topic_prompt}</span>
                    <span className="text-[10.5px] font-bold uppercase text-primary">{j.status}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      <GooglePhotosPickerModal
        isOpen={gpOpen}
        onClose={() => setGpOpen(false)}
        pipelineItemId={activeItem?.id || null}
        onImported={() => {
          loadPipeline();
          loadStudioMedia();
        }}
      />
      <CreatorTwinModal
        isOpen={twinModalOpen}
        onClose={() => setTwinModalOpen(false)}
        studioMedia={studioMedia}
        onCreated={async (createdAvatar) => {
          if (createdAvatar) {
            setCreatorAvatars((prev) => [createdAvatar, ...prev.filter((x) => x.id !== createdAvatar.id)]);
            setSelectedAvatarId(String(createdAvatar.id));
            setProStyle('talking_avatar');
            setPersonLabel(createdAvatar.role_title ? `${createdAvatar.name} · ${createdAvatar.role_title}` : createdAvatar.name);
          }
          await loadStudioMedia();
        }}
      />
    </div>
  );
}
