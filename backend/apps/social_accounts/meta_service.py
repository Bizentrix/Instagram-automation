import os
import hmac
import hashlib
import time
import json
import base64
import requests
from datetime import timedelta, time as dt_time
from django.conf import settings
from django.utils import timezone
from .models import SocialAccount, OAuthCredential, MetaOAuthSession, ChannelScheduleSlot
from .crypto import decrypt_token
from apps.accounts.models import Organization

# Meta retires Graph API versions ~2 years after release; override with META_GRAPH_VERSION in backend/.env
GRAPH_API_VERSION = (os.getenv("META_GRAPH_VERSION") or "v25.0").strip()
GRAPH_API_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
OAUTH_DIALOG_URL = f"https://www.facebook.com/{GRAPH_API_VERSION}/dialog/oauth"
INSTAGRAM_LOGIN_DIALOG_URL = "https://www.instagram.com/oauth/authorize"
INSTAGRAM_GRAPH_BASE = f"https://graph.instagram.com/{GRAPH_API_VERSION}"


def graph_base(account=None):
    """Accounts connected with Instagram Login use graph.instagram.com; everything else graph.facebook.com."""
    if account is not None and getattr(account, "connection_source", "") == "instagram_login":
        return INSTAGRAM_GRAPH_BASE
    return GRAPH_API_BASE

INSTAGRAM_DIRECT_SCOPES = [
    "instagram_business_basic",
    "instagram_business_content_publish",
    "instagram_business_manage_comments",
    "instagram_business_manage_insights",
]

INSTAGRAM_SCOPES = [
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_comments",
    "instagram_manage_insights",
    "pages_show_list",
    "pages_read_engagement",
    "business_management",
]

FACEBOOK_SCOPES = [
    "pages_show_list",
    "pages_manage_posts",
    "pages_read_engagement",
    "pages_manage_engagement",
    "read_insights",
]

# Scopes requested at login (verified working with Business-type Meta apps).
LOGIN_SCOPES = [
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "pages_manage_engagement",
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_comments",
    "instagram_manage_insights",
    "business_management",
]

DEFAULT_PERMISSIONS = [
    "instagram_basic",
    "instagram_content_publish",
    "instagram_manage_comments",
    "instagram_manage_insights",
    "pages_show_list",
    "pages_read_engagement",
    "pages_manage_posts",
    "business_management",
    "public_profile",
]

# DM automation (Comment-to-DM flows) needs messaging permissions. They are only requested when
# META_ENABLE_MESSAGING=True, because Meta rejects the whole login if the app has not added them yet.
# Deleting Instagram posts needs instagram_manage_contents. Turn on with META_ENABLE_POST_DELETE=True
# only after adding that permission to the Meta app (otherwise Meta rejects the login).
if str(os.getenv("META_ENABLE_POST_DELETE", "False")).lower() in ("1", "true", "yes"):
    LOGIN_SCOPES = LOGIN_SCOPES + ["instagram_manage_contents"]

if str(os.getenv("META_ENABLE_MESSAGING", "False")).lower() in ("1", "true", "yes"):
    LOGIN_SCOPES = LOGIN_SCOPES + ["instagram_manage_messages", "pages_messaging"]
    INSTAGRAM_DIRECT_SCOPES = INSTAGRAM_DIRECT_SCOPES + ["instagram_business_manage_messages"]

