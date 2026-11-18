import React, { useEffect, useRef, useState } from 'react';
import { useToast } from '../../context/ToastContext';
import aiImageService from '../../services/aiImageService';

const FIELDS = ['brand_name', 'handle', 'website', 'accent_color', 'color2', 'color3',
  'follow_title', 'follow_sub_1', 'follow_sub_2', 'default_size', 'watermark', 'tag_style'];

function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="text-[12.5px] font-semibold text-on-surface">{label}</span>
      {hint && <span className="ml-1 text-[11px] text-on-surface-variant">{hint}</span>}
      <div className="mt-1">{children}</div>
    </label>
  );
}

const inputCls = 'w-full h-9 px-3 rounded-lg border border-outline-variant/50 bg-white text-[13px] focus:outline-none focus:border-primary disabled:bg-surface-container-low disabled:text-on-surface-variant';

export default function BrandKitTab({ brand, onSaved }) {
  const { showToast } = useToast();
  const [form, setForm] = useState(null);
  const [tags, setTags] = useState('');
  const [feeds, setFeeds] = useState('');
  const [logoFile, setLogoFile] = useState(null);
  const [logoPreview, setLogoPreview] = useState('');
  const [removeLogo, setRemoveLogo] = useState(false);
  const [saving, setSaving] = useState(false);
  const fileRef = useRef(null);

  useEffect(() => {
    if (!brand) return;
    const f = {};
    FIELDS.forEach((k) => { f[k] = brand[k] ?? ''; });
    f.auto_colors = brand.auto_colors !== false;
    setForm(f);
    setTags((brand.hashtags || []).join(' '));
    setFeeds((brand.feeds || []).join('\n'));
    setLogoPreview(brand.logo_url || '');
    setLogoFile(null);
    setRemoveLogo(false);
  }, [brand]);

  if (!form) return <p className="text-sm text-on-surface-variant">Loading brand kit…</p>;
  const canEdit = !!brand?.can_edit;
  const set = (k) => (e) => setForm((p) => ({ ...p, [k]: e.target.value }));

  const pickLogo = (file) => {
    if (!file) return;
    if (!/^image\//.test(file.type)) { showToast('Choose a PNG or JPG image.', 'error'); return; }
    if (file.size > 5 * 1024 * 1024) { showToast('Logo must be smaller than 5 MB.', 'error'); return; }
    setLogoFile(file);
    setRemoveLogo(false);
    setLogoPreview(URL.createObjectURL(file));
  };

  const save = async () => {
    if (!form.brand_name.trim()) { showToast('Brand name cannot be empty.', 'error'); return; }
    setSaving(true);
    try {
      const data = await aiImageService.saveBrand({ ...form, auto_colors: form.auto_colors ? 'true' : 'false', hashtags: tags, feeds }, logoFile, removeLogo);
      onSaved(data);
      showToast('Brand kit saved. New images will use it.', 'success');
    } catch (e) {
      showToast(e?.response?.data?.error || 'Could not save the brand kit.', 'error');
    } finally {
      setSaving(false);
    }
  };

  const accent = form.accent_color || '#FF5A1F';
  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
      <div className="xl:col-span-7 space-y-4 min-w-0">
        {!canEdit && (
          <p className="p-3 rounded-xl bg-surface-container text-[12.5px] text-on-surface-variant">Only an admin can change the brand kit. You can still create images with it.</p>
        )}
        <div className="bg-surface-container-lowest p-4 sm:p-5 rounded-2xl border border-outline-variant/30 shadow-xs space-y-4">
          <div>
            <p className="text-[15px] font-bold text-on-surface">Your logo and brand name</p>
            <p className="text-[12px] text-on-surface-variant">That’s all we need. Every post gets its own colour automatically.</p>
          </div>
          <div className="flex items-center gap-4 flex-wrap">
            <div className="w-20 h-20 rounded-2xl bg-neutral-900 flex items-center justify-center overflow-hidden border border-outline-variant/30">
              {logoPreview && !removeLogo ? <img src={logoPreview} alt="Logo" className="w-16 h-16 object-contain" />
                : <span className="material-symbols-outlined text-white/40 text-[32px]">image</span>}
            </div>
            <div className="flex flex-col gap-1.5">
              <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => { pickLogo(e.target.files?.[0]); e.target.value = ''; }} />
              <div className="flex gap-2">
                <button type="button" disabled={!canEdit} onClick={() => fileRef.current?.click()}
                  className="h-9 px-3.5 rounded-lg bg-primary text-on-primary text-[12.5px] font-semibold cursor-pointer disabled:opacity-50">{logoPreview && !removeLogo ? 'Change logo' : 'Upload logo'}</button>
                {logoPreview && !removeLogo && (
                  <button type="button" disabled={!canEdit} onClick={() => { setRemoveLogo(true); setLogoFile(null); }}
                    className="h-9 px-3 rounded-lg border border-outline-variant/50 text-[12.5px] font-semibold cursor-pointer disabled:opacity-50">Remove</button>
                )}
              </div>
              <span className="text-[11px] text-on-surface-variant">PNG with a see-through background looks best.</span>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Brand name" hint="(top-left on every image)"><input disabled={!canEdit} value={form.brand_name} onChange={set('brand_name')} maxLength={40} placeholder="e.g. ANGEL NEWS" className={inputCls} /></Field>
            <Field label="Small text at the bottom" hint="(optional)"><input disabled={!canEdit} value={form.watermark} onChange={set('watermark')} maxLength={60} placeholder="e.g. vennila@developer" className={inputCls} /></Field>
          </div>
        </div>

        <details className="group bg-surface-container-lowest rounded-2xl border border-outline-variant/30 shadow-xs">
          <summary className="list-none cursor-pointer p-4 sm:p-5 flex items-center justify-between">
            <span>
              <span className="block text-[14px] font-bold text-on-surface">More settings <span className="font-normal text-on-surface-variant">(optional)</span></span>
              <span className="block text-[11.5px] text-on-surface-variant">Handle, hashtags, “Follow us” words and news sources. The defaults work fine.</span>
            </span>
            <span className="material-symbols-outlined text-on-surface-variant group-open:rotate-180 transition-transform">expand_more</span>
          </summary>
          <div className="px-4 sm:px-5 pb-5 space-y-5">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Source label style">
              <select disabled={!canEdit} value={form.tag_style || 'line'} onChange={set('tag_style')} className={inputCls}>
                <option value="line">Thin line + small text (ENGADGET)</option>
                <option value="filled">Coloured box</option>
              </select>
            </Field>
            <label className="flex items-center gap-2 text-[12.5px] font-semibold text-on-surface sm:pt-6 cursor-pointer">
              <input type="checkbox" disabled={!canEdit} checked={!!form.auto_colors} onChange={(e) => setForm((p) => ({ ...p, auto_colors: e.target.checked }))} />
              Match each post’s colour to its photo
            </label>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <Field label="Instagram handle"><input disabled={!canEdit} value={form.handle} onChange={set('handle')} placeholder="bizentrix" maxLength={60} className={inputCls} /></Field>
            <Field label="Website"><input disabled={!canEdit} value={form.website} onChange={set('website')} placeholder="bizentrix.com" maxLength={120} className={inputCls} /></Field>
          </div>

        <div className="space-y-4">
          <p className="text-[13px] font-bold text-on-surface">“Follow us” slide &amp; caption</p>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <Field label="Big title"><input disabled={!canEdit} value={form.follow_title} onChange={set('follow_title')} maxLength={24} className={inputCls} /></Field>
            <Field label="Line 1"><input disabled={!canEdit} value={form.follow_sub_1} onChange={set('follow_sub_1')} maxLength={24} className={inputCls} /></Field>
            <Field label="Line 2"><input disabled={!canEdit} value={form.follow_sub_2} onChange={set('follow_sub_2')} maxLength={24} className={inputCls} /></Field>
          </div>
          <Field label="Hashtags" hint="(added to every caption, your brand name is added too)">
            <input disabled={!canEdit} value={tags} onChange={(e) => setTags(e.target.value)} placeholder="#News #TechNews #India #TamilNadu" className={inputCls} />
          </Field>
          <Field label="Default shape">
            <select disabled={!canEdit} value={form.default_size} onChange={set('default_size')} className={inputCls}>
              <option value="4:5">Portrait 4:5 (recommended)</option>
              <option value="1:1">Square 1:1</option>
            </select>
          </Field>
        </div>

        <div className="space-y-3">
          <p className="text-[13px] font-bold text-on-surface">News sources</p>
          <p className="text-[12px] text-on-surface-variant">News website feeds (RSS), one per line. Leave empty to use our list of {brand.default_feeds?.length || 10} tech sites.</p>
          <textarea disabled={!canEdit} rows={4} value={feeds} onChange={(e) => setFeeds(e.target.value)}
            placeholder={(brand.default_feeds || []).slice(0, 3).join('\n')}
            className="w-full px-3 py-2 rounded-lg border border-outline-variant/50 bg-white text-[12.5px] font-mono focus:outline-none focus:border-primary disabled:bg-surface-container-low" />
        </div>

          </div>
        </details>

        {canEdit && (
          <button type="button" onClick={save} disabled={saving}
            className="h-11 px-6 rounded-xl bg-primary text-on-primary text-sm font-bold inline-flex items-center gap-2 cursor-pointer disabled:opacity-50">
            <span className={`material-symbols-outlined text-[18px] ${saving ? 'animate-spin' : ''}`}>{saving ? 'progress_activity' : 'save'}</span>
            {saving ? 'Saving…' : 'Save brand kit'}
          </button>
        )}
      </div>

      {/* live mini preview */}
      <div className="xl:col-span-5 xl:sticky xl:top-4 space-y-2">
        <p className="text-[12px] font-semibold text-on-surface-variant uppercase tracking-wide">Preview</p>
        <div className="grid grid-cols-2 gap-3">
          <div className="rounded-xl overflow-hidden shadow-md" style={{ aspectRatio: form.default_size === '1:1' ? '1 / 1' : '4 / 5' }}>
            <div className="h-full flex flex-col justify-between p-3 bg-gradient-to-b from-slate-500 via-slate-800 to-black">
              <span className="self-start inline-flex items-center gap-1.5 pl-1 pr-2.5 py-1 rounded-full bg-black/60 text-white text-[10px] font-bold max-w-full" style={{ border: `2px solid ${accent}` }}>
                {logoPreview && !removeLogo ? <img src={logoPreview} alt="" className="w-4 h-4 rounded-full object-contain bg-neutral-900" /> : null}
                <span className="truncate">{(form.brand_name || 'YOUR BRAND').toUpperCase()}</span>
              </span>
              <span>
                {form.tag_style === 'filled'
                  ? <span className="inline-block px-1.5 py-0.5 rounded text-white text-[8px] font-bold mb-1.5" style={{ background: accent }}>ENGADGET</span>
                  : <span className="block mb-1.5"><span className="block w-4 h-0.5 rounded mb-1" style={{ background: accent }} /><span className="text-white/85 text-[8px] font-medium">ENGADGET</span></span>}
                <span className="block text-white text-[13px] font-extrabold leading-snug"><span style={{ color: accent }}>Apple</span> may introduce a photo authentication tool</span>
                {form.watermark && <span className="block text-right text-white/75 text-[7px] mt-1.5 truncate">{form.watermark}</span>}
              </span>
            </div>
          </div>
          <div className="rounded-xl overflow-hidden shadow-md bg-black flex flex-col items-center justify-center text-center p-3 gap-1.5" style={{ aspectRatio: form.default_size === '1:1' ? '1 / 1' : '4 / 5' }}>
            <span className="text-white text-[20px] font-extrabold tracking-wider" style={{ fontFamily: 'Georgia, serif' }}>{(form.follow_title || 'FOLLOW US').toUpperCase()}</span>
            <span className="text-[9px] font-bold tracking-[0.2em]">
              <span style={{ color: form.color2 }}>{(form.follow_sub_1 || '').toUpperCase()}</span>{' '}
              <span style={{ color: form.color3 }}>{(form.follow_sub_2 || '').toUpperCase()}</span>
            </span>
            <span className="w-14 h-px" style={{ background: form.color2 }} />
            <span className="mt-3 flex items-center gap-1.5 text-white text-[13px] font-bold">
              {logoPreview && !removeLogo ? <img src={logoPreview} alt="" className="w-5 h-5 object-contain" /> : null}
              {form.brand_name}
            </span>
          </div>
        </div>
        <p className="text-[11px] text-on-surface-variant">This is a quick preview. The real images are drawn in full size when you create a post.</p>
      </div>
    </div>
  );
}
