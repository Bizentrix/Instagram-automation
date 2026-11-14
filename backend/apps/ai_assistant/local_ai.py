"""
Built-in AI fallback used when GEMINI_API_KEY is not configured.

Produces useful, on-brand captions, hashtags, comment replies, sentiment labels
and analytics insights with rule-based templates so every AI feature in
SocialSync works out of the box. Add a Gemini key to backend/.env for
image/video-aware generation.
"""
import random
import re

STOPWORDS = {
    'a', 'an', 'the', 'and', 'or', 'for', 'of', 'to', 'in', 'on', 'with', 'my', 'our', 'your',
    'is', 'are', 'this', 'that', 'at', 'by', 'from', 'it', 'as', 'be', 'we', 'new', 'img', 'jpg',
    'jpeg', 'png', 'mp4', 'mov', 'webp', 'video', 'image', 'photo', 'final', 'copy', 'edit',
}

TONE_TEMPLATES = {
    'viral': [
        ("Stop scrolling 👀 {Topic} just changed the game.",
         "Here's what nobody tells you about {topic} — and why it matters right now.",
         "Save this for later and tag someone who needs to see it 🔖"),
        ("POV: you finally found {the_topic} you've been waiting for ✨",
         "We put everything into this one, and it shows.",
         "Drop a 🔥 if you're in."),
        ("3 seconds. That's all it takes to fall for {topic}.",
         "Watch till the end — the best part is last.",
         "Share this with your crew 👇"),
    ],
    'professional': [
        ("Introducing {Topic}.",
         "Built with care, designed for results, and ready for you today.",
         "Learn more via the link in bio."),
        ("{Topic}: what you need to know.",
         "We've broken down the essentials so you can make the right decision fast.",
         "Questions? Our team is one DM away."),
        ("Quality you can count on — {topic}.",
         "Every detail was considered so you don't have to.",
         "Visit the link in bio to get started."),
    ],
    'friendly': [
        ("Hey friends! 👋 Say hello to {topic}.",
         "We've been so excited to share this with you, and it's finally here.",
         "Tell us what you think in the comments 💬"),
        ("Little moments, big smiles — {topic} 😊",
         "This one's for everyone who's been with us from day one.",
         "Which part is your favourite? Let us know below!"),
        ("Guess what's new? {Topic}! 🎉",
         "Made with love and a lot of coffee ☕",
         "Double-tap if you love it ❤️"),
    ],
    'funny': [
        ("Nobody: … Us: {topic} 😂",
         "We regret nothing. Okay, maybe the third take.",
         "Tag the friend who would do this 👇"),
        ("Me pretending I didn't just spend all day on {topic} 🙃",
         "Worth it? Absolutely.",
         "Rate it 1–10 in the comments."),
        ("{Topic}: because adulting is hard enough.",
         "Treat yourself. You've earned it.",
         "Send this to someone who needs a laugh 😆"),
    ],
}

PLATFORM_TAGS = {
    'instagram': ['#instagood', '#explorepage', '#instadaily'],
    'reel': ['#reels', '#reelsinstagram', '#trending'],
    'facebook': ['#community', '#facebookpage'],
}


def _keywords(text: str, limit: int = 4) -> list[str]:
    words = re.findall(r"[A-Za-z][A-Za-z0-9]+", (text or '').replace('_', ' ').replace('-', ' '))
    seen, out = set(), []
    for w in words:
        lw = w.lower()
        if lw in STOPWORDS or len(lw) < 3 or lw in seen:
            continue
        seen.add(lw)
        out.append(lw)
        if len(out) >= limit:
            break
    return out


def _tone_key(tone: str) -> str:
    t = (tone or '').lower()
    if any(k in t for k in ('fun', 'humor', 'witty', 'playful')):
        return 'funny'
    if any(k in t for k in ('pro', 'formal', 'corporate', 'informative', 'educat', 'minimal')):
        return 'professional'
    if any(k in t for k in ('friend', 'casual', 'warm', 'story')):
        return 'friendly'
    return 'viral'


def _hashtags(topic: str, platform: str, defaults=None) -> list[str]:
    tags = [f"#{k}" for k in _keywords(topic, 3)]
    p = (platform or '').lower()
    if 'reel' in p or 'video' in p:
        tags += PLATFORM_TAGS['reel'][:2]
    elif 'photo' in p:
        tags += PLATFORM_TAGS['instagram'][:2]
    elif 'facebook' in p:
        tags += PLATFORM_TAGS['facebook'][:1]
    else:
        tags += PLATFORM_TAGS['instagram'][:2]
    for d in (defaults or []):
        d = f"#{str(d).lstrip('#')}"
        if d not in tags:
            tags.append(d)
    out, seen = [], set()
    for t in tags:
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return out[:6] or ['#socialmedia', '#instagood', '#explorepage', '#trending']