def generate_state(platform="instagram", user_id=None, org_id=None):
    """Generate a tamper-proof signed state token for OAuth CSRF protection."""
    payload = {
        "platform": platform,
        "user_id": str(user_id) if user_id else "anonymous",
        "org_id": int(org_id) if org_id is not None else None,
        "timestamp": int(time.time()),
        "nonce": os.urandom(8).hex(),
    }
    payload_str = json.dumps(payload, sort_keys=True)
    payload_b64 = base64.urlsafe_b64encode(payload_str.encode()).decode()
    secret = settings.SECRET_KEY.encode()
    sig = hmac.new(secret, payload_b64.encode(), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"

def verify_state(state):
    """Verify state token signature and expiration (valid for 15 minutes)."""
    try:
        parts = state.split(".")
        if len(parts) != 2:
            return None
        payload_b64, sig = parts
        secret = settings.SECRET_KEY.encode()
        expected_sig = hmac.new(secret, payload_b64.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload_json = base64.urlsafe_b64decode(payload_b64.encode()).decode()
        data = json.loads(payload_json)
        # Check expiration (15 minutes)
        if time.time() - data.get("timestamp", 0) > 900:
            return None
        return data
    except Exception:
        return None

def is_meta_configured():
    """Check if Meta App ID and Secret are configured in settings."""
    app_id = getattr(settings, "META_APP_ID", "") or os.getenv("META_APP_ID", "")
    app_secret = getattr(settings, "META_APP_SECRET", "") or os.getenv("META_APP_SECRET", "")
    return bool(app_id and app_secret)

def get_instagram_unified_config_id() -> str:
    """Configuration ID of the Instagram API 'Unified login' configuration (META_INSTAGRAM_LOGIN_CONFIG_ID)."""
    return (getattr(settings, "META_INSTAGRAM_LOGIN_CONFIG_ID", "") or os.getenv("META_INSTAGRAM_LOGIN_CONFIG_ID", "")).strip()


def fetch_unified_instagram_accounts(access_token):
    """
    Unified login returns a system-user token scoped to the Instagram account(s) the person chose.
    Discover them with /me/assigned_instagram_accounts (no Facebook Page involved).
    """
    fields = "id,username,name,profile_picture_url,followers_count,follows_count,media_count,biography"
    resp = requests.get(
        f"{GRAPH_API_BASE}/me/assigned_instagram_accounts",
        params={"fields": fields, "access_token": access_token, "limit": 50},
        timeout=12,
    ).json()
    if "error" in resp:
        # Some versions only return ids on this edge: retry with ids, then look each one up
        resp = requests.get(
            f"{GRAPH_API_BASE}/me/assigned_instagram_accounts",
            params={"access_token": access_token, "limit": 50},
            timeout=12,
        ).json()
        if "error" in resp:
            raise ValueError(f"Instagram (Unified login) Error: {resp['error'].get('message')}")
    accounts = []
    for row in resp.get("data") or []:
        ig_id = str(row.get("id") or "")
        if not ig_id:
            continue
        if not row.get("username"):
            detail = requests.get(
                f"{GRAPH_API_BASE}/{ig_id}", params={"fields": fields, "access_token": access_token}, timeout=10
            ).json()
            if "error" not in detail:
                row = {**row, **detail}
        accounts.append({
            "id": ig_id,
            "username": row.get("username") or ig_id,
            "name": row.get("name") or row.get("username") or ig_id,
            "biography": row.get("biography", ""),
            "profile_picture_url": row.get("profile_picture_url", ""),
            "followers_count": int(row.get("followers_count") or 0),
            "follows_count": int(row.get("follows_count") or 0),
            "media_count": int(row.get("media_count") or 0),
            "account_tier": "business",
            "page_id": "",
            "page_name": "",
            "access_token": access_token,
            "connection_source": "meta_unified",
        })
    return {"facebook_pages": [], "instagram_accounts": accounts}


def get_meta_oauth_url(platform="instagram", redirect_uri=None, user_id=None, org_id=None, scopes=None, custom_state=None):
    """Construct the official Meta OAuth authorization URL."""
    app_id = getattr(settings, "META_APP_ID", "") or os.getenv("META_APP_ID", "")
    base_redirect = redirect_uri or getattr(settings, "META_REDIRECT_URI", "") or "http://localhost:5173/social-accounts"
    state = custom_state or generate_state(platform=platform, user_id=user_id, org_id=org_id)

    if not is_meta_configured():
        return {
            "oauth_url": None,
            "is_configured": False,
            "state": state,
            "message": "Meta App ID & Secret are not configured in backend/.env.",
        }

    # One login asks for both Instagram and Page permissions, so Instagram accounts and their linked
    # Facebook Pages are discovered together (like Buffer). Override with META_OAUTH_SCOPES if needed.
    # Instagram button + Unified Login configuration ("Instagram Login Compatible"): people log in
    # with their Instagram account directly, no Facebook Page needed. Built exactly like the
    # Login URL Meta shows under Use cases -> Instagram API -> API setup with Unified login.
    unified_cfg = get_instagram_unified_config_id()
    if platform == 'instagram' and unified_cfg:
        from urllib.parse import quote
        oauth_url = (
            "https://www.facebook.com/dialog/oauth?"
            f"client_id={app_id}&"
            f"config_id={quote(unified_cfg, safe='')}&"
            "override_default_response_type=true&"
            f"redirect_uri={quote(base_redirect, safe='')}&"
            "response_type=code&"
            # prompt=login shows Meta's "Continue with Facebook / Continue with Instagram" screen, so any
            # Instagram account can be logged in and connected - not only the ones in the business portfolio
            "prompt=login&"
            f"state={quote(state, safe='')}"
        )
        return {
            "oauth_url": oauth_url,
            "is_configured": True,
            "state": state,
            "app_id": app_id,
            "redirect_uri": base_redirect,
            "login_type": "instagram_unified",
        }

    env_scopes = (getattr(settings, "META_OAUTH_SCOPES", "") or os.getenv("META_OAUTH_SCOPES", "")).strip()
    target_scopes = scopes or (
        [x.strip() for x in env_scopes.split(',') if x.strip()] if env_scopes else LOGIN_SCOPES
    )
    scope_str = ",".join(target_scopes)
    from urllib.parse import quote

    # Facebook Login for Business apps use a Configuration ID (set up in the Meta dashboard)
    # instead of a scope list. META_INSTAGRAM_CONFIG_ID overrides it for Instagram connects.
    # Configuration IDs are used only when META_USE_CONFIG_ID=True (plain scopes are the reliable default)
    use_config = str(os.getenv("META_USE_CONFIG_ID", "False")).strip().lower() == "true"
    config_id = (getattr(settings, "META_CONFIG_ID", "") or os.getenv("META_CONFIG_ID", "")).strip() if use_config else ""

    if platform == 'instagram' and use_config:
        config_id = (getattr(settings, "META_INSTAGRAM_CONFIG_ID", "") or os.getenv("META_INSTAGRAM_CONFIG_ID", "")).strip() or config_id
    login_param = (
        f"config_id={quote(config_id, safe='')}&override_default_response_type=true&"
        if config_id
        else f"scope={quote(scope_str, safe=',')}&"
    )
    oauth_url = (
        f"{OAUTH_DIALOG_URL}?"
        f"client_id={app_id}&"
        f"redirect_uri={quote(base_redirect, safe='')}&"
        f"{login_param}"
        f"response_type=code&"
        f"state={quote(state, safe='')}"
        + ("" if config_id else "&auth_type=rerequest")
    )

    return {
        "oauth_url": oauth_url,
        "is_configured": True,
        "state": state,
        "app_id": app_id,
        "redirect_uri": base_redirect,
        "scopes": target_scopes,
    }

def exchange_code_for_token(code, redirect_uri=None):
    """
    Exchange authorization code for a short-lived token,
    then exchange it for a 60-day long-lived User Access Token.
    """
    app_id = getattr(settings, "META_APP_ID", "") or os.getenv("META_APP_ID", "")
    app_secret = getattr(settings, "META_APP_SECRET", "") or os.getenv("META_APP_SECRET", "")
    base_redirect = redirect_uri or getattr(settings, "META_REDIRECT_URI", "") or "http://localhost:5173/social-accounts"

    # Step 1: Exchange code for short-lived token
    token_url = f"{GRAPH_API_BASE}/oauth/access_token"
    params = {
        "client_id": app_id,
        "client_secret": app_secret,
        "redirect_uri": base_redirect,
        "code": code,
    }
    resp = requests.get(token_url, params=params, timeout=12)
    data = resp.json()
    if "error" in data:
        raise ValueError(f"Meta Token Exchange Error: {data['error'].get('message', 'Unknown error')}")

    short_token = data.get("access_token")
    if not short_token:
        raise ValueError("Meta OAuth did not return an access_token.")

    # Step 2: Exchange short-lived token for 60-day long-lived token
    exchange_url = f"{GRAPH_API_BASE}/oauth/access_token"
    exchange_params = {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_token,
    }
    long_resp = requests.get(exchange_url, params=exchange_params, timeout=12)
    long_data = long_resp.json()
    if "error" in long_data:
        # System-user tokens (Unified login) never expire and can't be exchanged
        return short_token, int(data.get("expires_in") or 315360000)

    long_token = long_data.get("access_token", short_token)
    expires_in = int(long_data.get("expires_in") or 5184000)
    return long_token, expires_in


def refresh_meta_access_token(access_token, connection_source="meta_oauth", platform="facebook", account_id=None):
    """
    Refresh a long-lived Meta or Instagram access token before expiry.
    For Facebook Pages, a Page Access Token derived from a long-lived user token is permanent
    (never expires) in Meta Graph API. Its health is verified via direct node query.
    For User tokens, it exchanges using fb_exchange_token or ig_refresh_token.
    Raises ValueError on any true revocation (code 190) so callers can mark status='expired'.
    """
    if not access_token:
        raise ValueError("Missing access token for refresh.")

    if connection_source == "instagram_login":
        resp = requests.get(
            "https://graph.instagram.com/refresh_access_token",
            params={
                "grant_type": "ig_refresh_token",
                "access_token": access_token,
            },
            timeout=12,
        )
        data = resp.json()
        if "error" in data or resp.status_code >= 400:
            err = data.get("error", {}) if isinstance(data, dict) else {}
            raise ValueError(err.get("message") or "Instagram token refresh failed.")
        new_tok = data.get("access_token")
        if not new_tok:
            raise ValueError("Instagram refresh response omitted access_token.")
        return new_tok, int(data.get("expires_in") or 5184000)

    # For Facebook Page tokens:
    # In Meta Graph API, Page access tokens derived from a long-lived user token never expire.
    # Exchanging them via fb_exchange_token is invalid and returns error or missing expires_in.
    # We verify the Page token validity directly against the Graph API node.
    if platform == "facebook" or (account_id and not str(account_id).startswith("demo_")):
        node = account_id or "me"
        try:
            check_resp = requests.get(
                f"{GRAPH_API_BASE}/{node}",
                params={"fields": "id,name", "access_token": access_token},
                timeout=12,
            )
            check_data = check_resp.json()
            if check_resp.status_code == 200 and "id" in check_data:
                # Page token is completely valid and active!
                return access_token, 31536000  # 1 year rolling window
            if "error" in check_data:
                err = check_data["error"]
                # Only raise if Meta explicitly invalidates session (Code 190)
                if err.get("code") in (190, 102):
                    raise ValueError(err.get("message") or "Facebook Page access token expired or invalidated.")
        except ValueError:
            raise
        except Exception:
            # Temporary network glitch; do not falsely expire the token
            return access_token, 5184000

    app_id = getattr(settings, "META_APP_ID", "") or os.getenv("META_APP_ID", "")
    app_secret = getattr(settings, "META_APP_SECRET", "") or os.getenv("META_APP_SECRET", "")
    if not (app_id and app_secret):
        raise ValueError("META_APP_ID and META_APP_SECRET must be set to refresh Meta tokens.")

    resp = requests.get(
        f"{GRAPH_API_BASE}/oauth/access_token",
        params={
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": access_token,
        },
        timeout=12,
    )
    data = resp.json()
    if "error" in data or resp.status_code >= 400:
        err = data.get("error", {}) if isinstance(data, dict) else {}
        raise ValueError(err.get("message") or "Meta Graph token refresh failed.")

    new_tok = data.get("access_token") or access_token
    return new_tok, int(data.get("expires_in") or 5184000)

def fetch_meta_user_accounts(user_access_token):
    """
    Query Graph API for user's Facebook Pages and linked Instagram Business/Creator accounts.
    """
    url = f"{GRAPH_API_BASE}/me/accounts"
    params = {
        "fields": (
            "id,name,access_token,category,fan_count,followers_count,"
            "picture.type(large){url},"
            "instagram_business_account{id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url},"
            "connected_instagram_account{id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url}"
        ),
        "access_token": user_access_token,
        "limit": 100,
    }
    resp = requests.get(url, params=params, timeout=12)
    data = resp.json()

    # Never write this response to disk: it contains every Page's access token.

    if "error" in data:
        raise ValueError(f"Graph API Error: {data['error'].get('message', 'Failed to fetch accounts')}")

    pages = data.get("data", [])
    results = {
        "facebook_pages": [],
        "instagram_accounts": [],
    }
    seen_fb_ids = set()
    seen_ig_ids = set()

    for page in pages:
        page_id = page.get("id")
        page_name = page.get("name")
        page_token = page.get("access_token")
        page_category = page.get("category", "Facebook Page")
        pic_url = page.get("picture", {}).get("data", {}).get("url", "")
        page_followers = page.get("followers_count") if page.get("followers_count") is not None else page.get("fan_count", 0)

        if page_id and page_id not in seen_fb_ids:
            seen_fb_ids.add(page_id)
            results["facebook_pages"].append({
                "id": page_id,
                "name": page_name,
                "access_token": page_token,
                "profile_picture_url": pic_url,
                "followers_count": int(page_followers or 0),
                "category": page_category,
            })

        ig_account = page.get("instagram_business_account") or page.get("connected_instagram_account")
        if ig_account and ig_account.get("id") not in seen_ig_ids:
            seen_ig_ids.add(ig_account.get("id"))
            results["instagram_accounts"].append({
                "id": ig_account.get("id"),
                "username": ig_account.get("username"),
                "name": ig_account.get("name") or ig_account.get("username"),
                "biography": ig_account.get("biography", ""),
                "profile_picture_url": ig_account.get("profile_picture_url") or pic_url,
                "followers_count": int(ig_account.get("followers_count") or 0),
                "follows_count": int(ig_account.get("follows_count") or 0),
                "media_count": int(ig_account.get("media_count") or 0),
                "category": page_category,
                "page_id": page_id,
                "page_name": page_name,
                "access_token": page_token or user_access_token,
                "connection_source": "meta_oauth",
            })

    # Also check Business Manager portfolios if accessible
    try:
        biz_resp = requests.get(
            f"{GRAPH_API_BASE}/me/businesses",
            params={
                "fields": "id,name,owned_instagram_accounts{id,username,name,profile_picture_url},owned_pages{id,name,access_token,category,fan_count,followers_count,picture.type(large){url},instagram_business_account{id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url}}",
                "access_token": user_access_token,
            },
            timeout=10,
        )
        biz_data = biz_resp.json()
        for biz in biz_data.get("data", []):
            for bpage in biz.get("owned_pages", {}).get("data", []):
                bpid = bpage.get("id")
                bpname = bpage.get("name")
                bptoken = bpage.get("access_token") or user_access_token
                bpcat = bpage.get("category", "Facebook Page")
                bppic = bpage.get("picture", {}).get("data", {}).get("url", "")
                bpfol = bpage.get("followers_count") if bpage.get("followers_count") is not None else bpage.get("fan_count", 0)
                if bpid and bpid not in seen_fb_ids:
                    seen_fb_ids.add(bpid)
                    results["facebook_pages"].append({
                        "id": bpid,
                        "name": bpname,
                        "access_token": bptoken,
                        "profile_picture_url": bppic,
                        "followers_count": int(bpfol or 0),
                        "category": bpcat,
                    })
                big = bpage.get("instagram_business_account")
                if big and big.get("id") not in seen_ig_ids:
                    seen_ig_ids.add(big.get("id"))
                    results["instagram_accounts"].append({
                        "id": big.get("id"),
                        "username": big.get("username"),
                        "name": big.get("name") or big.get("username"),
                        "biography": big.get("biography", ""),
                        "profile_picture_url": big.get("profile_picture_url") or bppic,
                        "followers_count": int(big.get("followers_count") or 0),
                        "follows_count": int(big.get("follows_count") or 0),
                        "media_count": int(big.get("media_count") or 0),
                        "category": bpcat,
                        "page_id": bpid,
                        "page_name": bpname,
                        "access_token": bptoken,
                        "connection_source": "meta_oauth",
                    })
    except Exception:
        pass

    return results


def get_live_meta_context(org=None):
    """
    Returns (ig_business_id, access_token) from active live Meta OAuth credentials or latest MetaOAuthSession
    scoped strictly to the given Organization when provided.
    """
    qs = SocialAccount.objects.filter(
        platform='instagram',
        is_active=True,
        connection_source='meta_oauth',
    ).exclude(status='disconnected')
    if org is not None:
        qs = qs.filter(organization=org)
    ig_acc = qs.order_by('-last_synced_at').first()
    if ig_acc:
        token = ig_acc.get_access_token()
        if token and not token.startswith('EAAB...'):
            return ig_acc.account_id, token

    sess_qs = MetaOAuthSession.objects.filter(mode='live')
    if org is not None:
        sess_qs = sess_qs.filter(organization=org)
    sessions = sess_qs.order_by('-updated_at')[:5]
    for s in sessions:
        raw = s.raw_meta_data or {}
        ig_list = raw.get('instagram_accounts') or []
        if ig_list:
            ig0 = ig_list[0]
            tok = ig0.get('access_token') or (decrypt_token(s.user_access_token) if s.user_access_token else '')
            if ig0.get('id') and tok and not tok.startswith('EAAB...'):
                return str(ig0['id']), tok

    return None, None


def lookup_instagram_profile_live(target_username, ig_business_id=None, access_token=None, org=None):
    """
    Fetches authentic, real-time Instagram Business/Creator profile metadata via Meta Graph API.
    Uses direct node lookup if target matches the authenticated account, otherwise uses business_discovery.

    Credentials must come from the caller or from ``org``. There is deliberately no
    organisation-less fallback: that would borrow another workspace's token.
    """
    clean_handle = (target_username or '').strip().lstrip('@').lower()
    if not clean_handle:
        raise ValueError("Please provide a valid Instagram username.")

    if (not ig_business_id or not access_token) and org is not None:
        ig_business_id, access_token = get_live_meta_context(org=org)

    if not ig_business_id or not access_token:
        raise ValueError(
            "No active Meta OAuth session found. Please authenticate with Meta first so SocialSync can fetch real account data."
        )

    # First check direct node if clean_handle might match authenticated account
    direct_resp = requests.get(
        f"{GRAPH_API_BASE}/{ig_business_id}",
        params={
            "fields": "id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url",
            "access_token": access_token,
        },
        timeout=10,
    )
    direct_data = direct_resp.json()
    if "error" not in direct_data and (direct_data.get("username") or "").lower() == clean_handle:
        return {
            "id": str(direct_data["id"]),
            "username": f"@{direct_data['username']}",
            "name": direct_data.get("name") or direct_data["username"],
            "biography": direct_data.get("biography", ""),
            "followers_count": int(direct_data.get("followers_count") or 0),
            "follows_count": int(direct_data.get("follows_count") or 0),
            "media_count": int(direct_data.get("media_count") or 0),
            "profile_picture_url": direct_data.get("profile_picture_url", ""),
            "access_token": access_token,
            "connection_source": "meta_oauth",
        }

    # Otherwise use official Meta business_discovery endpoint
    bd_resp = requests.get(
        f"{GRAPH_API_BASE}/{ig_business_id}",
        params={
            "fields": f"business_discovery.username({clean_handle}){{id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url}}",
            "access_token": access_token,
        },
        timeout=10,
    )
    bd_data = bd_resp.json()
    if "error" in bd_data:
        err_msg = bd_data["error"].get("message", "Could not look up Instagram profile via Meta Graph API.")
        raise ValueError(f"@{clean_handle}: {err_msg}")

    profile = bd_data.get("business_discovery")
    if not profile or not profile.get("id"):
        raise ValueError(f"Instagram Business/Creator account @{clean_handle} was not found on Meta Graph API.")

    return {
        "id": str(profile["id"]),
        "username": f"@{profile.get('username', clean_handle)}",
        "name": profile.get("name") or profile.get("username") or clean_handle,
        "biography": profile.get("biography", ""),
        "followers_count": int(profile.get("followers_count") or 0),
        "follows_count": int(profile.get("follows_count") or 0),
        "media_count": int(profile.get("media_count") or 0),
        "profile_picture_url": profile.get("profile_picture_url", ""),
        "access_token": access_token,
        "connection_source": "business_discovery",
    }


def is_instagram_direct_configured():
    """Check if direct Instagram Login OAuth (no Facebook Page required) is configured."""
    ig_app_id = getattr(settings, "INSTAGRAM_APP_ID", "") or os.getenv("INSTAGRAM_APP_ID", "")
    ig_app_secret = getattr(settings, "INSTAGRAM_APP_SECRET", "") or os.getenv("INSTAGRAM_APP_SECRET", "")
    return bool(ig_app_id and ig_app_secret)


def get_instagram_login_oauth_url(redirect_uri=None, user_id=None, custom_state=None):
    """Build direct Instagram Login OAuth URL if INSTAGRAM_APP_ID is configured."""
    ig_app_id = getattr(settings, "INSTAGRAM_APP_ID", "") or os.getenv("INSTAGRAM_APP_ID", "")
    base_redirect = redirect_uri or getattr(settings, "META_REDIRECT_URI", "") or "http://localhost:5173/social-accounts"
    state = custom_state or f"{os.urandom(12).hex()}:instagram:ig_direct"

    if not is_instagram_direct_configured():
        return {
            "oauth_url": None,
            "is_configured": False,
            "state": state,
            "message": "Direct Instagram App ID not set; use Facebook-linked Meta OAuth, live business lookup, or Reminder Mode.",
        }

    scope_str = ",".join(INSTAGRAM_DIRECT_SCOPES)
    from urllib.parse import quote
    oauth_url = (
        f"{INSTAGRAM_LOGIN_DIALOG_URL}?"
        f"client_id={ig_app_id}&"
        f"redirect_uri={quote(base_redirect, safe='')}&"
        f"scope={quote(scope_str, safe=',')}&"
        f"response_type=code&"
        f"enable_fb_login=0&"
        # Always show Instagram's login / account chooser, so a different account can be added each time
        f"force_reauth=true&"
        f"state={quote(state, safe='')}"
    )
    return {
        "oauth_url": oauth_url,
        "is_configured": True,
        "state": state,
        "app_id": ig_app_id,
        "redirect_uri": base_redirect,
    }


def exchange_instagram_code_for_token(code, redirect_uri=None):
    """
    Exchange authorization code from direct Instagram Login API (api.instagram.com)
    when INSTAGRAM_APP_ID & INSTAGRAM_APP_SECRET are configured.
    """
    ig_app_id = getattr(settings, "INSTAGRAM_APP_ID", "") or os.getenv("INSTAGRAM_APP_ID", "")
    ig_app_secret = getattr(settings, "INSTAGRAM_APP_SECRET", "") or os.getenv("INSTAGRAM_APP_SECRET", "")
    base_redirect = redirect_uri or getattr(settings, "META_REDIRECT_URI", "") or "http://localhost:5173/social-accounts"

    resp = requests.post(
        "https://api.instagram.com/oauth/access_token",
        data={
            "client_id": ig_app_id,
            "client_secret": ig_app_secret,
            "grant_type": "authorization_code",
            "redirect_uri": base_redirect,
            "code": code,
        },
        timeout=12,
    )
    data = resp.json()
    if "error_message" in data or "error" in data:
        raise ValueError(f"Instagram Token Exchange Error: {data.get('error_message') or data.get('error')}")
    short_token = data.get("access_token")
    if not short_token:
        raise ValueError("Instagram did not return an access_token.")

    long_resp = requests.get(
        "https://graph.instagram.com/access_token",
        params={
            "grant_type": "ig_exchange_token",
            "client_secret": ig_app_secret,
            "access_token": short_token,
        },
        timeout=10,
    ).json()
    return long_resp.get("access_token", short_token), long_resp.get("expires_in", 5184000)


def fetch_instagram_direct_profile(access_token):
    """Fetch authenticated profile from graph.instagram.com/me for Direct Instagram Login."""
    resp = requests.get(
        f"https://graph.instagram.com/{GRAPH_API_VERSION}/me",
        params={
            "fields": "id,user_id,username,name,account_type,profile_picture_url,followers_count,follows_count,media_count",
            "access_token": access_token,
        },
        timeout=10,
    ).json()
    if "error" in resp:
        raise ValueError(f"Instagram Graph API Error: {resp['error'].get('message')}")
    ig_id = str(resp.get("user_id") or resp.get("id") or "")
    tier = (resp.get("account_type") or "BUSINESS").lower()
    if tier == "media_creator":
        tier = "creator"
    elif tier not in ("business", "creator", "personal"):
        tier = "business"
    return {
        "facebook_pages": [],
        "instagram_accounts": [{
            "id": ig_id,
            "username": resp.get("username", ""),
            "name": resp.get("name") or resp.get("username", ""),
            "biography": "",
            "profile_picture_url": resp.get("profile_picture_url", ""),
            "followers_count": int(resp.get("followers_count") or 0),
            "follows_count": int(resp.get("follows_count") or 0),
            "media_count": int(resp.get("media_count") or 0),
            "category": tier.title(),
            "account_tier": tier,
            "page_id": "",
            "page_name": "",
            "access_token": access_token,
            "connection_source": "instagram_login",
        }],
    }


def seed_default_channel_slots(social_account):
    """Ensure every connected channel has Buffer-style recurring weekday queue slots (09:30 & 18:30)."""
    if not social_account or social_account.schedule_slots.exists():
        return []
    default_times = [dt_time(9, 30), dt_time(18, 30)]
    created = []
    for day in range(5):  # Monday - Friday
        for slot_time in default_times:
            slot, _ = ChannelScheduleSlot.objects.get_or_create(
                social_account=social_account,
                day_of_week=day,
                time_slot=slot_time,
                defaults={"is_active": True},
            )
            created.append(slot)
    return created


def sync_connected_account(account_id, org=None):
    """
    Re-sync real follower count, media count, biography, and profile picture from Meta Graph API.
    """
    qs = SocialAccount.objects.filter(id=account_id)
    if org is not None:
        qs = qs.filter(organization=org)
    account = qs.get()
    from .demo_service import is_demo_account
    if is_demo_account(account):
        # Demo accounts have no Meta token: "sync" just refreshes the timestamp.
        account.last_synced_at = timezone.now()
        account.save(update_fields=["last_synced_at"])
        return account
    if account.publishing_mode == "notification" or account.platform not in ("instagram", "facebook"):
        account.last_synced_at = timezone.now()
        account.save()
        return account

    decrypted_token = account.get_access_token()

    if not decrypted_token or decrypted_token.startswith("EAAB..."):
        raise ValueError("No valid Meta access token found for this account. Please reconnect.")

    if account.platform == "instagram":
        data = None
        if account.connection_source in ("meta_oauth", "instagram_login"):
            base_url = f"https://graph.instagram.com/{GRAPH_API_VERSION}/me" if account.connection_source == "instagram_login" else f"{GRAPH_API_BASE}/{account.account_id}"
            params = {
                "fields": "id,username,name,biography,followers_count,follows_count,media_count,profile_picture_url",
                "access_token": decrypted_token,
            }
            resp = requests.get(base_url, params=params, timeout=10)
            parsed = resp.json()
            if "error" not in parsed:
                data = parsed
            elif parsed["error"].get("code") == 190:
                account.status = "expired"
                account.save(update_fields=["status"])
                raise ValueError(parsed["error"].get("message") or "Meta OAuth token expired.")

        if data is None:
            clean_handle = (account.username or "").lstrip("@")
            data = lookup_instagram_profile_live(clean_handle, org=account.organization)

        if data:
            if data.get("username"):
                account.username = f"@{data['username'].lstrip('@')}"
            if data.get("name"):
                account.display_name = data["name"]
            if data.get("profile_picture_url"):
                account.profile_picture_url = data["profile_picture_url"]
            if "followers_count" in data:
                account.followers_count = int(data.get("followers_count") or 0)
            if "follows_count" in data:
                account.follows_count = int(data.get("follows_count") or 0)
            if "media_count" in data:
                account.media_count = int(data.get("media_count") or 0)
            if "biography" in data:
                account.biography = data.get("biography") or ""

    elif account.platform == "facebook":
        url = f"{GRAPH_API_BASE}/{account.account_id}"
        params = {
            "fields": "id,name,category,fan_count,followers_count,picture.type(large){url}",
            "access_token": decrypted_token,
        }
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()
        if "error" in data:
            if data["error"].get("code") == 190:
                account.status = "expired"
                account.save(update_fields=["status"])
            raise ValueError(data["error"].get("message") or "Failed to sync Facebook Page.")
        if data.get("name"):
            account.display_name = data["name"]
            account.username = data["name"]
        if data.get("category"):
            account.category = data["category"]
        if data.get("picture", {}).get("data", {}).get("url"):
            account.profile_picture_url = data["picture"]["data"]["url"]
        fol = data.get("followers_count") if data.get("followers_count") is not None else data.get("fan_count")
        if fol is not None:
            account.followers_count = int(fol or 0)

    account.status = "active"
    account.is_active = True
    account.last_synced_at = timezone.now()
    account.save()
    return account


def reconcile_deleted_posts(account, limit=50):
    """
    Posts SocialSync published but you later deleted on Instagram/Facebook: stop listing them as Sent.
    Checks each published post id on Meta; 'does not exist' -> status 'cancelled' (Deleted on Instagram/Facebook).
    Returns how many were found deleted.
    """
    from apps.content.models import PostTarget
    if account.platform not in ("instagram", "facebook") or str(account.account_id).startswith("demo_"):
        return 0
    token = account.get_access_token()
    if not token:
        return 0
    removed = 0
    targets = (PostTarget.objects.filter(account=account, status="published")
               .exclude(external_post_id="").order_by("-published_at")[:limit])
    for t in targets:
        try:
            resp = requests.get(f"{graph_base(account)}/{t.external_post_id}",
                                params={"fields": "id,permalink", "access_token": token}, timeout=10).json()
        except (requests.RequestException, ValueError):
            continue
        err = resp.get("error") if isinstance(resp, dict) else None
        if not err:
            # Repair links saved in the old (wrong) format, e.g. instagram.com/p/<media id>/.
            real = resp.get("permalink") if isinstance(resp, dict) else ""
            if real and real != t.permalink:
                t.permalink = real
                t.save(update_fields=["permalink", "updated_at"])
            continue
        msg = str(err.get("message") or "").lower()
        if err.get("code") == 100 and ("does not exist" in msg or err.get("error_subcode") == 33 or "unsupported get" in msg):
            where = "Instagram" if account.platform == "instagram" else "Facebook"
            t.status = "cancelled"
            t.error_message = f"Deleted on {where}"
            t.save(update_fields=["status", "error_message", "updated_at"])
            removed += 1
    return removed
