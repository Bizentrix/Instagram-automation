"""
Built-in AI engine used for lightning-fast (<10ms) caption generation,
hashtag optimization, comment replies, sentiment detection, and analytics insights.

Provides rich, diverse, human-grade copywriting across multiple angles:
- Viral Curiosity / Pattern Interrupt
- Storytelling & Authentic Reflections
- Aesthetic & Visual / Golden Hour
- Relatable & Community Vibes
- Engaging Question & Conversation Starters

Every generation produces completely distinct options that rotate dynamically on each click.
"""
import random
import re
import time

STOPWORDS = {
    'a', 'an', 'the', 'and', 'or', 'for', 'of', 'to', 'in', 'on', 'with', 'my', 'our', 'your',
    'is', 'are', 'this', 'that', 'at', 'by', 'from', 'it', 'as', 'be', 'we', 'new', 'img', 'jpg',
    'jpeg', 'png', 'webp', 'mp4', 'mov', 'video', 'image', 'photo', 'final', 'copy', 'edit',
    'dsc', 'oip', 'pxl', 'dcim', 'screenshot', 'whatsapp', 'untitled', 'download', 'upload',
}

# Thematic keyword mapping to tailor visual and narrative descriptions
THEME_KEYWORDS = {
    'nature': {
        'sunset', 'sunrise', 'mountain', 'mountains', 'hill', 'hills', 'valley', 'sky', 'sea',
        'ocean', 'beach', 'forest', 'green', 'trees', 'grass', 'field', 'nature', 'clouds',
        'lake', 'river', 'view', 'scenery', 'horizon', 'landscape', 'golden', 'sun', 'autumn',
        'winter', 'spring', 'summer', 'waterfall', 'outdoors', 'trail', 'hiking', 'wild',
    },
    'travel': {
        'travel', 'trip', 'journey', 'explore', 'wander', 'wanderlust', 'roadtrip', 'vacation',
        'holiday', 'flight', 'destination', 'city', 'adventure', 'tour', 'escape', 'passport',
        'hotel', 'resort', 'places', 'visiting', 'abroad',
    },
    'food': {
        'coffee', 'latte', 'cafe', 'tea', 'food', 'restaurant', 'brunch', 'dinner', 'lunch',
        'breakfast', 'delicious', 'pizza', 'burger', 'recipe', 'cooking', 'dessert', 'sweet',
        'drink', 'wine', 'cocktail', 'baking', 'treat', 'yum', 'snack', 'taste',
    },
    'fitness': {
        'workout', 'gym', 'fitness', 'train', 'training', 'muscle', 'run', 'running', 'yoga',
        'health', 'wellness', 'exercise', 'cardio', 'lifting', 'fit', 'athlete', 'gains', 'stamina',
    },
    'business': {
        'business', 'agency', 'design', 'startup', 'entrepreneur', 'build', 'dev', 'code',
        'office', 'work', 'meeting', 'brand', 'client', 'strategy', 'growth', 'marketing',
        'launch', 'product', 'project', 'founder', 'success', 'leader',
    },
    'lifestyle': {
        'style', 'outfit', 'ootd', 'fashion', 'look', 'drip', 'wear', 'beauty', 'aesthetic',
        'vintage', 'mood', 'vibes', 'daily', 'routine', 'selfcare', 'home', 'cozy', 'minimal',
    },
}

# Rich Hook Banks by creative angle
HOOKS_VIRAL = [
    "Stop scrolling 👀 {the_topic} just changed the game.",
    "Here's what nobody tells you about {the_topic} — and why it matters right now.",
    "Unpopular opinion: {the_topic} is 100x better than people realize.",
    "Wait till you see this all the way through 🤯",
    "3 seconds is all it took to completely fall for {the_topic}.",
    "If you only remember one thing about {the_topic}, let it be this:",
    "The secret to getting {the_topic} right every single time 👇",
    "This might just be the most satisfying thing on your feed today.",
    "I wasn't going to post this, but {the_topic} deserved the spotlight.",
    "Bookmark this before you lose it 🔖 {the_topic} is unmatched.",
    "Plot twist: {the_topic} is everything you've been waiting for.",
    "The algorithm brought you here for a reason ✨",
]

HOOKS_STORYTELLING = [
    "Behind every moment like this is a quiet story worth remembering ✨",
    "POV: You finally paused the noise and took in {the_topic}.",
    "From a simple thought to this exact moment right here.",
    "Some days you just need to step back and let {the_topic} sink in.",
    "We almost didn't capture this shot, but the timing couldn't have been more perfect.",
    "A gentle reminder of why we fell in love with {the_topic} in the first place.",
    "No filter, no rushing, just taking in {the_topic}.",
    "Sometimes the best memories are the ones that were completely unplanned.",
    "Little moments that turn into lifelong favorites ✨",
    "Standing here looking at {the_topic}, everything just felt right.",
    "The story behind this frame will always be close to my heart.",
]

