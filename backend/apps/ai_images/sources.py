"""
Where the words and photos for AI Image posts come from.

  * Tech news  - free RSS feeds (no API key), newest story with a photo
  * A link     - any article URL: title, photo and summary from its meta tags
  * Own topic  - headline + points typed by the user

Key takeaways are written by Gemini when GEMINI_API_KEY is set, otherwise taken from the
article summary. Background pictures for takeaway slides can be made with Pollinations
(free AI image service, no key) and fall back to a crop of the article photo.
"""
from __future__ import annotations

import html
import json
import logging
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urljoin, urlparse
from xml.etree import ElementTree as ET

import requests
from apps.accounts.security_utils import validate_public_http_url

logger = logging.getLogger(__name__)

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 SocialSync'


_MAX_FETCH_BYTES = 15 * 1024 * 1024


def _safe_get(url: str, *, timeout: float = 15, headers: dict | None = None, max_bytes: int = _MAX_FETCH_BYTES, max_redirects: int = 5):
    """
    SSRF-safe GET: validates the URL *and every redirect hop* against private/loopback/metadata
    addresses, and stops reading after ``max_bytes``. Raises ValueError for unsafe URLs.
    """
    current = validate_public_http_url(url)
    hdrs = {'User-Agent': UA, **(headers or {})}
    for _ in range(max_redirects + 1):
        r = requests.get(current, timeout=timeout, headers=hdrs, allow_redirects=False, stream=True)
        if r.status_code in (301, 302, 303, 307, 308) and r.headers.get('location'):
            nxt = urljoin(current, r.headers['location'])
            r.close()
            current = validate_public_http_url(nxt)
            continue
        buf = bytearray()
        for chunk in r.iter_content(64 * 1024):
            buf.extend(chunk)
            if len(buf) > max_bytes:
                r.close()
                raise ValueError('Remote file is too large.')
        r._content = bytes(buf)
        r._content_consumed = True
        return r
    raise ValueError('Too many redirects.')

DEFAULT_FEEDS = [
    'https://techcrunch.com/feed/',
    'https://www.theverge.com/rss/index.xml',
    'https://feeds.arstechnica.com/arstechnica/index',
    'https://www.engadget.com/rss.xml',
    'https://www.wired.com/feed/rss',
    'https://9to5google.com/feed/',
    'https://9to5mac.com/feed/',
    'https://thenextweb.com/feed/',
    'https://www.macrumors.com/macrumors.rss',
    'https://www.gsmarena.com/rss-news-reviews.php3',
]

_CACHE: dict[str, tuple[float, list]] = {}
_CACHE_LOCK = threading.Lock()
CACHE_SECONDS = 600
MAX_CACHE_ENTRIES = 80


class SourceError(Exception):
    """A friendly message for the user (shown as-is)."""


# --------------------------------------------------------------------------- text helpers

def clean_html(text: str) -> str:
    text = re.sub(r'(?is)<(script|style).*?</\1>', ' ', text or '')
    text = re.sub(r'(?s)<[^>]+>', ' ', text)
    text = html.unescape(text)
    text = re.sub(r'\s+', ' ', text).strip()
    # common feed tails
    text = re.sub(r'(The post .* appeared first on .*)$', '', text).strip()
    text = re.sub(r'\s*(Read more|Continue reading)\W*$', '', text, flags=re.I).strip()
    return text


def split_sentences(text: str) -> list[str]:
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9“"\'])', clean_html(text))
    out = []
    for p in parts:
        p = p.strip()
        if 20 <= len(p) <= 190 and not p.lower().startswith(('image:', 'photo:', 'credit')):
            out.append(p)
    return out


def shorten(text: str, limit: int = 150) -> str:
    text = re.sub(r'\s+', ' ', (text or '').strip())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(' ', 1)[0].rstrip(',;:')
    return cut + '…'


# --------------------------------------------------------------------------- RSS

def _local(tag: str) -> str:
    return tag.split('}', 1)[-1] if '}' in tag else tag


def _first_img_in_html(text: str) -> str:
    m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', text or '', re.I)
    return html.unescape(m.group(1)) if m else ''


