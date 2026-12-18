import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import PageHeader from '../../components/common/PageHeader';
import { useSocialAccounts } from '../../context/SocialAccountsContext';
import { useToast } from '../../context/ToastContext';
import aiImageService from '../../services/aiImageService';
import { schedulingService } from '../../services/schedulingService';
import BrandKitTab from './BrandKitTab';
import AutoPostTab from './AutoPostTab';
import SlidePreview from './SlidePreview';
import { AccountPicker, StepTitle, timeAgo } from './parts';

const TABS = [
  { id: 'create', label: 'Create', icon: 'auto_awesome' },
  { id: 'history', label: 'My images', icon: 'collections' },
  { id: 'brand', label: 'Brand kit', icon: 'palette' },
  { id: 'auto', label: 'Auto-post', icon: 'autorenew' },
];

const SOURCES = [
  { id: 'news', icon: 'newspaper', title: 'Tech news', sub: 'Pick today’s story' },
  { id: 'link', icon: 'link', title: 'Paste a link', sub: 'Any article URL' },
  { id: 'topic', icon: 'edit_note', title: 'My own topic', sub: 'Type it yourself' },
];

const err = (e, fallback) => {
  if (e?.response?.status === 404 && !e?.response?.data?.error) {
    return 'AI Image is not switched on in the backend yet. Stop the backend, run "python manage.py migrate", start it again, then reload this page.';
  }
  return e?.response?.data?.error || e?.response?.data?.detail || fallback;
};