HOOKS_AESTHETIC = [
    "Golden hour magic doing what it does best ✨",
    "Proof that natural beauty will always be unmatched 🎨",
    "Places that make you forget your phone exists 🏔️",
    "Pure, quiet peace captured in one frame 🌿",
    "Current status: completely mesmerized by {the_topic}.",
    "A vibe that words can't quite capture.",
    "Just breathe it all in. This is what stillness feels like.",
    "Chasing horizons and collecting moments.",
    "Simplicity at its finest.",
    "Core memory right here 🌅",
    "When the scenery does all the talking for you.",
]

HOOKS_RELATABLE = [
    "My camera roll is 99% {the_topic} and honestly? Zero regrets 📸",
    "Tell me I'm not the only one completely obsessed with {the_topic} 🙃",
    "10/10 recommendation for your soul today.",
    "Pretending I have my life together because look at {the_topic} 😂",
    "If loving {the_topic} is wrong, I don't want to be right.",
    "Energy levels: officially recharged ✨",
    "Not me staring at {the_topic} like it solved all my problems.",
    "Nobody asked, but {the_topic} is officially my personality now.",
    "Me: I'll just take one quick photo. Also me: 200 shots of {the_topic}.",
]

HOOKS_ENGAGEMENT = [
    "Be honest: would you rather be here right now or at your desk? 🌅",
    "Rate this view from 1 to 10 in the comments below 🔥",
    "What's the very first word that comes to mind when you see this?",
    "Who's the first person you'd bring here with you? Tag them 👇",
    "Which part of this stands out to you the most? Let's talk below.",
    "Drop a ❤️ if this is your idea of a perfect moment.",
    "Quick debate: morning vibes or sunset vibes? What's your pick?",
    "If you could teleport here right now, who are you taking?",
]

# Body Narratives tailored by category & angle
BODIES_NATURE = [
    "There is something deeply grounding about catching the light just as the day begins to settle. The warm glow across the landscape reminded me to slow down and appreciate how beautiful the world really is.",
    "Clean air, quiet horizons, and that rare feeling of having all the time in the world. Days like this are what completely reset your creative energy.",
    "When the light hits just right, you don't need filters or edits. Just raw beauty, quiet stillness, and a moment worth holding onto.",
    "Sometimes the best therapy isn't a conversation — it's standing somewhere open, taking a deep breath, and letting nature do the rest.",
    "Every shade of gold and green came together in this frame. Easily one of the most serene moments of the season.",
    "No rush, no notifications, just pure peace stretching all the way to the horizon.",
]

BODIES_GENERAL = [
    "We put so much thought and heart into every single detail here. It's not just about the final visual — it's about the feeling it creates when you experience it.",
    "Small moments like this create massive shifts in perspective. Taking even two minutes to appreciate this changed my whole week.",
    "If you've been waiting for a sign to slow down, take a breath, and celebrate how far you've come — consider this it.",
    "Quality and intentionality over everything. When you do things with care, the results speak for themselves.",
    "The journey is always sweeter when you stop along the way to celebrate where you are right now.",
    "A quick reminder that you don't need permission to pause, smile, and enjoy the present moment.",
]

BODIES_SHORT = [
    "Every single detail came together effortlessly on this one.",
    "Still can't get over how good this turned out.",
    "Already planning the next one. This feeling never gets old.",
    "Peaceful moments that speak straight to the soul.",
    "Nothing but good vibes and clear minds today.",
    "Simple, timeless, and completely unforgettable.",
]

# High-Converting CTAs
CTAS = [
    "Save this for your next weekend inspiration 🔖",
    "Double tap if you needed this on your feed today ❤️",
    "Drop a 🔥 below if you'd love to experience this!",
    "Send this to someone who needs a peaceful moment today ✨",
    "Tell us your thoughts in the comments — reading every single one 👇",
    "Bookmark this so you don't lose it later 📌",
    "Tag your favorite travel or creative partner below 💬",
    "Share this with your crew and let's make it happen 🚀",
    "Double tap if this resonates with you ❤️",
    "Which detail is your favorite? Let us know below!",
    "Save this post so you have it ready when you need it 🔖",
]