def parse_feed(xml_bytes: bytes, feed_url: str = '') -> tuple[str, list[dict]]:
    """Parse RSS 2.0 or Atom into simple dicts (rejecting DTD/XXE declarations)."""
    try:
        head = (xml_bytes or b'')[:4096]
        if b'<!DOCTYPE' in head.upper() or b'<!ENTITY' in head.upper():
            return '', []
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return '', []
    feed_title = ''
    items = []
    channel = None
    for el in root.iter():
        if _local(el.tag) == 'channel':
            channel = el
            break
    if channel is not None:
        for ch in channel:
            if _local(ch.tag) == 'title' and ch.text:
                feed_title = ch.text.strip()
                break
        entries = [e for e in channel if _local(e.tag) == 'item']
    else:  # Atom
        for ch in root:
            if _local(ch.tag) == 'title' and ch.text:
                feed_title = ch.text.strip()
        entries = [e for e in root if _local(e.tag) in ('entry', 'item')]

    for e in entries:
        it = {'title': '', 'link': '', 'guid': '', 'summary': '', 'image_url': '', 'published': 0.0}
        content_html = ''
        for ch in e:
            tag = _local(ch.tag)
            txt = (ch.text or '').strip()
            if tag == 'title':
                it['title'] = clean_html(txt)
            elif tag == 'link':
                href = ch.attrib.get('href')
                if href and ch.attrib.get('rel', 'alternate') == 'alternate':
                    it['link'] = href
                elif txt and not it['link']:
                    it['link'] = txt
            elif tag in ('guid', 'id'):
                it['guid'] = txt
            elif tag in ('description', 'summary'):
                it['summary'] = it['summary'] or txt
                content_html = content_html or txt
            elif tag in ('content', 'thumbnail') and ch.attrib.get('url'):
                if not it['image_url'] and (ch.attrib.get('medium', 'image') == 'image' or 'image' in ch.attrib.get('type', '')):
                    it['image_url'] = ch.attrib['url']
            elif tag in ('encoded', 'content'):
                content_html = txt or content_html
            elif tag == 'group':
                for g in ch:
                    if _local(g.tag) in ('content', 'thumbnail') and g.attrib.get('url') and not it['image_url']:
                        it['image_url'] = g.attrib['url']
            elif tag == 'enclosure' and 'image' in ch.attrib.get('type', 'image') and ch.attrib.get('url'):
                it['image_url'] = it['image_url'] or ch.attrib['url']
            elif tag in ('pubDate', 'published', 'updated', 'date') and txt and not it['published']:
                try:
                    it['published'] = parsedate_to_datetime(txt).timestamp()
                except Exception:  # noqa: BLE001
                    try:
                        from datetime import datetime
                        it['published'] = datetime.fromisoformat(txt.replace('Z', '+00:00')).timestamp()
                    except Exception:  # noqa: BLE001
                        pass
        if not it['image_url']:
            it['image_url'] = _first_img_in_html(content_html) or _first_img_in_html(it['summary'])
        if content_html and len(clean_html(content_html)) > len(clean_html(it['summary'])):
            it['summary'] = content_html
        it['summary'] = clean_html(it['summary'])[:1500]
        it['guid'] = it['guid'] or it['link']
        if it['image_url'] and it['image_url'].startswith('//'):
            it['image_url'] = 'https:' + it['image_url']
        if it['title'] and it['guid']:
            items.append(it)
    if not feed_title and feed_url:
        feed_title = urlparse(feed_url).hostname or ''
    return feed_title, items


def source_label(feed_title: str, feed_url: str) -> str:
    title = (feed_title or '').strip()
    if title:
        title = re.split(r'\s[-–|:]\s', title)[0]
        return title[:30]
    host = (urlparse(feed_url).hostname or 'news').replace('www.', '')
    return host.split('.')[0].title()


def fetch_feed(url: str) -> list[dict]:
    try:
        url = validate_public_http_url(url)
    except ValueError:
        return []
    now = time.time()
    with _CACHE_LOCK:
        hit = _CACHE.get(url)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1]
    try:
        r = _safe_get(url, timeout=12, headers={'Accept': 'application/rss+xml, application/xml, text/xml, */*'})
        r.raise_for_status()
        validate_public_http_url(r.url)
        title, items = parse_feed(r.content, url)
    except Exception as exc:  # noqa: BLE001
        logger.info('Feed failed %s: %s', url, exc)
        items, title = [], ''
    label = source_label(title, url)
    for it in items:
        it['source'] = label
        it['feed'] = url
    if items:   # don't remember a failed or empty feed, so Refresh can try again right away
        with _CACHE_LOCK:
            expired = [k for k, (ts, _) in _CACHE.items() if now - ts >= CACHE_SECONDS]
            for k in expired:
                _CACHE.pop(k, None)
            while len(_CACHE) >= MAX_CACHE_ENTRIES:
                oldest_k = min(_CACHE, key=lambda k: _CACHE[k][0])
                _CACHE.pop(oldest_k, None)
            _CACHE[url] = (now, items)
    return items


