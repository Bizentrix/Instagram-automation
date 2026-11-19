import React, { useState } from 'react';

/**
 * Phone mockup that shows how the post will look on the selected channel:
 * Instagram feed post, Instagram Reel (vertical video) or Facebook Page post.
 */

function Avatar({ src, fallback, ring = false, size = 32 }) {
  const img = (
    <img
      alt=""
      referrerPolicy="no-referrer"
      src={src || fallback}
      onError={(e) => {
        e.currentTarget.src = fallback;
      }}
      style={{ width: size, height: size }}
      className="rounded-full object-cover bg-white"
    />
  );
  if (!ring) return img;
  return (
    <span className="p-[2px] rounded-full bg-gradient-to-tr from-amber-400 via-rose-500 to-fuchsia-600 inline-flex">
      <span className="p-[1.5px] rounded-full bg-white inline-flex">{img}</span>
    </span>
  );
}

function Icon({ name, className = '', fill = false }) {
  return (
    <span
      className={`material-symbols-outlined ${className}`}
      style={fill ? { fontVariationSettings: "'FILL' 1" } : undefined}
      aria-hidden="true"
    >
      {name}
    </span>
  );
}

function Caption({ handle, text, placeholder, clamp }) {
  const [expanded, setExpanded] = useState(false);
  const body = text?.trim();
  const long = body && (body.length > 110 || body.split('\n').length > 2);
  return (
    <div>
      <p className={`text-[12px] leading-[1.45] text-neutral-900 whitespace-pre-line ${!expanded && clamp ? 'line-clamp-2' : ''}`}>
        {handle && <span className="font-semibold mr-1">{handle}</span>}
        {body || <span className="text-neutral-400">{placeholder}</span>}
      </p>
      {long && (
        <button type="button" onClick={() => setExpanded((v) => !v)} className="text-[12px] text-neutral-400">
          {expanded ? 'less' : 'more'}
        </button>
      )}
    </div>
  );
}

function EmptyMedia({ tall }) {
  return (
    <div
      className={`w-full ${tall ? 'h-full' : 'aspect-square'} flex flex-col items-center justify-center gap-2 bg-gradient-to-br from-violet-50 via-white to-rose-50 text-neutral-400`}
    >
      <span className="w-12 h-12 rounded-2xl bg-white shadow-sm flex items-center justify-center">
        <Icon name="add_photo_alternate" className="text-[26px] text-violet-400" />
      </span>
      <span className="text-[11px] font-medium">Your photo or video appears here</span>
    </div>
  );
}

function Media({ url, type, poster, ratio, fill }) {
  // Natural shape of the photo/video, clamped like Instagram/Facebook feeds do (4:5 portrait .. 1.91:1 landscape)
  const [natural, setNatural] = useState(null);
  if (!url) return <EmptyMedia tall={fill} />;
  let style;
  let cls = 'w-full';
  if (fill) {
    cls += ' h-full';
  } else if (ratio === '1:1') {
    style = { aspectRatio: '1 / 1' };
  } else {
    const r = natural ? Math.min(1.91, Math.max(0.8, natural)) : 0.8;
    style = { aspectRatio: String(r) };
  }
  const onImg = (e) => {
    const { naturalWidth: w, naturalHeight: h } = e.currentTarget;
    if (w && h) setNatural(w / h);
  };
  const onVid = (e) => {
    const { videoWidth: w, videoHeight: h } = e.currentTarget;
    if (w && h) setNatural(w / h);
  };
  if (fill) {
    // Reel: full-screen 9:16 like the real Reel - photo centred over a blurred copy of itself
    const vertical = natural && natural < 0.62;
    return (
      <div className="relative w-full h-full bg-neutral-950 overflow-hidden">
        {!vertical && (type === 'video'
          ? <video src={url} muted loop autoPlay playsInline aria-hidden className="absolute inset-0 w-full h-full object-cover blur-xl scale-110 opacity-70" />
          : <img src={url} alt="" aria-hidden className="absolute inset-0 w-full h-full object-cover blur-xl scale-110 opacity-70" />)}
        {type === 'video' ? (
          <video src={url} poster={poster || undefined} muted loop autoPlay playsInline onLoadedMetadata={onVid}
            className={`relative w-full h-full ${vertical ? 'object-cover' : 'object-contain'}`} />
        ) : (
          <img alt="Post preview" src={url} onLoad={onImg} className={`relative w-full h-full ${vertical ? 'object-cover' : 'object-contain'}`} />
        )}
      </div>
    );
  }
  return (
    <div className={`${cls} bg-neutral-950 overflow-hidden flex items-center justify-center`} style={style}>
      {type === 'video' ? (
        <video src={url} poster={poster || undefined} muted loop autoPlay playsInline onLoadedMetadata={onVid} className="w-full h-full object-cover" />
      ) : (
        <img alt="Post preview" src={url} onLoad={onImg} className="w-full h-full object-cover" />
      )}
    </div>
  );
}