export default function AiImageStudio() {
  const [params, setParams] = useSearchParams();
  const tab = TABS.some((t) => t.id === params.get('tab')) ? params.get('tab') : 'create';
  const setTab = (id) => setParams({ tab: id }, { replace: true });
  const { showToast } = useToast();
  const navigate = useNavigate();
  const { accounts } = useSocialAccounts();
  const mountedRef = useRef(true);
  const scrollTimerRef = useRef(null);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (scrollTimerRef.current) clearTimeout(scrollTimerRef.current);
    };
  }, []);

  const [brand, setBrand] = useState(null);
  const loadBrand = useCallback(async () => {
    try { setBrand(await aiImageService.getBrand()); } catch (e) { showToast(err(e, 'Could not load your brand kit.'), 'error'); }
  }, [showToast]);
  useEffect(() => { loadBrand(); }, [loadBrand]);

  const postAccounts = useMemo(() => {
    const seen = new Map();
    (accounts || []).forEach((a) => {
      if (!a?.id || seen.has(a.id) || a.status === 'disconnected') return;
      if (a.platform !== 'instagram' && a.platform !== 'facebook') return;
      seen.set(a.id, a);
    });
    return Array.from(seen.values());
  }, [accounts]);

  // ---------------- create form state
  const [source, setSource] = useState('news');
  const [news, setNews] = useState([]);
  const [newsMsg, setNewsMsg] = useState('');
  const [newsLoading, setNewsLoading] = useState(false);
  const [newsQuery, setNewsQuery] = useState('');
  const [picked, setPicked] = useState(null);
  const [link, setLink] = useState('');
  const [topic, setTopic] = useState({ headline: '', points: '', tag: '', background: 'ai' });
  const [mode, setMode] = useState('carousel');
  const [takeaways, setTakeaways] = useState(1);
  const [outro, setOutro] = useState(true);
  const [takeBg, setTakeBg] = useState('ai');
  const [size, setSize] = useState('4:5');
  const [generating, setGenerating] = useState(false);
  const [result, setResult] = useState(null);
  const [showForm, setShowForm] = useState(true);

  useEffect(() => { if (brand?.default_size) setSize(brand.default_size); }, [brand?.default_size]);

  const loadNews = useCallback(async (q = '') => {
    setNewsLoading(true);
    setNewsMsg('');
    try {
      const data = await aiImageService.getNews(q);
      setNews(data.items || []);
      setNewsMsg(data.message || '');
    } catch (e) {
      setNewsMsg(err(e, 'Could not load news right now.'));
    } finally {
      setNewsLoading(false);
    }
  }, []);
  useEffect(() => { if (tab === 'create' && source === 'news' && news.length === 0) loadNews(); }, [tab, source]); // eslint-disable-line react-hooks/exhaustive-deps

  const previewStory = useMemo(() => {
    if (source === 'news') {
      const s = picked || news.find((n) => !n.used) || null;
      return s ? { title: s.title, image: s.image_url, source: s.source, auto: !picked } : { title: '', image: '', source: 'News' };
    }
    if (source === 'link') return { title: '', image: '', source: 'Article', link: link.trim() };
    return { title: topic.headline.trim(), image: '', source: topic.tag.trim() || 'Update' };
  }, [source, picked, news, link, topic]);

  const canGenerate = source === 'news' ? true : source === 'link' ? /^https?:\/\//.test(link.trim()) : topic.headline.trim().length > 3;

  const handleGenerate = async () => {
    if (!canGenerate) {
      showToast(source === 'link' ? 'Paste a full link starting with https://' : 'Type a headline first.', 'error');
      return;
    }
    setGenerating(true);
    setResult(null);
    try {
      const payload = { mode, source, size, takeaways, include_outro: outro, takeaway_background: takeBg };
      if (source === 'news' && picked) payload.news_item = picked;
      if (source === 'link') payload.link = link.trim();
      if (source === 'topic') {
        payload.topic = {
          headline: topic.headline.trim(),
          points: topic.points.split('\n').map((p) => p.trim()).filter(Boolean),
          tag: topic.tag.trim(),
          background: topic.background,
        };
      }
      let data = await aiImageService.generate(payload);
      // images are made in the background; check every 2 s (max ~4 minutes)
      for (let i = 0; data.status === 'working' && i < 120; i += 1) {
        await new Promise((ok) => setTimeout(ok, 2000));
        if (!mountedRef.current) return;
        try {
          data = await aiImageService.getSet(data.id);
        } catch {
          // tolerate transient network blip
        }
      }
      if (!mountedRef.current) return;
      if (data.status === 'failed') throw { response: { data: { error: data.error || 'Could not make the images. Please try again.' } } };
      if (data.status === 'working') throw { response: { data: { error: 'This is taking too long. Check My images in a minute.' } } };
      setResult(data);
      setShowForm(false);
      showToast(data.slides.length === 1 ? 'Your image is ready! Check it, then post or schedule.' : `${data.slides.length} images ready! Check them, then post or schedule.`, 'success');
      if (source === 'news') setNews((prev) => prev.map((n) => (n.guid === data.guid || n.link === data.link ? { ...n, used: true } : n)));
      if (scrollTimerRef.current) clearTimeout(scrollTimerRef.current);
      scrollTimerRef.current = setTimeout(() => document.getElementById('ai-result')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 80);
    } catch (e) {
      showToast(err(e, 'Could not make the images. Please try again.'), 'error');
    } finally {
      setGenerating(false);
    }
  };

  // ---------------- history
  const [sets, setSets] = useState([]);
  const [setsLoading, setSetsLoading] = useState(false);
  const loadSets = useCallback(async () => {
    setSetsLoading(true);
    try { setSets(await aiImageService.listSets()); } catch { /* ignore */ } finally { setSetsLoading(false); }
  }, []);
  useEffect(() => { if (tab === 'history') loadSets(); }, [tab, loadSets]);

  const openSet = (s) => { setResult(s); setShowForm(false); setTab('create'); setTimeout(() => document.getElementById('ai-result')?.scrollIntoView({ behavior: 'smooth' }), 120); };
  const removeSet = async (s) => {
    try {
      await aiImageService.deleteSet(s.id);
      setSets((prev) => prev.filter((x) => x.id !== s.id));
      if (result?.id === s.id) setResult(null);
      showToast('Deleted.', 'success');
    } catch (e) { showToast(err(e, 'Could not delete.'), 'error'); }
  };

  return (
    <div className="flex flex-col w-full space-y-5">
      <PageHeader
        title="AI Image"
        subtitle="Turn news, links or your ideas into branded posts with your logo — single image or swipe carousel."
        tabs={TABS}
        activeTab={tab}
        onTabChange={setTab}
      />

      {tab === 'brand' && <BrandKitTab brand={brand} onSaved={setBrand} />}
      {tab === 'auto' && <AutoPostTab brand={brand} accounts={postAccounts} onSaved={setBrand} onOpenBrand={() => setTab('brand')} />}

      {tab === 'history' && (
        <div className="space-y-3">
          {setsLoading && sets.length === 0 ? (
            <p className="text-sm text-on-surface-variant">Loading…</p>
          ) : sets.length === 0 ? (
            <div className="p-10 text-center rounded-2xl border border-dashed border-outline-variant/40 bg-surface-container-lowest space-y-2">
              <span className="material-symbols-outlined text-[34px] text-outline">collections</span>
              <p className="text-sm font-semibold text-on-surface">No images yet</p>
              <button type="button" onClick={() => setTab('create')} className="px-4 py-2 rounded-lg bg-primary text-on-primary text-xs font-semibold cursor-pointer">Create your first one</button>
            </div>
          ) : (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5 gap-3">
              {sets.map((s) => (
                <div key={s.id} className="rounded-2xl overflow-hidden border border-outline-variant/35 bg-surface-container-lowest shadow-xs flex flex-col">
                  <button type="button" onClick={() => openSet(s)} className="relative block bg-black cursor-pointer" style={{ aspectRatio: s.size === '1:1' ? '1 / 1' : '4 / 5' }}>
                    {s.slides[0]?.image_url && <img src={s.slides[0].image_url} alt="" className="w-full h-full object-cover" loading="lazy" />}
                    {s.slides.length > 1 && (
                      <span className="absolute top-2 right-2 px-1.5 py-0.5 rounded-md bg-black/65 text-white text-[10px] font-bold inline-flex items-center gap-0.5">
                        <span className="material-symbols-outlined text-[13px]">view_carousel</span>{s.slides.length}
                      </span>
                    )}
                    {s.post_id && <span className="absolute top-2 left-2 px-1.5 py-0.5 rounded-md bg-emerald-600 text-white text-[10px] font-bold">Posted</span>}
                    {s.auto && <span className="absolute bottom-2 left-2 px-1.5 py-0.5 rounded-md bg-primary text-on-primary text-[10px] font-bold">Auto</span>}
                  </button>
                  <div className="p-2.5 flex-1 flex flex-col gap-1">
                    <p className="text-xs font-semibold text-on-surface line-clamp-2">{s.title}</p>
                    <p className="text-[11px] text-on-surface-variant">{timeAgo(s.created_at)}{s.source_name ? ` · ${s.source_name}` : ''}</p>
                    <div className="mt-auto pt-1 flex items-center gap-1.5">
                      <button type="button" onClick={() => openSet(s)} className="flex-1 h-8 rounded-lg bg-primary/10 text-primary text-[11px] font-bold cursor-pointer">Open</button>
                      <button type="button" onClick={() => removeSet(s)} aria-label="Delete" title="Delete" className="w-8 h-8 rounded-lg text-on-surface-variant hover:text-error hover:bg-error-container/30 flex items-center justify-center cursor-pointer">
                        <span className="material-symbols-outlined text-[17px]">delete</span>
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'create' && (
        <ol className="flex items-center gap-1.5 sm:gap-3 text-[12px] sm:text-[13px] font-semibold overflow-x-auto pb-0.5" aria-label="Steps">
          {[
            { n: 1, label: 'Pick a story', done: true },
            { n: 2, label: 'Choose format', done: true },
            { n: 3, label: 'Check & post', done: !!result },
          ].map((st, i) => (
            <li key={st.n} className="flex items-center gap-1.5 sm:gap-3 shrink-0">
              <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full ${st.n === 3 && result ? 'bg-emerald-500/12 text-emerald-700' : st.n < 3 && !result ? 'bg-primary/10 text-primary' : 'bg-surface-container text-on-surface-variant'}`}>
                <span className={`w-5 h-5 rounded-full text-[11px] flex items-center justify-center ${st.n === 3 && result ? 'bg-emerald-600 text-white' : st.n < 3 && !result ? 'bg-primary text-white' : 'bg-outline-variant text-white'}`}>{st.n === 3 && result ? '✓' : st.n}</span>
                {st.label}
              </span>
              {i < 2 && <span className="material-symbols-outlined text-[16px] text-outline">chevron_right</span>}
            </li>
          ))}
        </ol>
      )}

      {tab === 'create' && result && !showForm && (
        <div className="flex items-center justify-between gap-3 flex-wrap p-3 rounded-2xl border border-emerald-500/25 bg-emerald-500/8">
          <span className="flex items-center gap-2 text-[13px] text-on-surface min-w-0">
            <span className="material-symbols-outlined text-emerald-600">check_circle</span>
            <span className="truncate"><b>Ready:</b> {result.title}</span>
          </span>
          <span className="flex items-center gap-2">
            <button type="button" onClick={() => setShowForm(true)} className="h-9 px-3 rounded-lg border border-outline-variant/50 bg-white text-[12.5px] font-semibold inline-flex items-center gap-1 cursor-pointer">
              <span className="material-symbols-outlined text-[16px]">tune</span>Change options
            </button>
            <button type="button" onClick={() => { setResult(null); setShowForm(true); window.scrollTo({ top: 0, behavior: 'smooth' }); }} className="h-9 px-3 rounded-lg bg-primary text-on-primary text-[12.5px] font-semibold inline-flex items-center gap-1 cursor-pointer">
              <span className="material-symbols-outlined text-[16px]">add</span>Make another
            </button>
          </span>
        </div>
      )}

      {tab === 'create' && (
        <div className={`grid grid-cols-1 gap-5 items-start ${result && !showForm ? '' : 'xl:grid-cols-12'}`}>
          {/* ---------------- left: form */}
          <div className={`xl:col-span-6 space-y-4 min-w-0 ${result && !showForm ? 'hidden' : ''}`}>
            {brand && !brand.logo_url && (
              <button type="button" onClick={() => setTab('brand')} className="w-full text-left p-3 rounded-xl border border-amber-300/70 bg-amber-50 flex items-center gap-3 cursor-pointer">
                <span className="material-symbols-outlined text-amber-600">add_photo_alternate</span>
                <span className="text-[12.5px] text-amber-900 flex-1"><b>Add your logo first.</b> Open Brand kit and upload your logo and brand name — colours are picked from the logo automatically.</span>
                <span className="material-symbols-outlined text-amber-700">chevron_right</span>
              </button>
            )}

            <div className="bg-surface-container-lowest p-4 sm:p-5 rounded-2xl border border-outline-variant/30 shadow-xs space-y-4">
              <StepTitle n={1} title="What is the post about?" sub="Choose where the words and photo come from" />
              <div className="grid grid-cols-3 gap-2">
                {SOURCES.map((s) => (
                  <button key={s.id} type="button" onClick={() => setSource(s.id)}
                    className={`p-2.5 sm:p-3 rounded-xl border text-left cursor-pointer transition-colors ${source === s.id ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'border-outline-variant/40 hover:bg-surface-container-low'}`}>
                    <span className={`material-symbols-outlined text-[22px] ${source === s.id ? 'text-primary' : 'text-on-surface-variant'}`}>{s.icon}</span>
                    <span className="block text-[12.5px] sm:text-[13px] font-bold text-on-surface mt-1 leading-tight">{s.title}</span>
                    <span className="hidden sm:block text-[11px] text-on-surface-variant">{s.sub}</span>
                  </button>
                ))}
              </div>

              {source === 'news' && (
                <div className="space-y-2.5">
                  <div className="flex items-center gap-2">
                    <form className="relative flex-1" onSubmit={(e) => { e.preventDefault(); loadNews(newsQuery.trim()); }}>
                      <span className="absolute left-2.5 top-1/2 -translate-y-1/2 material-symbols-outlined text-[17px] text-on-surface-variant">search</span>
                      <input value={newsQuery} onChange={(e) => setNewsQuery(e.target.value)} placeholder="Search stories, e.g. iPhone, AI"
                        className="w-full h-9 pl-8 pr-3 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary" />
                    </form>
                    <button type="button" onClick={() => loadNews(newsQuery.trim())} disabled={newsLoading} title="Refresh"
                      className="h-9 px-3 rounded-lg border border-outline-variant/50 text-[12px] font-semibold inline-flex items-center gap-1 hover:bg-surface-container cursor-pointer disabled:opacity-50">
                      <span className={`material-symbols-outlined text-[17px] ${newsLoading ? 'animate-spin' : ''}`}>refresh</span>
                      <span className="hidden sm:inline">Refresh</span>
                    </button>
                  </div>
                  <button type="button" onClick={() => setPicked(null)}
                    className={`w-full p-2.5 rounded-xl border text-left flex items-center gap-2.5 cursor-pointer ${!picked ? 'border-primary bg-primary/5' : 'border-outline-variant/40 hover:bg-surface-container-low'}`}>
                    <span className="w-9 h-9 rounded-lg bg-gradient-to-br from-primary-container to-primary text-on-primary-container flex items-center justify-center"><span className="material-symbols-outlined text-[19px]">bolt</span></span>
                    <span className="flex-1 min-w-0">
                      <span className="block text-[13px] font-bold text-on-surface">Pick the newest story for me</span>
                      <span className="block text-[11px] text-on-surface-variant">Skips stories you already used</span>
                    </span>
                    {!picked && <span className="material-symbols-outlined text-primary text-[20px]">check_circle</span>}
                  </button>
                  <div className="max-h-[340px] overflow-y-auto space-y-1.5 pr-0.5">
                    {newsLoading && news.length === 0 && [0, 1, 2].map((k) => <div key={k} className="h-16 rounded-xl bg-surface-container animate-pulse" />)}
                    {!newsLoading && news.length === 0 && (
                      <p className="p-3 text-[12px] text-on-surface-variant rounded-xl bg-surface-container-low">{newsMsg || 'No stories found.'}</p>
                    )}
                    {news.map((n) => {
                      const on = picked?.guid === n.guid;
                      return (
                        <button key={n.guid} type="button" onClick={() => setPicked(on ? null : n)}
                          className={`w-full p-2 rounded-xl border text-left flex items-center gap-2.5 cursor-pointer transition-colors ${on ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'border-outline-variant/30 hover:bg-surface-container-low'}`}>
                          <img src={n.image_url} alt="" referrerPolicy="no-referrer" loading="lazy" className="w-14 h-14 rounded-lg object-cover bg-surface-container shrink-0"
                            onError={(e) => { e.currentTarget.style.visibility = 'hidden'; }} />
                          <span className="flex-1 min-w-0">
                            <span className="block text-[12.5px] font-semibold text-on-surface line-clamp-2 leading-snug">{n.title}</span>
                            <span className="block text-[11px] text-on-surface-variant mt-0.5">
                              {n.source}{n.published ? ` · ${timeAgo(n.published * 1000)}` : ''}
                              {n.used && <span className="ml-1.5 px-1.5 py-px rounded bg-amber-500/15 text-amber-800 font-semibold">Used</span>}
                            </span>
                          </span>
                          {on && <span className="material-symbols-outlined text-primary text-[20px] shrink-0">check_circle</span>}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {source === 'link' && (
                <div className="space-y-1.5">
                  <input value={link} onChange={(e) => setLink(e.target.value)} placeholder="https://techcrunch.com/2026/…"
                    className="w-full h-10 px-3 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary" />
                  <p className="text-[11px] text-on-surface-variant">We take the title, photo and summary from the page.</p>
                </div>
              )}

              {source === 'topic' && (
                <div className="space-y-2.5">
                  <div>
                    <label className="text-[12px] font-semibold text-on-surface">Headline</label>
                    <input value={topic.headline} onChange={(e) => setTopic((t) => ({ ...t, headline: e.target.value.slice(0, 140) }))}
                      placeholder="e.g. Bizentrix launches a new AI tool for small shops"
                      className="mt-1 w-full h-10 px-3 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary" />
                  </div>
                  {mode === 'carousel' && (
                    <div>
                      <label className="text-[12px] font-semibold text-on-surface">Points for the next slides <span className="font-normal text-on-surface-variant">(one per line · optional{brand?.ai_text ? ', AI writes them if empty' : ''})</span></label>
                      <textarea rows={3} value={topic.points} onChange={(e) => setTopic((t) => ({ ...t, points: e.target.value }))}
                        placeholder={'Works offline\nFree for 30 days'}
                        className="mt-1 w-full px-3 py-2 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary resize-y" />
                    </div>
                  )}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    <div>
                      <label className="text-[12px] font-semibold text-on-surface">Small tag <span className="font-normal text-on-surface-variant">(optional)</span></label>
                      <input value={topic.tag} onChange={(e) => setTopic((t) => ({ ...t, tag: e.target.value.slice(0, 30) }))} placeholder="e.g. Announcement"
                        className="mt-1 w-full h-9 px-3 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary" />
                    </div>
                    <div>
                      <label className="text-[12px] font-semibold text-on-surface">Cover picture</label>
                      <select value={topic.background} onChange={(e) => setTopic((t) => ({ ...t, background: e.target.value }))}
                        className="mt-1 w-full h-9 px-2.5 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary">
                        <option value="ai">AI-made picture from the headline</option>
                        <option value="brand">Brand colours (no photo)</option>
                      </select>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="bg-surface-container-lowest p-4 sm:p-5 rounded-2xl border border-outline-variant/30 shadow-xs space-y-4">
              <StepTitle n={2} title="Single image or carousel?" sub="A carousel is a swipe post with several images" />
              <div className="grid grid-cols-2 gap-2">
                {[
                  { id: 'single', icon: 'image', title: 'Single image', sub: 'Just the cover' },
                  { id: 'carousel', icon: 'view_carousel', title: 'Carousel', sub: 'Cover + key points + follow us' },
                ].map((o) => (
                  <button key={o.id} type="button" onClick={() => setMode(o.id)}
                    className={`p-3 rounded-xl border text-left flex items-start gap-2.5 cursor-pointer ${mode === o.id ? 'border-primary bg-primary/5 ring-1 ring-primary' : 'border-outline-variant/40 hover:bg-surface-container-low'}`}>
                    <span className={`material-symbols-outlined text-[22px] ${mode === o.id ? 'text-primary' : 'text-on-surface-variant'}`}>{o.icon}</span>
                    <span className="min-w-0"><span className="block text-[13px] font-bold text-on-surface">{o.title}</span><span className="block text-[11px] text-on-surface-variant">{o.sub}</span></span>
                  </button>
                ))}
              </div>

              {mode === 'carousel' && (
                <div className="space-y-3 p-3 rounded-xl bg-surface-container-low/50 border border-outline-variant/30">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-[12.5px] font-semibold text-on-surface">Key point slides</span>
                    <div className="inline-flex items-center rounded-lg border border-outline-variant/50 bg-white">
                      <button type="button" onClick={() => setTakeaways((n) => Math.max(1, n - 1))} aria-label="Fewer" className="w-8 h-8 flex items-center justify-center cursor-pointer"><span className="material-symbols-outlined text-[18px]">remove</span></button>
                      <span className="w-8 text-center text-[13px] font-bold">{takeaways}</span>
                      <button type="button" onClick={() => setTakeaways((n) => Math.min(5, n + 1))} aria-label="More" className="w-8 h-8 flex items-center justify-center cursor-pointer"><span className="material-symbols-outlined text-[18px]">add</span></button>
                    </div>
                  </div>
                  <label className="flex items-center justify-between gap-2 text-[12.5px] font-semibold text-on-surface cursor-pointer">
                    <span>Add “{brand?.follow_title || 'Follow us'}” slide at the end</span>
                    <input type="checkbox" checked={outro} onChange={(e) => setOutro(e.target.checked)} className="w-4 h-4 accent-[var(--color-primary,#0B7A4B)]" />
                  </label>
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-[12.5px] font-semibold text-on-surface">Key point backgrounds</span>
                    <select value={takeBg} onChange={(e) => setTakeBg(e.target.value)}
                      className="h-8 px-2 rounded-lg border border-outline-variant/50 bg-white text-[12px]">
                      <option value="ai">AI-made pictures</option>
                      <option value="photo">Same photo, different crop</option>
                      <option value="brand">Brand colours</option>
                    </select>
                  </div>
                </div>
              )}

              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="text-[12.5px] font-semibold text-on-surface">Shape</span>
                <div className="inline-flex p-0.5 rounded-lg bg-surface-container border border-outline-variant/30">
                  {[{ id: '4:5', label: 'Portrait 4:5' }, { id: '1:1', label: 'Square 1:1' }].map((o) => (
                    <button key={o.id} type="button" onClick={() => setSize(o.id)}
                      className={`px-3 py-1 rounded-md text-xs font-semibold cursor-pointer ${size === o.id ? 'bg-surface-container-lowest text-primary shadow-xs' : 'text-on-surface-variant'}`}>{o.label}</button>
                  ))}
                </div>
              </div>

            </div>

            {/* create bar at the end of the form */}
            <div className="p-3 rounded-2xl bg-surface-container-lowest border border-primary/25 shadow-xs space-y-2">
              <div className="flex items-center gap-2 text-[12px] text-on-surface-variant min-w-0">
                <span className="material-symbols-outlined text-[17px] text-primary shrink-0">{mode === 'single' ? 'image' : 'view_carousel'}</span>
                <span className="truncate">
                  <b className="text-on-surface">{mode === 'single' ? '1 image' : `${1 + takeaways + (outro ? 1 : 0)} images`}</b>
                  {' · '}{size === '1:1' ? 'Square' : 'Portrait'}
                  {' · '}{previewStory.title ? `“${previewStory.title.slice(0, 60)}${previewStory.title.length > 60 ? '…' : ''}”` : source === 'link' ? 'paste a link above' : 'type a headline above'}
                </span>
              </div>
              <button type="button" onClick={handleGenerate} disabled={generating || !canGenerate}
                className="w-full h-11 rounded-xl bg-gradient-to-r from-primary to-primary-container text-white text-sm font-bold inline-flex items-center justify-center gap-2 shadow-md hover:opacity-95 cursor-pointer disabled:opacity-60">
                <span className={`material-symbols-outlined text-[19px] ${generating ? 'animate-spin' : ''}`}>{generating ? 'progress_activity' : 'auto_awesome'}</span>
                {generating ? 'Making your images…' : `Create ${mode === 'single' ? 'image' : 'carousel'}`}
              </button>
              {generating && (
                <p className="text-[11.5px] text-center text-on-surface-variant">
                  {(mode === 'carousel' && takeBg === 'ai') || (source === 'topic' && topic.background === 'ai') ? 'AI pictures can take up to a minute.' : 'This takes a few seconds.'}
                </p>
              )}
            </div>
          </div>

          {/* ---------------- right: result */}
          <div id="ai-result" className={`min-w-0 scroll-mt-4 ${result && !showForm ? '' : 'xl:col-span-6'} ${result ? '' : 'xl:self-stretch'}`}>
            {result ? (
              <ResultPanel
                key={result.id}
                wide={!showForm}
                result={result}
                setResult={setResult}
                accounts={postAccounts}
                showToast={showToast}
                onOpenCreatePost={() => {
                  const assets = result.slides.map((s) => ({ id: s.media_id, file_url: s.image_url, file_type: 'image', filename: `slide-${s.index + 1}.jpg` }));
                  navigate('/create-post', { state: { mediaAssets: assets, ideaCaption: result.caption } });
                }}
              />
            ) : (
              <LivePreview brand={brand} story={previewStory} mode={mode} size={size} takeaways={takeaways} outro={outro} generating={generating} />
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function ResultPanel({ result, setResult, accounts, showToast, onOpenCreatePost, wide = false }) {
  const [edits, setEdits] = useState(() => result.slides.map((s) => ({ ...s, keep: true })));
  const [caption, setCaption] = useState(result.caption || '');
  const [saving, setSaving] = useState(false);
  const [reelAsset, setReelAsset] = useState(null);
  const [makingVideo, setMakingVideo] = useState(false);
  const [selected, setSelected] = useState(() => (accounts[0] ? [accounts[0].id] : []));
  const [posting, setPosting] = useState('');
  const [showSchedule, setShowSchedule] = useState(false);
  const [date, setDate] = useState(() => new Date(Date.now() + 86400000).toISOString().slice(0, 10));
  const [time, setTime] = useState('18:00');
  const [done, setDone] = useState(null);
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

  const dirty = edits.some((e, i) => !e.keep || e.text !== result.slides[i]?.text || e.highlight !== result.slides[i]?.highlight || e.tag !== result.slides[i]?.tag);
  const keptCount = edits.filter((e) => e.keep).length;

  const applyEdits = async () => {
    if (keptCount === 0) { showToast('Keep at least one slide.', 'error'); return; }
    setSaving(true);
    try {
      const slides = edits.filter((e) => e.keep).map((e) => ({ index: e.index, text: e.text, tag: e.tag, highlight: e.highlight }));
      const data = await aiImageService.updateSet(result.id, { slides, caption });
      setResult(data);
      showToast('Images updated.', 'success');
    } catch (e) {
      showToast(err(e, 'Could not update the images.'), 'error');
    } finally {
      setSaving(false);
    }
  };

  const post = async (kind) => {
    if (dirty) { showToast('Press “Update images” first so your edits are used.', 'info'); return; }
    if (selected.length === 0) { showToast('Pick at least one account.', 'error'); return; }
    let scheduled;
    if (kind === 'custom') {
      const when = new Date(`${date}T${time || '18:00'}:00`);
      if (Number.isNaN(when.getTime()) || when.getTime() < Date.now() + 60000) { showToast('Pick a time in the future.', 'error'); return; }
      scheduled = when.toISOString();
    }
    setPosting(kind);
    setDone(null);
    try {
      if (caption !== result.caption) await aiImageService.updateSet(result.id, { caption });
      const ids = result.media_ids;
      const postAsReel = !!reelAsset;
      const res = await schedulingService.createPost({
        mode: kind === 'now' ? 'now' : 'schedule',
        dispatch_type: kind,
        scheduled_time: scheduled,
        title: (result.title || 'AI Image post').slice(0, 60),
        caption,
        media_id: postAsReel ? reelAsset.id : ids[0],
        media_ids: postAsReel ? undefined : (ids.length > 1 ? ids : undefined),
        account_ids: selected,
        format_type: postAsReel ? 'reel' : 'feed',
        timezone: tz,
      });
      const postId = res?.post_id || res?.id;
      if (postId) aiImageService.markPosted(result.id, postId).then(setResult).catch(() => {});
      const names = accounts.filter((a) => selected.includes(a.id)).map((a) => (a.platform === 'instagram' ? `@${String(a.username || '').replace(/^@/, '')}` : a.name || a.username)).join(', ');
      const msg = kind === 'now' ? `Posted to ${names}.`
        : res?.formatted_time || res?.schedule_confirmation?.formatted_time
          ? `Scheduled for ${res.formatted_time || res.schedule_confirmation.formatted_time} on ${names}.`
          : `Scheduled on ${names}. See it in Publish.`;
      setDone({ ok: true, msg, permalink: res?.results?.find?.((r) => r.permalink)?.permalink });
      showToast(msg, 'success');
      setShowSchedule(false);
    } catch (e) {
      const m = err(e, 'Could not post. Please try again.');
      setDone({ ok: false, msg: m });
      showToast(m, 'error');
    } finally {
      setPosting('');
    }
  };

  return (
    <div className={wide ? 'grid grid-cols-1 lg:grid-cols-2 gap-4 items-start' : 'space-y-4'}>
      <div className="bg-surface-container-lowest p-4 sm:p-5 rounded-2xl border border-outline-variant/30 shadow-xs space-y-4">
        <StepTitle n={3} title={result.slides.length > 1 ? `Your carousel (${result.slides.length} images)` : 'Your image'} sub={result.slides.length > 1 ? 'Swipe to check every image. Edit the words below if needed.' : 'Check the image. Edit the words below if needed.'} />
        <SlidePreview slides={result.slides} size={result.size} />

        <details className="group rounded-xl border border-outline-variant/40" open={false}>
          <summary className="list-none cursor-pointer px-3 py-2.5 flex items-center justify-between text-[13px] font-semibold text-on-surface">
            <span className="inline-flex items-center gap-1.5"><span className="material-symbols-outlined text-[18px] text-primary">edit</span>Edit words on the images</span>
            <span className="material-symbols-outlined text-[20px] text-on-surface-variant group-open:rotate-180 transition-transform">expand_more</span>
          </summary>
          <div className="px-3 pb-3 space-y-3">
            {edits.map((e, i) => (
              <div key={e.index} className={`p-2.5 rounded-lg border ${e.keep ? 'border-outline-variant/40' : 'border-dashed border-outline-variant/50 opacity-60'} space-y-1.5`}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11.5px] font-bold text-on-surface-variant uppercase tracking-wide">
                    {i + 1}. {e.kind === 'cover' ? 'Cover' : e.kind === 'outro' ? 'Follow us slide' : 'Key point'}
                  </span>
                  {edits.length > 1 && (
                    <button type="button" onClick={() => setEdits((p) => p.map((x, k) => (k === i ? { ...x, keep: !x.keep } : x)))}
                      className="text-[11.5px] font-semibold text-primary hover:underline cursor-pointer">{e.keep ? 'Remove slide' : 'Keep slide'}</button>
                  )}
                </div>
                {e.kind !== 'outro' && e.keep && (
                  <>
                    <textarea rows={2} value={e.text} onChange={(ev) => setEdits((p) => p.map((x, k) => (k === i ? { ...x, text: ev.target.value } : x)))}
                      className="w-full px-2.5 py-2 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary resize-y" />
                    <div className="grid grid-cols-2 gap-2">
                      <label className="text-[11px] text-on-surface-variant">Coloured word
                        <input value={e.highlight || ''} onChange={(ev) => setEdits((p) => p.map((x, k) => (k === i ? { ...x, highlight: ev.target.value } : x)))}
                          placeholder="auto" className="mt-0.5 w-full h-8 px-2 rounded-md border border-outline-variant/50 bg-white text-[12px] text-on-surface" />
                      </label>
                      <label className="text-[11px] text-on-surface-variant">Small tag
                        <input value={e.tag || ''} onChange={(ev) => setEdits((p) => p.map((x, k) => (k === i ? { ...x, tag: ev.target.value } : x)))}
                          className="mt-0.5 w-full h-8 px-2 rounded-md border border-outline-variant/50 bg-white text-[12px] text-on-surface" />
                      </label>
                    </div>
                  </>
                )}
                {e.kind === 'outro' && e.keep && <p className="text-[11.5px] text-on-surface-variant">Change these words in Brand kit.</p>}
              </div>
            ))}
            <button type="button" onClick={applyEdits} disabled={!dirty || saving}
              className="w-full h-9 rounded-lg bg-primary text-on-primary text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50">
              <span className={`material-symbols-outlined text-[17px] ${saving ? 'animate-spin' : ''}`}>{saving ? 'progress_activity' : 'refresh'}</span>
              {saving ? 'Updating…' : 'Update images'}
            </button>
          </div>
        </details>

      </div>

      <div className={`bg-surface-container-lowest p-4 sm:p-5 rounded-2xl border border-outline-variant/30 shadow-xs space-y-3 ${wide ? 'lg:sticky lg:top-4' : ''}`}>
        <StepTitle n={4} title="Caption & post" sub="Check the caption, choose accounts, then post now or pick a time" />
        <div>
          <label htmlFor="ai-caption" className="text-[13px] font-semibold text-on-surface">Caption</label>
          <textarea id="ai-caption" rows={wide ? 8 : 6} value={caption} onChange={(e) => setCaption(e.target.value.slice(0, 2200))}
            className="mt-1 w-full px-3 py-2.5 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary resize-y" />
          <p className="text-[11px] text-on-surface-variant text-right">{caption.length}/2200</p>
        </div>
        <AccountPicker accounts={accounts} selected={selected} onChange={setSelected} />
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => post('now')} disabled={!!posting}
            className="h-10 px-4 rounded-lg bg-primary text-on-primary text-[13px] font-bold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50">
            <span className={`material-symbols-outlined text-[17px] ${posting === 'now' ? 'animate-spin' : ''}`}>{posting === 'now' ? 'progress_activity' : 'send'}</span>Post now
          </button>
          <button type="button" onClick={() => post('queue')} disabled={!!posting}
            className="h-10 px-4 rounded-lg bg-primary/10 text-primary text-[13px] font-bold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50">
            <span className="material-symbols-outlined text-[17px]">layers</span>Add to queue
          </button>
          <button type="button" onClick={() => setShowSchedule((v) => !v)} disabled={!!posting}
            className={`h-10 px-4 rounded-lg border text-[13px] font-bold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 ${showSchedule ? 'border-primary text-primary bg-primary/5' : 'border-outline-variant/50 text-on-surface hover:bg-surface-container'}`}>
            <span className="material-symbols-outlined text-[17px]">schedule_send</span>Schedule
          </button>
          <button type="button" onClick={onOpenCreatePost}
            className="h-10 px-3 rounded-lg text-[12.5px] font-semibold text-on-surface-variant hover:text-primary inline-flex items-center gap-1 cursor-pointer">
            More options<span className="material-symbols-outlined text-[16px]">open_in_new</span>
          </button>
          <button
            type="button"
            disabled={makingVideo || !!posting}
            onClick={async () => {
              setMakingVideo(true);
              try {
                const res = await aiImageService.makeVideo(result.id, 4);
                setReelAsset(res.asset);
                showToast('MP4 Reel video ready! Click "Post now" to publish as an Instagram Reel.', 'success');
              } catch (e) {
                showToast(err(e, 'Could not build Reel video.'), 'error');
              } finally {
                setMakingVideo(false);
              }
            }}
            className="h-10 px-3.5 rounded-lg bg-gradient-to-r from-fuchsia-600 to-rose-500 text-white text-[12.5px] font-bold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <span className={`material-symbols-outlined text-[17px] ${makingVideo ? 'animate-spin' : ''}`}>{makingVideo ? 'progress_activity' : 'movie'}</span>
            {makingVideo ? 'Rendering MP4…' : reelAsset ? 'Rebuild Video' : 'Make Video Reel'}
          </button>
        </div>
        {reelAsset && (
          <div className="p-3 rounded-xl border border-fuchsia-500/30 bg-fuchsia-500/5 space-y-2">
            <div className="flex items-center justify-between text-xs font-bold text-on-surface">
              <span>MP4 Reel Ready ({reelAsset.duration || 'video'}) — clicking &ldquo;Post now&rdquo; will publish as a Reel</span>
              <button type="button" onClick={() => setReelAsset(null)} className="text-on-surface-variant hover:text-error cursor-pointer">
                Use images instead
              </button>
            </div>
            {reelAsset.file_url && (
              <video src={reelAsset.file_url} controls className="w-full max-h-56 rounded-lg bg-black object-contain" />
            )}
          </div>
        )}
        {showSchedule && (
          <div className="p-3 rounded-xl border border-primary/30 bg-primary/5 grid grid-cols-1 sm:grid-cols-3 gap-2 items-end">
            <label className="text-[11.5px] font-semibold text-on-surface">Date
              <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="mt-1 w-full h-9 px-2 rounded-lg border border-outline-variant/50 bg-white text-[13px]" />
            </label>
            <label className="text-[11.5px] font-semibold text-on-surface">Time ({tz})
              <input type="time" value={time} onChange={(e) => setTime(e.target.value)} className="mt-1 w-full h-9 px-2 rounded-lg border border-outline-variant/50 bg-white text-[13px]" />
            </label>
            <button type="button" onClick={() => post('custom')} disabled={!!posting}
              className="h-9 rounded-lg bg-primary text-on-primary text-[12.5px] font-bold cursor-pointer disabled:opacity-50">
              {posting === 'custom' ? 'Scheduling…' : 'Schedule for this time'}
            </button>
          </div>
        )}
        {done && (
          <div role="status" className={`p-3 rounded-xl text-[12.5px] flex items-start gap-2 ${done.ok ? 'bg-emerald-500/10 text-emerald-800' : 'bg-error-container/40 text-error'}`}>
            <span className="material-symbols-outlined text-[18px]">{done.ok ? 'check_circle' : 'error'}</span>
            <span className="flex-1">{done.msg}</span>
            {done.permalink && <a href={done.permalink} target="_blank" rel="noreferrer" className="font-bold underline">View post</a>}
          </div>
        )}
      </div>
    </div>
  );
}

const STRONG = ['new', 'first', 'launch', 'launches', 'ai', 'free', 'record', 'biggest', 'breaking', 'official', 'now', 'top'];
function splitHighlight(text) {
  const words = (text || '').split(/\s+/).filter(Boolean);
  const clean = (w) => w.toLowerCase().replace(/[^\w%$]/g, '');
  let idx = words.findIndex((w) => STRONG.includes(clean(w)));
  if (idx < 0) idx = words.findIndex((w) => /\d/.test(w));
  if (idx < 0 && words.length) {
    let best = 0;
    words.forEach((w, k) => { if (clean(w).length > clean(words[best]).length) best = k; });
    idx = best;
  }
  return { words, idx };
}

const VIVID = ['#FF6B35', '#00C8FF', '#7C4DFF', '#00E676', '#FF4081', '#FFC400', '#29B6F6', '#FF5252', '#1DE9B6', '#D500F9'];
function previewColour(text, fallback) {
  if (!text) return fallback;
  let h = 0;
  for (let i = 0; i < text.length; i += 1) h = (h * 31 + text.charCodeAt(i)) >>> 0;
  return VIVID[h % VIVID.length];
}

function LivePreview({ brand, story, mode, size, takeaways, outro, generating }) {
  const accent = brand?.auto_colors === false ? (brand?.accent_color || '#FF5A1F') : previewColour(story.title, brand?.accent_color || '#FF5A1F');
  const ratio = size === '1:1' ? '1 / 1' : '4 / 5';
  const { words, idx } = splitHighlight(story.title || 'Your headline will appear here with one coloured word');
  const extra = mode === 'carousel' ? takeaways + (outro ? 1 : 0) : 0;
  const [wide, setWide] = useState(false);
  useEffect(() => { setWide(false); }, [story.image, size]);
  return (
    <div className="rounded-2xl border border-outline-variant/40 bg-surface-container-lowest p-4 sm:p-5 space-y-3 xl:sticky xl:top-4">
      <div className="flex items-center justify-between gap-2">
        <span>
          <span className="block text-[14px] font-bold text-on-surface">Quick preview</span>
          <span className="block text-[11.5px] text-on-surface-variant">{story.auto && story.title ? 'Newest story we’ll use. Pick another on the left if you like.' : 'Updates as you choose. The real images are made when you press Create.'}</span>
        </span>
      </div>
      <div className="flex items-end justify-center gap-3">
        <div className="relative w-[230px] sm:w-[260px] shrink-0">
          {extra > 0 && <div className="absolute inset-0 translate-x-3 -translate-y-3 rounded-xl bg-neutral-700/40" />}
          {extra > 1 && <div className="absolute inset-0 translate-x-1.5 -translate-y-1.5 rounded-xl bg-neutral-700/60" />}
          <div className="relative rounded-xl overflow-hidden shadow-lg bg-neutral-900" style={{ aspectRatio: ratio }}>
            {story.image ? (
              wide ? (
                <>
                  <img src={story.image} alt="" referrerPolicy="no-referrer" className="absolute inset-0 w-full h-full object-cover blur-xl scale-110 opacity-60" />
                  <img src={story.image} alt="" referrerPolicy="no-referrer" className="absolute left-0 right-0 w-full h-auto shadow-xl" style={{ top: '40%', transform: 'translateY(-50%)' }} />
                </>
              ) : (
                <img src={story.image} alt="" referrerPolicy="no-referrer" className="absolute inset-0 w-full h-full object-cover"
                  onLoad={(e) => setWide(e.currentTarget.naturalWidth / e.currentTarget.naturalHeight > (size === '1:1' ? 1.35 : 1.08))} />
              )
            ) : <div className="absolute inset-0 bg-gradient-to-br from-indigo-900 via-slate-900 to-black" />}
            <div className="absolute inset-0 bg-gradient-to-b from-black/40 via-transparent to-black/95" />
            {generating && (
              <div className="absolute inset-0 z-10 bg-black/55 backdrop-blur-[2px] flex flex-col items-center justify-center gap-2 text-white">
                <span className="material-symbols-outlined text-[30px] animate-spin">progress_activity</span>
                <span className="text-[12px] font-semibold">Making your images…</span>
              </div>
            )}
            <div className="absolute inset-0 p-3 flex flex-col justify-between">
              <span className="self-start inline-flex items-center gap-1 pl-1 pr-2 py-0.5 rounded-full bg-black/70 text-white text-[9px] font-bold" style={{ border: `1.5px solid ${accent}` }}>
                {brand?.logo_url && <img src={brand.logo_url} alt="" className="w-3.5 h-3.5 rounded-full object-contain bg-neutral-900" />}
                {(brand?.brand_name || 'YOUR BRAND').toUpperCase()}
              </span>
              <span>
                {brand?.tag_style === 'filled'
                  ? <span className="inline-block px-1.5 py-px rounded text-white text-[7.5px] font-bold mb-1" style={{ background: accent }}>{(story.source || 'NEWS').toUpperCase()}</span>
                  : <span className="block mb-1"><span className="block w-4 h-0.5 rounded mb-0.5" style={{ background: accent }} /><span className="text-white/85 text-[7.5px] font-medium">{(story.source || 'NEWS').toUpperCase()}</span></span>}
                <span className={`block font-extrabold leading-snug text-[13px] sm:text-[14px] line-clamp-4 ${story.title ? 'text-white' : 'text-white/60'}`}>
                  {words.map((w, k) => <span key={k} style={k === idx ? { color: accent } : undefined}>{w}{k < words.length - 1 ? ' ' : ''}</span>)}
                </span>
                {brand?.watermark && <span className="block text-right text-white/75 text-[7px] mt-1 truncate">{brand.watermark}</span>}
              </span>
            </div>
          </div>
        </div>
      </div>
      <p className="text-center text-[12px] text-on-surface-variant">
        {mode === 'single' ? 'Single image' : `Carousel: cover + ${takeaways} key point${takeaways === 1 ? '' : 's'}${outro ? ' + follow us' : ''}`}
      </p>
    </div>
  );
}