def latest_news(feeds: list[str] | None = None, limit: int = 30, skip_guids: set | None = None,
                require_image: bool = True) -> list[dict]:
    feeds = [f for f in (feeds or DEFAULT_FEEDS) if f]
    with ThreadPoolExecutor(max_workers=min(8, len(feeds) or 1)) as pool:
        results = list(pool.map(fetch_feed, feeds))
    seen, out = set(), []
    for items in results:
        for it in items:
            key = it['guid']
            if key in seen or (skip_guids and key in skip_guids):
                continue
            if require_image and not it.get('image_url'):
                continue
            seen.add(key)
            out.append(it)
    out.sort(key=lambda x: x.get('published') or 0, reverse=True)
    return out[:limit]


# --------------------------------------------------------------------------- links

def _meta(html_text: str, *names) -> str:
    for n in names:
        for pat in (
            rf'<meta[^>]+(?:property|name)=["\']{re.escape(n)}["\'][^>]*content=["\']([^"\']*)["\']',
            rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]*(?:property|name)=["\']{re.escape(n)}["\']',
        ):
            m = re.search(pat, html_text, re.I)
            if m and m.group(1).strip():
                return html.unescape(m.group(1).strip())
    return ''


def fetch_link(url: str) -> dict:
    url = (url or '').strip()
    try:
        url = validate_public_http_url(url)
    except ValueError as exc:
        raise SourceError(str(exc))
    try:
        r = _safe_get(url, timeout=15, headers={'Accept': 'text/html,*/*'})
        r.raise_for_status()
        validate_public_http_url(r.url)
    except SourceError:
        raise
    except ValueError as exc:
        raise SourceError(str(exc))
    except Exception:  # noqa: BLE001
        raise SourceError('Could not open that link. Check it opens in your browser, or use "Your own topic".')
    page = r.text[:600000]
    title = _meta(page, 'og:title', 'twitter:title')
    if not title:
        m = re.search(r'<title[^>]*>(.*?)</title>', page, re.I | re.S)
        title = clean_html(m.group(1)) if m else ''
    image = _meta(page, 'og:image', 'og:image:url', 'twitter:image', 'twitter:image:src')
    if image:
        image = urljoin(url, image)
    desc = _meta(page, 'og:description', 'description', 'twitter:description')
    paras = re.findall(r'<p[^>]*>(.*?)</p>', page, re.I | re.S)
    body = ' '.join(clean_html(p) for p in paras[:12])
    site = _meta(page, 'og:site_name') or (urlparse(url).hostname or '').replace('www.', '').split('.')[0].title()
    if not title:
        raise SourceError('That page has no title we can use. Try another link or "Your own topic".')
    return {
        'title': clean_html(title)[:200],
        'link': url,
        'guid': url,
        'summary': clean_html(f'{desc} {body}')[:2000],
        'image_url': image,
        'source': site[:30],
    }


# --------------------------------------------------------------------------- images

def download_image(url: str, timeout: int = 20, retries: int = 2) -> bytes | None:
    if not url:
        return None
    for attempt in range(retries + 1):
        try:
            r = _safe_get(url, timeout=timeout, headers={'Accept': 'image/*,*/*'})
            if r.status_code == 200 and r.content and len(r.content) > 2000:
                ctype = r.headers.get('content-type', '')
                if 'image' in ctype or r.content[:4] in (b'\xff\xd8\xff\xe0', b'\xff\xd8\xff\xe1', b'\x89PNG') or r.content[:3] == b'\xff\xd8\xff' or r.content[:4] == b'RIFF':
                    return r.content
        except ValueError as exc:  # unsafe/oversized URL: never retry
            logger.info('Image download refused (%s): %s', url[:120], exc)
            return None
        except Exception as exc:  # noqa: BLE001
            logger.info('Image download failed (%s): %s', url[:120], exc)
        time.sleep(1 + attempt)
    return None


_SIZE_PARAMS = {'w', 'h', 'width', 'height', 'resize', 'fit', 'crop', 'quality', 'q', 'strip', 'ssl', 'dpr'}


def bigger_image_urls(url: str) -> list[str]:
    """Guess full-size versions of a feed thumbnail (WordPress '-300x200.jpg', '?w=640' and similar)."""
    if not url:
        return []
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    out = []
    no_wp = re.sub(r'-\d{2,4}x\d{2,4}(?=\.(?:jpe?g|png|webp)(?:$|\?))', '', url, flags=re.I)
    if no_wp != url:
        out.append(no_wp)
    parts = urlsplit(no_wp)
    if parts.query:
        keep = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in _SIZE_PARAMS]
        if len(keep) != len(parse_qsl(parts.query, keep_blank_values=True)):
            out.append(urlunsplit(parts._replace(query=urlencode(keep))))
            sized = keep + [('w', '2048')]
            out.append(urlunsplit(parts._replace(query=urlencode(sized))))
    return [u for u in dict.fromkeys(out) if u != url]


