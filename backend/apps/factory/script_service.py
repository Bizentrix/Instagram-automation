"""
Room 1b — Reel Script Writer:
- Generates 3 hooks (<12 words: question, bold_claim, result_first)
- 1 spoken body script (35-60s) with beat-by-beat [WHAT THE VIEWER SEES] cues
- 1 Instagram caption
- [CHECK] flags for unverified numbers/dates/claims
- Uses BrandVoiceSettings.sample_scripts (2-3 past scripts) + active ContentLessons from Room 7.
"""
from __future__ import annotations

import json
import logging
import re

from google.genai import types

from apps.accounts.models import BrandVoiceSettings
from apps.ai_assistant.gemini_service import FLASH_MODELS, _gemini_configured, get_gemini_client

from .models import ContentLesson

logger = logging.getLogger(__name__)


def _clamp_hook(text: str, max_words: int = 11) -> str:
    words = [w for w in re.split(r'\s+', (text or '').strip()) if w]
    if len(words) <= max_words:
        return ' '.join(words)
    return ' '.join(words[:max_words]).rstrip(',;:') + '?'


def _strip_json_fences(raw: str) -> str:
    txt = (raw or '').strip()
    if txt.startswith('```'):
        txt = re.sub(r'^```(?:json)?\s*', '', txt)
        txt = re.sub(r'\s*```$', '', txt)
    return txt.strip()


def _fallback_script(title: str, summary: str, source_url: str, brand_voice, lessons: list[str]) -> dict:
    clean_title = (title or 'This new shift').strip()
    summary_short = (summary or '').strip()[:260] or f'{clean_title} is changing how teams ship faster.'
    hooks = [
        {'type': 'question', 'text': _clamp_hook(f'Did you see what changed with {clean_title}?')},
        {'type': 'bold_claim', 'text': _clamp_hook(f'Stop ignoring {clean_title} if you build online.')},
        {'type': 'result_first', 'text': _clamp_hook(f'Cut manual work in half using this new update.')},
    ]
    for h in hooks:
        h['words'] = len(h['text'].split())

    cues = [
        {
            'beat': '0-3s Hook',
            'spoken': hooks[0]['text'],
            'viewer_sees': 'Tight face-to-camera framing + bold 4-word caption punch-in above center safe zone.',
            'duration_sec': 3,
        },
        {
            'beat': '3-18s Context',
            'spoken': f'Here is the real story: {summary_short}',
            'viewer_sees': 'Cut to clean screen recording of the announcement or article headline highlighted.',
            'duration_sec': 15,
        },
        {
            'beat': '18-38s Actionable Breakdown',
            'spoken': 'Most people miss why this matters today. [CHECK] Verify exact pricing or rollout dates from the source link before recording. Here are two steps you can apply right now in your workflow.',
            'viewer_sees': 'Split screen with 2 bullet callouts + finger point cue kept inside 9:16 safe area.',
            'duration_sec': 20,
        },
        {
            'beat': '38-45s CTA',
            'spoken': 'Save this Reel for your next sprint and share it with someone building right now.',
            'viewer_sees': 'Return to face cam, smile, point down lightly toward Save button.',
            'duration_sec': 7,
        },
    ]
    body_script = '\n\n'.join(
        f"[{c['beat']}] {c['spoken']}\n[WHAT THE VIEWER SEES]: {c['viewer_sees']}"
        for c in cues
    )
    tags = ' '.join((getattr(brand_voice, 'default_hashtags', None) or ['#AI', '#TechNews', '#Automation'])[:6])
    caption = f"{hooks[0]['text']}\n\n{summary_short}\n\nSource: {source_url or 'Verified Link'}\n\n{tags}".strip()
    return {
        'hooks': hooks,
        'body_script': body_script,
        'visual_cues': cues,
        'caption': caption,
        'fact_checks': [
            {'claim': 'Verify exact numbers, release dates, and pricing from the source link before posting.', 'status': 'pending'}
        ],
        'lessons_applied': lessons,
        'ai_provider': 'fallback',
    }