def local_captions(topic='', tone='Viral Hook', platform='Instagram Reel', brand_voice_settings=None, media_kind=''):
    bvs = brand_voice_settings or {}
    p_low = (platform or '').lower()
    is_video = media_kind == 'video' or (not media_kind and ('reel' in p_low or 'video' in p_low))
    clean_topic = (topic or '').strip()
    kws = _keywords(clean_topic, 4)
    subject = clean_topic if 0 < len(clean_topic) <= 60 else (' '.join(kws) if kws else 'this moment')
    subject = subject.rstrip('.!')
    emoji_off = str(bvs.get('emoji_usage') or '').lower() in ('none', 'no', 'off')
    banned = [b.lower() for b in (bvs.get('banned_words') or [])]
    templates = TONE_TEMPLATES[_tone_key(tone)][:]
    random.shuffle(templates)

    variations = []
    for i, (hook, body, cta) in enumerate(templates[:3]):
        low = subject[:1].lower() + subject[1:]
        fmt = {'topic': low, 'Topic': subject[:1].upper() + subject[1:],
               'the_topic': low if low.split(' ')[0] in ('this', 'that', 'my', 'our', 'your', 'the', 'a', 'an') else f'the {low}'}
        if not is_video:
            body = body.replace('Watch till the end — the best part is last.', 'Swipe through — every detail is worth a closer look.')
            hook = hook.replace('3 seconds. That', 'One look. That')
        cap = f"{hook.format(**fmt)}\n\n{body.format(**fmt)}\n\n{(bvs.get('cta_style') and i == 0 and bvs['cta_style']) or cta.format(**fmt)}"
        if emoji_off:
            cap = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", '', cap).replace('  ', ' ')
        for b in banned:
            cap = re.sub(re.escape(b), '', cap, flags=re.I)
        score = random.randint(82, 96) - i * 3
        variations.append({
            'tone': tone,
            'score': score,
            'viral_score': score,
            'caption': cap.strip(),
            'hashtags': _hashtags(clean_topic, ('reel' if is_video else platform), bvs.get('default_hashtags')),
        })
    return variations


def local_sentiment(text: str) -> str:
    t = (text or '').lower()
    if not t.strip():
        return 'neutral'
    if re.search(r"(t\.me/|wa\.me/|crypto|forex|bitcoin|dm me to earn|investment plan|followers cheap|free followers)", t):
        return 'spam'
    if '?' in t or re.search(r"\b(how|what|where|when|price|cost|link|available|ship|size|buy|order|dm)\b", t):
        return 'inquiry'
    if re.search(r"(love|amazing|great|awesome|beautiful|fire|🔥|❤|😍|insane|best|wow|perfect|nice|thank)", t):
        return 'positive'
    return 'neutral'


def local_reply(comment_text='', author_name='', sentiment='', post_title=''):
    s = sentiment or local_sentiment(comment_text)
    name = (author_name or '').split('(')[0].strip().split(' ')[0]
    hi = f"Hi {name}! " if name else "Hi! "
    if s == 'inquiry':
        return f"{hi}Great question — we've sent you a DM with all the details. Let us know if there's anything else we can help with 🙌"
    if s == 'positive':
        return f"{hi}Thank you so much, this made our day! 💛 So glad you enjoyed it — more coming soon."
    if s == 'spam':
        return ''
    return f"{hi}Thanks for stopping by and sharing your thoughts! We appreciate you being part of the community ✨"


