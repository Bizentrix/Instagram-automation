import React, { useEffect, useRef, useState } from 'react';

const GROUPS = [
  { id: 'popular', icon: '⭐', label: 'Popular', items: '😍 🔥 ✨ ❤️ 😂 🙌 👏 💯 🎉 🥰 😊 🤩 💖 👇 👉 📌 ✅ 🚀 💡 📣 🎁 🌟 💥 🙏 😎 🤔 👀 💬 📍 🔗'.split(' ') },
  { id: 'smileys', icon: '😀', label: 'Smileys', items: '😀 😃 😄 😁 😆 😅 🤣 😂 🙂 😉 😊 😇 🥰 😍 🤩 😘 😋 😛 😜 🤪 😝 🤗 🤭 🤫 🤔 😐 😏 😌 😴 🥳 😎 🤓 🧐 😮 😲 🥺 😢 😭 😤 😡 🤯 😱 🤝 👍 👎 👏 🙌 🙏 💪 ✌️ 🤞 👌 🤙 👋'.split(' ') },
  { id: 'hearts', icon: '❤️', label: 'Hearts', items: '❤️ 🧡 💛 💚 💙 💜 🖤 🤍 🤎 💖 💗 💓 💞 💕 💘 💝 💟 ❣️ 💔 ❤️‍🔥 💌 💋 🌹 🥀'.split(' ') },
  { id: 'nature', icon: '🌸', label: 'Nature', items: '🌸 🌺 🌹 🌷 🌻 🌼 💐 🌿 🍀 🌱 🌳 🌴 🌵 🍁 🍂 🌊 🌈 ☀️ 🌙 ⭐ ⛅ 🌧️ ❄️ 🔥 🌍 🐶 🐱 🦋 🐝 🐦'.split(' ') },
  { id: 'food', icon: '🍕', label: 'Food', items: '☕ 🍵 🧋 🍹 🍸 🍷 🥂 🍰 🎂 🧁 🍩 🍪 🍫 🍦 🍕 🍔 🍟 🌮 🍜 🍣 🍛 🥗 🍎 🍓 🍉 🍌 🥑 🍳 🥐 🍞'.split(' ') },
  { id: 'travel', icon: '✈️', label: 'Travel', items: '✈️ 🚗 🚀 🚲 🏖️ 🏝️ 🏔️ 🗺️ 🏙️ 🌆 🌃 🏠 🏢 🏛️ ⛪ 🕌 🛕 🎡 🎢 🏕️ ⛺ 🧳 📸 🎒 🛍️ 🎟️'.split(' ') },
  { id: 'objects', icon: '💼', label: 'Objects', items: '📱 💻 🖥️ ⌚ 📷 🎥 🎧 🎤 🎵 🎶 📚 📝 ✏️ 📅 📈 📊 💼 💰 💸 🏆 🥇 🎯 🎮 ⚽ 🏏 🏀 🎨 🧵 💄 👗 👟 🕶️'.split(' ') },
  { id: 'symbols', icon: '✅', label: 'Symbols', items: '✅ ☑️ ✔️ ❌ ⚠️ ❗ ❓ 💯 🔔 📢 🆕 🔝 🆓 ➡️ ⬅️ ⬆️ ⬇️ ↗️ 🔄 ▶️ ⏰ ⏳ ♻️ ®️ ©️ ™️ #️⃣ 🔸 🔹 ▪️'.split(' ') },
];

/** Small emoji picker. Calls onPick(emoji) — the parent inserts it at the cursor. */
export default function EmojiPicker({ onPick }) {
  const [open, setOpen] = useState(false);
  const [group, setGroup] = useState('popular');
  const ref = useRef(null);

  useEffect(() => {
    const close = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);

  const active = GROUPS.find((g) => g.id === group) || GROUPS[0];

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        title="Add emoji (or press Windows + . )"
        className={`inline-flex items-center gap-1 h-8 px-2.5 rounded-lg border text-xs font-semibold cursor-pointer ${
          open ? 'border-primary text-primary bg-primary/8' : 'border-outline-variant/40 text-on-surface-variant hover:text-primary hover:border-primary/40'
        }`}
      >
        <span className="material-symbols-outlined text-[17px]">add_reaction</span>
        Emoji
      </button>
      {open && (
        <div className="absolute left-0 bottom-full mb-2 z-40 w-[320px] rounded-xl border border-outline-variant/40 bg-surface-container-lowest shadow-xl">
          <div className="flex items-center gap-0.5 px-2 pt-2 border-b border-outline-variant/25">
            {GROUPS.map((g) => (
              <button
                key={g.id}
                type="button"
                title={g.label}
                onClick={() => setGroup(g.id)}
                className={`w-8 h-8 -mb-px flex items-center justify-center text-[17px] border-b-2 cursor-pointer ${
                  group === g.id ? 'border-primary' : 'border-transparent opacity-70 hover:opacity-100'
                }`}
              >
                {g.icon}
              </button>
            ))}
          </div>
          <p className="px-3 pt-2 text-[11px] font-semibold text-on-surface-variant">{active.label}</p>
          <div className="grid grid-cols-8 gap-0.5 p-2 max-h-52 overflow-y-auto">
            {active.items.map((em, i) => (
              <button
                key={`${em}-${i}`}
                type="button"
                onClick={() => onPick(em)}
                className="w-9 h-9 rounded-lg text-[20px] leading-none hover:bg-surface-container cursor-pointer"
              >
                {em}
              </button>
            ))}
          </div>
          <p className="px-3 pb-2 text-[10px] text-outline">Tip: on Windows press <b>Win + .</b> for every emoji.</p>
        </div>
      )}
    </div>
  );
}