function CarouselMedia({ list, ratio }) {
  const [i, setI] = useState(0);
  const idx = Math.min(i, list.length - 1);
  const cur = list[idx] || {};
  return (
    <div className="relative">
      <Media url={cur.url} type={cur.type} poster={cur.poster} ratio={ratio} />
      <span className="absolute top-2 right-2 px-2 py-0.5 rounded-full bg-black/60 text-white text-[10.5px] font-semibold">
        {idx + 1}/{list.length}
      </span>
      {idx > 0 && (
        <button type="button" onClick={() => setI(idx - 1)} aria-label="Previous photo"
          className="absolute left-1.5 top-1/2 -translate-y-1/2 w-6 h-6 rounded-full bg-white/85 text-neutral-800 flex items-center justify-center shadow cursor-pointer">
          <Icon name="chevron_left" className="text-[18px]" />
        </button>
      )}
      {idx < list.length - 1 && (
        <button type="button" onClick={() => setI(idx + 1)} aria-label="Next photo"
          className="absolute right-1.5 top-1/2 -translate-y-1/2 w-6 h-6 rounded-full bg-white/85 text-neutral-800 flex items-center justify-center shadow cursor-pointer">
          <Icon name="chevron_right" className="text-[18px]" />
        </button>
      )}
    </div>
  );
}

function CarouselDots({ count, active = 0 }) {
  if (count < 2) return null;
  return (
    <span className="flex items-center gap-1">
      {Array.from({ length: Math.min(count, 10) }).map((_, k) => (
        <span key={k} className={`w-1.5 h-1.5 rounded-full ${k === active ? 'bg-sky-500' : 'bg-neutral-300'}`} />
      ))}
    </span>
  );
}

function FacebookPhotoGrid({ list }) {
  const shown = list.slice(0, 4);
  const extra = list.length - shown.length;
  return (
    <div className={`grid gap-0.5 bg-white ${shown.length === 2 ? 'grid-cols-2' : 'grid-cols-2'}`}>
      {shown.map((m, k) => (
        <div key={k} className={`relative bg-neutral-200 overflow-hidden ${shown.length === 3 && k === 0 ? 'col-span-2 aspect-[2/1]' : 'aspect-square'}`}>
          {m.type === 'video'
            ? <video src={m.url} poster={m.poster || undefined} muted className="w-full h-full object-cover" />
            : <img src={m.url} alt="" className="w-full h-full object-cover" />}
          {extra > 0 && k === shown.length - 1 && (
            <span className="absolute inset-0 bg-black/45 text-white text-xl font-bold flex items-center justify-center">+{extra}</span>
          )}
        </div>
      ))}
    </div>
  );
}

function SongTag({ song, dark }) {
  if (!song) return null;
  return (
    <p className={`flex items-center gap-1 text-[11px] ${dark ? 'text-white/90' : 'text-neutral-700'} truncate`}>
      <Icon name="music_note" className="text-[14px]" />
      <span className="truncate">{song.title}{song.artist ? ` · ${song.artist}` : ''}</span>
    </p>
  );
}

function StatusBar({ dark }) {
  return (
    <div className={`flex items-center justify-between px-7 pt-[13px] pb-1.5 text-[12px] font-semibold ${dark ? 'text-white' : 'text-neutral-900'}`}>
      <span>9:41</span>
      <span className="flex items-center gap-1">
        <Icon name="signal_cellular_alt" className="text-[14px]" />
        <Icon name="wifi" className="text-[14px]" />
        <Icon name="battery_full" className="text-[14px] rotate-90" />
      </span>
    </div>
  );
}

function withCollaborators(handle, collaborators = []) {
  if (!collaborators.length) return handle;
  if (collaborators.length === 1) return `${handle} and ${collaborators[0]}`;
  return `${handle} and ${collaborators.length} others`;
}