def local_insights(ctx: dict) -> dict:
    totals = ctx.get('post_totals') or {}
    posts = int(totals.get('post_count') or ctx.get('posts_analyzed') or 0)
    er = float(totals.get('engagement_rate') or 0)
    reach = int(totals.get('reach') or 0)
    top = (ctx.get('top_posts') or [])[:1]
    fmts = ctx.get('format_breakdown') or []
    slots = ctx.get('best_time_slots') or []
    comments = (ctx.get('comments_summary') or {})
    best_slot = ''
    if slots and isinstance(slots[0], dict):
        s0 = slots[0]
        day = s0.get('weekday') if isinstance(s0.get('weekday'), str) else (s0.get('day') or s0.get('day_name') or '')
        best_slot = f"{day} {s0.get('time_label') or s0.get('time') or ''}".strip()
    best_slot = best_slot or 'weekday evenings (6–9 PM)'

    momentum, bottlenecks = [], []
    if top:
        t = top[0]
        momentum.append({'title': 'Top post is pulling reach', 'desc': f"\"{t.get('title') or 'Your top post'}\" reached {t.get('reach') or 0:,} people with {t.get('likes') or 0:,} likes.", 'delta': f"{t.get('engagement_rate') or er:.1f}% ER" if (t.get('engagement_rate') or er) else '', 'category': 'content', 'impact': 'high'})
    if reach:
        momentum.append({'title': 'Healthy audience reach', 'desc': f"{posts} post(s) reached {reach:,} accounts in this period.", 'delta': f"{reach:,} reach", 'category': 'content', 'impact': 'medium'})
    if fmts:
        f0 = fmts[0] if isinstance(fmts[0], dict) else {}
        best = max((f for f in fmts if isinstance(f, dict)), key=lambda f: float(f.get('engagement_rate') or f.get('avg_engagement_rate') or f.get('posts') or 0), default=f0)
        raw = str(best.get('format') or best.get('name') or best.get('label') or 'Reel').strip().title()
        plural = raw if raw.endswith('s') else f"{raw}s"
        momentum.append({'title': f"{plural} lead your content mix", 'desc': f"{plural} are your strongest format right now — keep them in your weekly rotation.", 'delta': '', 'category': 'content', 'impact': 'medium'})
    if not momentum:
        momentum.append({'title': 'Channels connected and ready', 'desc': 'Your accounts are connected. Publish a few posts to unlock performance trends.', 'delta': '', 'category': 'content', 'impact': 'medium'})

    if posts < 3:
        bottlenecks.append({'title': 'Low posting frequency', 'desc': f"Only {posts} post(s) in this window. Consistency is the #1 driver of reach.", 'delta': f"{posts} posts", 'category': 'timing', 'impact': 'high'})
    if er and er < 3:
        bottlenecks.append({'title': 'Engagement below benchmark', 'desc': f"Engagement rate is {er:.1f}%, under the ~3% benchmark. Stronger hooks and CTAs will help.", 'delta': f"{er:.1f}% ER", 'category': 'content', 'impact': 'high'})
    if int(comments.get('unread') or 0) > 0:
        bottlenecks.append({'title': 'Unanswered comments', 'desc': f"{comments.get('unread')} comment(s) are waiting for a reply. Fast replies boost reach.", 'delta': f"{comments.get('unread')} unread", 'category': 'content', 'impact': 'medium'})
    if len(bottlenecks) < 2:
        bottlenecks.append({'title': 'Not every post hits peak time', 'desc': f"Posts published outside {best_slot} reach fewer people. Use the Best Time button when scheduling.", 'delta': '', 'category': 'timing', 'impact': 'medium'})
    if len(bottlenecks) < 2:
        bottlenecks.append({'title': 'Saves could be higher', 'desc': 'Add value-packed carousels or tips to encourage saves, which the algorithm rewards.', 'delta': '', 'category': 'content', 'impact': 'medium'})

    recs = [
        {'title': f"Post at your peak time: {best_slot}", 'desc': f"Your audience is most active around {best_slot}. Schedule key posts in this window.", 'priority': 'high', 'category': 'timing'},
        {'title': 'Post 4–5 times per week', 'desc': 'Mix 2 Reels, 2 carousels and 1 story-driven post each week for steady growth.', 'priority': 'high', 'category': 'timing'},
        {'title': 'Open with a hook in the first line', 'desc': 'Use a question or bold claim in the first 5 words of every caption to stop the scroll.', 'priority': 'medium', 'category': 'content'},
    ]
    ideas = [
        {'id': 1, 'title': 'Behind the scenes Reel', 'format': 'Reel (9:16 • 30s)', 'hook': "Here's what really goes into making this…", 'caption_draft': "Here's what really goes into making this. Save it for later 🔖", 'expectedLift': '+25% Reach potential', 'category': 'Content Strategy', 'impact': 'high'},
        {'id': 2, 'title': '5 quick tips carousel', 'format': 'Carousel (4:5)', 'hook': '5 things we wish we knew sooner 👇', 'caption_draft': '5 things we wish we knew sooner. Which one surprised you?', 'expectedLift': '+30% Saves potential', 'category': 'Content Strategy', 'impact': 'high'},
        {'id': 3, 'title': 'Customer spotlight', 'format': 'Carousel (4:5)', 'hook': 'Meet the people who make this worth it 💛', 'caption_draft': 'Meet the people who make this worth it. Tag a friend who inspires you!', 'expectedLift': '+18% Engagement potential', 'category': 'Content Strategy', 'impact': 'medium'},
    ]
    return {
        'positive_momentum': momentum[:3],
        'bottlenecks': bottlenecks[:3],
        'recommendations': recs,
        'content_ideas': ideas,
        'model_used': 'socialsync-builtin',
    }