# Hashtag Pools
TAG_POOLS = {
    'nature': [
        '#naturelovers', '#landscapephotography', '#earthpix', '#sunsetvibes',
        '#goldenhour', '#mountainviews', '#naturegram', '#visualsoflife',
        '#stayandwander', '#wildlifeplanet', '#scenicview', '#sunsetlovers',
        '#earthfocus', '#natureseekers', '#wanderoutdoors',
    ],
    'travel': [
        '#travelgram', '#wanderlust', '#exploretheworld', '#roamtheplanet',
        '#travelinspo', '#adventureawaits', '#travelcommunity', '#passionpassport',
        '#destinationearth', '#worldcaptures', '#exploremore',
    ],
    'lifestyle': [
        '#aesthetic', '#dailymoments', '#vibecheck', '#mindfulliving',
        '#moodygrams', '#simplepleasures', '#goodvibesonly', '#aestheticfeed',
        '#momentsofmine', '#theartofslowliving', '#livethelittlethings',
    ],
    'reels_viral': [
        '#reelsinstagram', '#trendingreels', '#viralpost', '#explorepage',
        '#reelsviral', '#instareels', '#foryoupage', '#trendingnow',
        '#viralreels', '#creatorgram',
    ],
    'food': [
        '#foodie', '#foodstagram', '#delicious', '#chefmode',
        '#instafood', '#yummy', '#eeeeeats', '#foodlover',
    ],
    'business': [
        '#entrepreneurlife', '#agencylife', '#growthmindset', '#businessgrowth',
        '#creativestudio', '#digitalmarketing', '#brandbuilding', '#successmindset',
    ],
}


# Global recent hook memory to guarantee consecutive clicks never repeat
_RECENT_HOOKS = []


def _choose_fresh_hook(pool, rnd):
    global _RECENT_HOOKS
    candidates = [h for h in pool if h not in _RECENT_HOOKS]
    if not candidates:
        _RECENT_HOOKS = [h for h in _RECENT_HOOKS if h not in pool]
        candidates = pool
    chosen = rnd.choice(candidates)
    _RECENT_HOOKS.append(chosen)
    if len(_RECENT_HOOKS) > 30:
        _RECENT_HOOKS.pop(0)
    return chosen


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


def _detect_theme(text: str, media_kind: str = '') -> str:
    low = (text or '').lower()
    for theme, kws in THEME_KEYWORDS.items():
        if any(kw in low for kw in kws):
            return theme
    if any(k in low for k in ('sun', 'gold', 'sky', 'light', 'view', 'grass', 'hill', 'field')):
        return 'nature'
    return 'nature' if not text else 'lifestyle'


def _build_hashtags(topic: str, theme: str, is_video: bool, defaults=None, rnd=None) -> list[str]:
    r = rnd or random
    out_tags = []
    
    # Topic-specific tag if keywords exist
    kws = _keywords(topic, 3)
    for kw in kws:
        t = f"#{kw.capitalize()}"
        if t not in out_tags:
            out_tags.append(t)
            
    # Theme tags
    pool = TAG_POOLS.get(theme) or TAG_POOLS['nature']
    sampled_theme = r.sample(pool, min(len(pool), 4))
    out_tags.extend(sampled_theme)
    
    # Video / Reels or Photo tags
    if is_video:
        reel_pool = TAG_POOLS['reels_viral']
        out_tags.extend(r.sample(reel_pool, min(len(reel_pool), 2)))
    else:
        life_pool = TAG_POOLS['lifestyle']
        out_tags.extend(r.sample(life_pool, min(len(life_pool), 2)))
        
    # Brand defaults
    for d in (defaults or []):
        clean = f"#{str(d).lstrip('#')}"
        if clean not in out_tags:
            out_tags.append(clean)
            
    # Deduplicate preserving order
    seen = set()
    final_tags = []
    for t in out_tags:
        lt = t.lower()
        if lt not in seen:
            seen.add(lt)
            final_tags.append(t)
    return final_tags[:7]