function InstagramFeed({ handle, avatar, fallback, location, caption, firstComment, media, mediaList = [], song, collaborators = [] }) {
  return (
    <div className="bg-white">
      <div className="flex items-center justify-between px-3 h-11 border-b border-neutral-100">
        <span className="text-[17px] font-semibold tracking-tight text-neutral-900">Instagram</span>
        <span className="flex items-center gap-3 text-neutral-900">
          <Icon name="favorite" className="text-[20px]" />
          <Icon name="chat_bubble" className="text-[19px]" />
        </span>
      </div>
      <div className="flex items-center justify-between px-3 py-2">
        <div className="flex items-center gap-2 min-w-0">
          <Avatar src={avatar} fallback={fallback} ring size={28} />
          <div className="min-w-0 leading-tight">
            <p className="text-[12px] font-semibold text-neutral-900 truncate">{withCollaborators(handle, collaborators)}</p>
            {location && <p className="text-[10.5px] text-neutral-700 truncate">{location}</p>}
            {song && <SongTag song={song} />}
          </div>
        </div>
        <Icon name="more_horiz" className="text-[18px] text-neutral-700" />
      </div>
      {mediaList.length > 1 ? <CarouselMedia list={mediaList} ratio={media.ratio} /> : <Media {...media} />}
      <div className="relative flex items-center justify-between px-3 pt-2.5 pb-1 text-neutral-900">
        <span className="flex items-center gap-3.5">
          <Icon name="favorite" className="text-[22px]" />
          <Icon name="mode_comment" className="text-[21px] -scale-x-100" />
          <Icon name="send" className="text-[21px] -rotate-12" />
        </span>
        <span className="absolute left-1/2 -translate-x-1/2"><CarouselDots count={mediaList.length} /></span>
        <Icon name="bookmark" className="text-[22px]" />
      </div>
      <div className="px-3 pb-3 space-y-1">
        <p className="text-[12px] font-semibold text-neutral-900">Be the first to like this</p>
        <Caption handle={handle} text={caption} placeholder="Your caption will appear here…" clamp />
        {firstComment ? (
          <p className="text-[12px] text-neutral-900 line-clamp-1">
            <span className="font-semibold mr-1">{handle}</span>
            {firstComment}
          </p>
        ) : null}
        <p className="text-[10px] uppercase tracking-wide text-neutral-400 pt-0.5">Just now</p>
      </div>
    </div>
  );
}

function InstagramReel({ handle, avatar, fallback, location, caption, firstComment, media, song, collaborators = [] }) {
  return (
    <div className="relative h-[min(580px,calc(100vh-6rem))] min-h-[460px] max-h-[600px] bg-neutral-950">
      <div className="absolute inset-0">
        <Media {...media} fill />
      </div>
      <div className="absolute inset-0 bg-gradient-to-b from-black/40 via-transparent to-black/70 pointer-events-none" />
      <div className="absolute top-0 inset-x-0">
        <StatusBar dark />
        <div className="flex items-center justify-between px-4 pt-1 text-white">
          <span className="text-[17px] font-semibold">Reels</span>
          <Icon name="photo_camera" className="text-[22px]" />
        </div>
      </div>
      <div className="absolute right-3 bottom-24 flex flex-col items-center gap-4 text-white text-[10px] font-semibold">
        <span className="flex flex-col items-center gap-0.5"><Icon name="favorite" className="text-[26px]" />Like</span>
        <span className="flex flex-col items-center gap-0.5">
          <Icon name="mode_comment" className="text-[25px] -scale-x-100" />
          {firstComment ? '1' : '0'}
        </span>
        <span className="flex flex-col items-center gap-0.5"><Icon name="send" className="text-[24px] -rotate-12" />Share</span>
        <Icon name="more_horiz" className="text-[22px]" />
      </div>
      <div className="absolute left-3 right-14 bottom-5 text-white space-y-2">
        <div className="flex items-center gap-2">
          <Avatar src={avatar} fallback={fallback} size={28} />
          <span className="text-[12.5px] font-semibold truncate">{withCollaborators(handle, collaborators)}</span>
          <span className="px-2 py-0.5 rounded-md border border-white/70 text-[10.5px] font-semibold">Follow</span>
        </div>
        {location && (
          <p className="flex items-center gap-1 text-[11px] text-white/90 truncate">
            <Icon name="location_on" className="text-[13px]" /> {location}
          </p>
        )}
        <p className="text-[12px] leading-snug line-clamp-2 whitespace-pre-line drop-shadow">
          {caption?.trim() || <span className="text-white/60">Your caption will appear here…</span>}
        </p>
        {song ? <SongTag song={song} dark /> : (
          <p className="flex items-center gap-1 text-[11px] text-white/85">
            <Icon name="music_note" className="text-[14px]" /> Original audio
          </p>
        )}
      </div>
    </div>
  );
}