def _page_image(link: str) -> str:
    try:
        r = _safe_get(link, timeout=8, headers={'Accept': 'text/html,*/*'})
        if r.status_code != 200:
            return ''
        page = r.text[:400000]
        img = _meta(page, 'og:image:secure_url', 'og:image', 'og:image:url', 'twitter:image', 'twitter:image:src')
        return urljoin(link, img) if img else ''
    except Exception:  # noqa: BLE001
        return ''


def _pixels(data: bytes) -> int:
    try:
        from PIL import Image
        import io as _io
        with Image.open(_io.BytesIO(data)) as im:
            return im.width * im.height
    except Exception:  # noqa: BLE001
        return 0


def best_image(image_url: str, link: str = '', want_width: int = 1200) -> bytes | None:
    """
    Get the sharpest photo for the cover: the article's own share image (usually 1200px+),
    full-size versions of the feed thumbnail, then the thumbnail itself. Keeps the largest one.
    """
    candidates = []
    page_img = _page_image(link) if link else ''
    for u in [page_img, *bigger_image_urls(page_img), *bigger_image_urls(image_url), image_url]:
        if u and u not in candidates:
            candidates.append(u)
    best, best_px = None, 0
    for u in candidates[:4]:
        data = download_image(u, timeout=12, retries=0)
        if not data:
            continue
        px = _pixels(data)
        if px > best_px:
            best, best_px = data, px
        if best_px >= want_width * want_width * 0.55:
            break
    return best


def ai_background(prompt: str, width: int = 1080, height: int = 1350) -> bytes | None:
    """Free AI picture from Pollinations (no key). Returns None if the service is slow or down."""
    prompt = re.sub(r'\s+', ' ', prompt or '').strip()[:300]
    if not prompt:
        return None
    full = (f'{prompt}, cinematic photo, dramatic lighting, high detail, dark moody background, '
            'no text, no letters, no watermark')
    seed = random.randint(1, 10_000_000)
    url = (f'https://image.pollinations.ai/prompt/{quote(full)}?width={width}&height={height}'
           f'&seed={seed}&nologo=true&model=flux')
    return download_image(url, timeout=45, retries=0)


# --------------------------------------------------------------------------- AI text

def _gemini_ready() -> bool:
    try:
        from apps.ai_assistant.gemini_service import _gemini_configured
        return _gemini_configured()
    except Exception:  # noqa: BLE001
        return False


def ai_slide_text(headline: str, summary: str, count: int, brand_name: str = '') -> dict:
    """
    Returns {'takeaways': [...], 'highlights': [...], 'cover_highlight': str, 'prompts': [...]}.
    Uses Gemini when configured; otherwise picks sentences from the summary.
    """
    count = max(0, min(int(count or 0), 5))
    result = {'takeaways': [], 'highlights': [], 'cover_highlight': '', 'prompts': [], 'by_ai': False}
    if count and _gemini_ready():
        try:
            from apps.ai_assistant.gemini_service import get_gemini_client, _call_gemini_with_fallback, _strip_code_fence
            prompt = f"""
You write short Instagram carousel slides for a news page called "{brand_name or 'our page'}".
Headline: {headline}
Article text: {summary[:1800] or '(none - use the headline only)'}

Return ONLY JSON:
{{"cover_highlight": "one word from the headline to colour",
  "takeaways": [{{"text": "one fact, max 130 characters, plain words, no emoji", "highlight": "one word from text", "image_prompt": "short visual scene for a background photo, no text"}}]}}
Give exactly {count} takeaways. Only use facts from the article. Do not repeat the headline.
"""
            client = get_gemini_client()
            resp = _call_gemini_with_fallback(client, prompt)
            data = json.loads(_strip_code_fence(getattr(resp, 'text', '') or '{}'))
            tks = [t for t in (data.get('takeaways') or []) if isinstance(t, dict) and t.get('text')]
            if tks:
                result['takeaways'] = [shorten(str(t['text']), 150) for t in tks[:count]]
                result['highlights'] = [str(t.get('highlight') or '') for t in tks[:count]]
                result['prompts'] = [str(t.get('image_prompt') or '') for t in tks[:count]]
                result['cover_highlight'] = str(data.get('cover_highlight') or '')
                result['by_ai'] = True
                return result
        except Exception as exc:  # noqa: BLE001
            logger.info('Gemini slide text failed, using article text: %s', exc)

    sentences = [s for s in split_sentences(summary) if s.lower()[:40] not in headline.lower()]
    result['takeaways'] = [shorten(s, 150) for s in sentences[:count]]
    result['prompts'] = [shorten(s, 120) for s in result['takeaways']]
    return result