def local_captions(topic='', tone='Viral Hook', platform='Instagram Reel', brand_voice_settings=None, media_kind='', seed=None):
    """
    Generates 3 rich, creative, distinct caption variations in <5ms.
    Guarantees diversity on every single call using dynamic seeds and archetype rotation.
    """
    # Deterministic or high-entropy dynamic random state
    if seed is not None:
        try:
            seed_val = int(abs(hash(str(seed))))
        except Exception:
            seed_val = int(time.time() * 1000)
    else:
        seed_val = int(time.time() * 1000000) % (2**31 - 1)
    
    rnd = random.Random(seed_val)
    
    bvs = brand_voice_settings or {}
    p_low = (platform or '').lower()
    is_video = media_kind == 'video' or (not media_kind and ('reel' in p_low or 'video' in p_low))
    
    clean_topic = (topic or '').strip()
    kws = _keywords(clean_topic, 4)
    
    theme = _detect_theme(clean_topic, media_kind)
    
    # Determine the natural subject phrase
    if clean_topic and len(clean_topic) <= 60:
        subject = clean_topic.rstrip('.!')
    elif kws:
        subject = ' '.join(kws)
    else:
        # Default scenic/visual subjects when user uploads a photo without typing
        if theme == 'nature':
            default_subjects = [
                "this sunset view", "this golden hour moment", "this serene landscape",
                "this peaceful horizon", "nature at its finest", "this stunning view"
            ]
        elif theme == 'travel':
            default_subjects = [
                "this unforgettable place", "this hidden gem", "the open road",
                "this adventure", "exploring new horizons"
            ]
        elif theme == 'food':
            default_subjects = [
                "this delicious plate", "coffee and quiet moments", "good food and good company"
            ]
        else:
            default_subjects = [
                "this moment", "this vibe", "this creative shot", "today's highlight"
            ]
        subject = rnd.choice(default_subjects)
        
    low_subj = subject[:1].lower() + subject[1:]
    the_subj = (
        low_subj if low_subj.split(' ')[0] in ('this', 'that', 'my', 'our', 'your', 'the', 'a', 'an')
        else f"the {low_subj}"
    )
    fmt = {
        'topic': low_subj,
        'Topic': subject[:1].upper() + subject[1:],
        'the_topic': the_subj,
    }
    
    emoji_off = str(bvs.get('emoji_usage') or '').lower() in ('none', 'no', 'off')
    banned = [b.lower() for b in (bvs.get('banned_words') or [])]
    cta_override = bvs.get('cta_style') or ''
    
    # Pick body bank
    body_pool = BODIES_NATURE if theme in ('nature', 'travel') else BODIES_GENERAL
    
    # 3 Archetypes for the 3 variations:
    # Option 1: Viral Scroll-Stopper (High curiosity hook + impactful body + viral CTA)
    # Option 2: Aesthetic & Relatable Storyteller (Atmospheric hook + sensory body + double-tap CTA)
    # Option 3: Conversation Starter & Punchy (Engaging question or bold claim + short body + comment CTA)
    
    opt1_hook_tmpl = _choose_fresh_hook(HOOKS_VIRAL, rnd)
    opt1_body_tmpl = rnd.choice(body_pool)
    opt1_cta_tmpl = cta_override or rnd.choice(CTAS[0:4])
    
    opt2_hook_tmpl = _choose_fresh_hook(HOOKS_AESTHETIC if theme in ('nature', 'travel') else HOOKS_STORYTELLING, rnd)
    opt2_body_tmpl = rnd.choice([b for b in body_pool if b != opt1_body_tmpl] or body_pool)
    opt2_cta_tmpl = cta_override or rnd.choice(CTAS[4:8])
    
    opt3_hook_tmpl = _choose_fresh_hook(HOOKS_ENGAGEMENT if rnd.random() > 0.4 else HOOKS_RELATABLE, rnd)
    opt3_body_tmpl = rnd.choice(BODIES_SHORT)
    opt3_cta_tmpl = cta_override or rnd.choice(CTAS[8:])
    
    archetypes = [
        (opt1_hook_tmpl, opt1_body_tmpl, opt1_cta_tmpl, 94 + rnd.randint(-2, 3), 'Viral Hook'),
        (opt2_hook_tmpl, opt2_body_tmpl, opt2_cta_tmpl, 90 + rnd.randint(-2, 3), 'Aesthetic / Story'),
        (opt3_hook_tmpl, opt3_body_tmpl, opt3_cta_tmpl, 88 + rnd.randint(-3, 3), 'Community & Relatable'),
    ]
    
    variations = []
    for hook_tmpl, body_tmpl, cta_tmpl, score, var_tone in archetypes:
        try:
            hook_text = hook_tmpl.format(**fmt)
        except Exception:
            hook_text = hook_tmpl
            
        try:
            body_text = body_tmpl.format(**fmt)
        except Exception:
            body_text = body_tmpl
            
        try:
            cta_text = cta_tmpl.format(**fmt)
        except Exception:
            cta_text = cta_tmpl
            
        # Combine
        cap = f"{hook_text}\n\n{body_text}\n\n{cta_text}"
        
        if emoji_off:
            cap = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", '', cap).replace('  ', ' ')
        for b in banned:
            cap = re.sub(re.escape(b), '', cap, flags=re.I)
            
        tags = _build_hashtags(
            topic=clean_topic,
            theme=theme,
            is_video=is_video,
            defaults=bvs.get('default_hashtags'),
            rnd=rnd,
        )
        
        variations.append({
            'tone': tone or var_tone,
            'score': max(80, min(99, score)),
            'viral_score': max(80, min(99, score)),
            'caption': cap.strip(),
            'hashtags': tags,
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
    if re.search(
        r"(love|amazing|great|awesome|beautiful|fire|insane|best|wow|perfect|nice|thank|congrat|all the best|good luck|proud|super|excellent|brilliant|cheers|kudos|happy|🔥|❤|😍|🎉|👏|🙌|🥳|💯|✨|😊|☺️|🤩|👌|👍|💙|💚|💛|🧡|💜|🩷|🤍)",
        t,
    ):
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