function FacebookPost({ handle, avatar, fallback, location, caption, firstComment, media, mediaList = [] }) {
  return (
    <div className="bg-neutral-100">
      <div className="flex items-center justify-between px-3 h-11 bg-white border-b border-neutral-200">
        <span className="text-[17px] font-semibold tracking-tight text-neutral-900">Facebook</span>
        <span className="flex items-center gap-2">
          {['search', 'chat'].map((n) => (
            <span key={n} className="w-7 h-7 rounded-full bg-neutral-100 flex items-center justify-center">
              <Icon name={n} className="text-[17px] text-neutral-800" />
            </span>
          ))}
        </span>
      </div>
      <div className="bg-white mt-2">
        <div className="flex items-start justify-between px-3 pt-3">
          <div className="flex items-center gap-2 min-w-0">
            <Avatar src={avatar} fallback={fallback} size={34} />
            <div className="min-w-0 leading-tight">
              <p className="text-[12.5px] font-semibold text-neutral-900 truncate">{handle}</p>
              <p className="text-[10.5px] text-neutral-500 flex items-center gap-1 truncate">
                Just now{location ? ` · ${location}` : ''} · <Icon name="public" className="text-[12px]" />
              </p>
            </div>
          </div>
          <Icon name="more_horiz" className="text-[18px] text-neutral-600" />
        </div>
        <div className="px-3 py-2">
          <Caption text={caption} placeholder="Your caption will appear here…" clamp />
        </div>
        {mediaList.length > 1 ? <FacebookPhotoGrid list={mediaList} /> : <Media {...media} />}
        <div className="flex items-center justify-between px-3 py-2 text-[11px] text-neutral-500">
          <span className="flex items-center gap-1">
            <span className="w-4 h-4 rounded-full bg-[#1877F2] flex items-center justify-center">
              <Icon name="thumb_up" fill className="text-[10px] text-white" />
            </span>
            Be the first to react
          </span>
          {firstComment ? <span>1 comment</span> : null}
        </div>
        <div className="grid grid-cols-3 border-t border-neutral-200 text-[11.5px] font-semibold text-neutral-600">
          {[
            ['thumb_up', 'Like'],
            ['chat_bubble', 'Comment'],
            ['share', 'Share'],
          ].map(([icon, label]) => (
            <span key={label} className="flex items-center justify-center gap-1.5 py-2">
              <Icon name={icon} className="text-[17px]" /> {label}
            </span>
          ))}
        </div>
        {firstComment ? (
          <div className="flex items-start gap-2 px-3 pb-3">
            <Avatar src={avatar} fallback={fallback} size={24} />
            <div className="bg-neutral-100 rounded-2xl px-3 py-1.5 min-w-0">
              <p className="text-[11px] font-semibold text-neutral-900 truncate">{handle}</p>
              <p className="text-[11.5px] text-neutral-800 line-clamp-2">{firstComment}</p>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

/** End of feed under your post (like Instagram's "You're all caught up"), fills the rest of the screen. */
function FeedEnd() {
  return (
    <div className="shrink-0 flex flex-col items-center justify-center text-center gap-1.5 px-6 py-5 border-t border-neutral-100" aria-hidden>
      <span className="shrink-0 w-12 h-12 rounded-full p-[2.5px]" style={{ background: 'conic-gradient(from 210deg, #feda75, #fa7e1e, #d62976, #962fbf, #4f5bd5, #feda75)' }}>
        <span className="w-full h-full rounded-full bg-white flex items-center justify-center">
          <span className="material-symbols-outlined text-[24px] text-neutral-900">check</span>
        </span>
      </span>
      <p className="text-[13px] font-semibold text-neutral-900">You&apos;re all caught up</p>
      <p className="text-[11px] text-neutral-500 leading-snug">This is how your post looks in the feed.</p>
    </div>
  );
}

/** App bottom bar (Instagram or Facebook) pinned to the bottom of the phone. */
function AppTabBar({ platform, avatar }) {
  const icons = platform === 'facebook'
    ? ['home', 'ondemand_video', 'group', 'storefront', 'notifications', 'menu']
    : ['home', 'search', 'add_box', 'movie', null];
  return (
    <div className="shrink-0 h-12 pb-2 border-t border-neutral-200 bg-white flex items-center justify-around text-neutral-900" aria-hidden>
      {icons.map((ic, i) => (ic ? (
        <span key={i} className="material-symbols-outlined text-[23px]" style={i === 0 ? { fontVariationSettings: "'FILL' 1" } : undefined}>{ic}</span>
      ) : (
        <span key={i} className="w-6 h-6 rounded-full overflow-hidden bg-neutral-200 ring-1 ring-neutral-300">
          {avatar ? <img src={avatar} alt="" className="w-full h-full object-cover" referrerPolicy="no-referrer" /> : null}
        </span>
      )))}
    </div>
  );
}

export default function PostPreview({
  account,
  caption,
  firstComment,
  location,
  mediaUrl,
  mediaType,
  mediaThumbnail,
  aspectRatio,
  formatType,
  fallbackAvatar,
  items = [],
  song = null,
  collaborators = [],
}) {
  const platform = account?.platform || 'instagram';
  const rawHandle = account ? String(account.username || account.name || account.display_name || '').replace(/^@+/, '') : '';
  const handle =
    platform === 'facebook'
      ? account?.display_name || account?.name || rawHandle || 'Your Page'
      : rawHandle || 'your_account';
  const avatar = account?.avatar || account?.profile_picture_url || '';
  const isReel = platform === 'instagram' && (formatType === 'reel' || (formatType !== 'feed' && mediaType === 'video'));
  const media = { url: mediaUrl, type: mediaType, poster: mediaThumbnail, ratio: aspectRatio };
  const mediaList = items.length ? items : (mediaUrl ? [{ url: mediaUrl, type: mediaType, poster: mediaThumbnail }] : []);
  const shared = {
    handle, avatar, fallback: fallbackAvatar, location, caption, firstComment: firstComment?.trim(), media, mediaList,
    song: platform === 'instagram' ? song : null,
    collaborators: platform === 'instagram' ? collaborators : [],
  };

  return (
    <div className="w-full flex flex-col items-center">
      {/* premium phone: titanium edge, side buttons, dynamic island, glass glare */}
      <div className="phone-shell relative w-full max-w-[300px] rounded-[52px] p-[3px]"
        style={{
          background: 'linear-gradient(145deg, #9aa0a6 0%, #3b3f45 18%, #1b1d20 45%, #4a4e54 72%, #9aa0a6 100%)',
          boxShadow: '0 40px 70px -25px rgba(0,0,0,.55), 0 18px 30px -18px rgba(0,0,0,.35), inset 0 0 0 1px rgba(255,255,255,.12)',
        }}>
        {/* side buttons */}
        <span className="absolute -left-[3px] top-[96px] w-[3px] h-7 rounded-l bg-gradient-to-b from-[#6b7076] to-[#2a2d31]" aria-hidden />
        <span className="absolute -left-[3px] top-[140px] w-[3px] h-12 rounded-l bg-gradient-to-b from-[#6b7076] to-[#2a2d31]" aria-hidden />
        <span className="absolute -left-[3px] top-[196px] w-[3px] h-12 rounded-l bg-gradient-to-b from-[#6b7076] to-[#2a2d31]" aria-hidden />
        <span className="absolute -right-[3px] top-[160px] w-[3px] h-16 rounded-r bg-gradient-to-b from-[#6b7076] to-[#2a2d31]" aria-hidden />
        <div className="relative rounded-[49px] bg-black p-[9px]">
        {/* dynamic island with camera */}
        <div className="absolute top-[18px] left-1/2 -translate-x-1/2 w-[92px] h-[26px] rounded-full bg-black z-30 flex items-center justify-end pr-2.5" aria-hidden>
          <span className="w-2.5 h-2.5 rounded-full bg-[#0d1220] ring-1 ring-[#1e2a44]" />
        </div>
        <div className="relative rounded-[40px] overflow-hidden bg-white">
          {isReel ? (
            <InstagramReel {...shared} />
          ) : (
            <div className="h-[min(580px,calc(100vh-6rem))] min-h-[460px] max-h-[600px] flex flex-col bg-white">
              <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain [scrollbar-width:none] flex flex-col">
                <StatusBar />
                {platform === 'facebook' ? <FacebookPost {...shared} /> : <InstagramFeed {...shared} />}
                <div className="flex-1" /><FeedEnd />
              </div>
              <AppTabBar platform={platform} avatar={avatar} />
            </div>
          )}
          <div className="absolute bottom-1.5 left-1/2 -translate-x-1/2 w-24 h-1 rounded-full bg-neutral-900/80 z-20" />
          {/* glass glare */}
          <div className="pointer-events-none absolute inset-0 z-20 rounded-[40px]"
            style={{ background: 'linear-gradient(115deg, rgba(255,255,255,.10) 0%, rgba(255,255,255,0) 32%)' }} aria-hidden />
        </div>
        </div>
      </div>

    </div>
  );
}