def generate_reel_script(org, *, title: str, summary: str = '', source_url: str = '', target_format: str = 'reel') -> dict:
    voice = BrandVoiceSettings.objects.filter(organization=org).first()
    active_lessons = list(
        ContentLesson.objects.filter(organization=org, is_active=True)
        .values_list('lesson_text', flat=True)[:5]
    )

    from .provider_pool import gemini_candidates, gemini_client_for, get_provider_candidates, is_quota_or_auth_error, mark_credential_issue, record_credential_usage
    gem_cands = gemini_candidates(org, _gemini_configured)
    has_free_pool = any(get_provider_candidates(org, p) for p in ('groq', 'openrouter', 'cloudflare_ai'))
    if not gem_cands and not has_free_pool:
        return _fallback_script(title, summary, source_url, voice, active_lessons)

    sample_scripts = (getattr(voice, 'sample_scripts', None) or [])[:3]
    tone = getattr(voice, 'tone', '') or 'Clear, practical, high-retention'
    audience = getattr(voice, 'target_audience', '') or 'Creators, founders, and tech-curious builders'
    cta = getattr(voice, 'cta_style', '') or 'Save for later or send to a teammate'
    brand_prompt = getattr(voice, 'brand_prompt', '') or ''
    banned = ', '.join(getattr(voice, 'banned_words', None) or []) or 'None'

    samples_block = ''
    if sample_scripts:
        formatted = '\n---\n'.join(str(s)[:800] for s in sample_scripts if str(s).strip())
        if formatted:
            samples_block = f"\nCREATOR PAST SCRIPTS (MATCH THIS VOICE & CADENCE):\n{formatted}\n"

    lessons_block = ''
    if active_lessons:
        lessons_block = "\nPROVEN LESSONS FROM PAST REELS (APPLY THESE STRICTLY):\n" + '\n'.join(
            f'- {l}' for l in active_lessons
        )

    prompt = f"""You are writing a high-retention short-form Instagram {target_format.upper()} script.

TOPIC: {title}
SUMMARY: {summary or 'N/A'}
SOURCE URL: {source_url or 'N/A'}

BRAND VOICE:
- Tone: {tone}
- Audience: {audience}
- CTA Style: {cta}
- Prompt Notes: {brand_prompt}
- Banned Words: {banned}
{samples_block}
{lessons_block}

STRICT RULES:
1. Write EXACTLY 3 hooks, each STRICTLY under 12 words:
   - hook 1 type: "question"
   - hook 2 type: "bold_claim"
   - hook 3 type: "result_first"
2. Write ONE spoken body script designed for 35-60 seconds (~90-145 words spoken aloud).
3. Include 4-5 beats with exact "[WHAT THE VIEWER SEES]" cues (screen recording, B-roll, zoom, caption callout). Keep all on-screen text inside center IG Reels safe zone.
4. Any stat, percentage, date, or unverified claim MUST include a "[CHECK]" tag inline and appear in `fact_checks`. Never invent facts not in the summary.
5. Output ONLY valid JSON matching this schema:
{{
  "hooks": [
    {{"type": "question", "text": "..."}},
    {{"type": "bold_claim", "text": "..."}},
    {{"type": "result_first", "text": "..."}}
  ],
  "visual_cues": [
    {{"beat": "0-3s Hook", "spoken": "...", "viewer_sees": "...", "duration_sec": 3}}
  ],
  "body_script": "Full spoken script with [WHAT THE VIEWER SEES] directions...",
  "caption": "Instagram caption with clear CTA and relevant hashtags",
  "fact_checks": [
    {{"claim": "Statement to verify before filming", "status": "pending"}}
  ]
}}"""

    def _normalize_script_payload(data: dict, provider_name: str) -> dict:
        raw_hooks = data.get('hooks') or []
        clean_hooks = []
        default_types = ['question', 'bold_claim', 'result_first']
        for idx in range(3):
            item = raw_hooks[idx] if idx < len(raw_hooks) and isinstance(raw_hooks[idx], dict) else {}
            htype = item.get('type') or default_types[idx]
            htext = _clamp_hook(item.get('text') or f'{title[:50]}', 11)
            clean_hooks.append({
                'type': htype,
                'text': htext,
                'words': len(htext.split()),
            })
        cues = data.get('visual_cues') or []
        body = (data.get('body_script') or '').strip()
        if not body and cues:
            body = '\n\n'.join(
                f"[{c.get('beat', 'Beat')}] {c.get('spoken', '')}\n[WHAT THE VIEWER SEES]: {c.get('viewer_sees', '')}"
                for c in cues
            )
        checks = []
        for fc in data.get('fact_checks') or []:
            if isinstance(fc, str):
                checks.append({'claim': fc, 'status': 'pending'})
            elif isinstance(fc, dict) and fc.get('claim'):
                checks.append({'claim': str(fc['claim']), 'status': fc.get('status') or 'pending'})
        return {
            'hooks': clean_hooks,
            'visual_cues': cues,
            'body_script': body,
            'caption': (data.get('caption') or '').strip(),
            'fact_checks': checks,
            'lessons_applied': active_lessons,
            'ai_provider': provider_name,
        }

    for cred_id, gtok, _lbl in gem_cands:
        try:
            client = gemini_client_for(gtok)
        except Exception as exc:  # noqa: BLE001
            logger.info('Gemini client init failed: %s', exc)
            continue
        for model_name in FLASH_MODELS:
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type='application/json'),
                )
                data = json.loads(_strip_json_fences(getattr(resp, 'text', '') or '{}'))
                if cred_id:
                    record_credential_usage(cred_id, units=1)
                return _normalize_script_payload(data, model_name)
            except Exception as exc:
                logger.warning('Gemini script generation failed on %s: %s', model_name, exc)
                should_fo, is_inv = is_quota_or_auth_error(None, str(exc))
                if should_fo:
                    if cred_id:
                        mark_credential_issue(cred_id, str(exc)[:220], is_invalid=is_inv)
                    break

    from .ai_tools_service import llm_pool_json
    pool_data, pool_eng = llm_pool_json(
        org,
        prompt,
        validator=lambda d: bool(d.get('hooks') or d.get('body_script') or d.get('visual_cues')),
    )
    if pool_data:
        return _normalize_script_payload(pool_data, pool_eng)

    return _fallback_script(title, summary, source_url, voice, active_lessons)
