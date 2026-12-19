import os
from pathlib import Path
from datetime import timedelta
from urllib.parse import urlparse, unquote
import dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file
dotenv.load_dotenv(BASE_DIR / '.env', override=True)

def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in ('1', 'true', 'yes', 'on')


# Off unless .env says DEBUG=True: a missing setting must never mean a debug server
# (fixed SECRET_KEY, allow-all hosts) on the internet.
DEBUG = _env_bool('DEBUG', False)
SECRET_KEY = os.getenv('SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError('SECRET_KEY must be set in backend/.env when DEBUG=False.')
    SECRET_KEY = 'django-insecure-local-dev-only-key'
ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', '*' if DEBUG else 'localhost,127.0.0.1').split(',') if h.strip()]
# Where the web app is served (used in password-reset / invite emails)
FRONTEND_URL = os.getenv('FRONTEND_URL', '').rstrip('/')
FERNET_KEY = os.getenv('FERNET_KEY', '')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',

    # Local SocialSync apps
    'apps.accounts.apps.AccountsConfig',
    'apps.social_accounts.apps.SocialAccountsConfig',
    'apps.content.apps.ContentConfig',
    'apps.scheduling.apps.SchedulingConfig',
    'apps.analytics.apps.AnalyticsConfig',
    'apps.ai_assistant.apps.AiAssistantConfig',
    'apps.comments.apps.CommentsConfig',
    'apps.automation.apps.AutomationConfig',
    'apps.reports.apps.ReportsConfig',
    'apps.notifications.apps.NotificationsConfig',
    'apps.ai_images.apps.AiImagesConfig',
    'apps.factory.apps.FactoryConfig',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'apps.accounts.middleware.AccountScopeResetMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

# Public self sign-up is off: the workspace admin creates every user.
ALLOW_PUBLIC_SIGNUP = os.getenv('ALLOW_PUBLIC_SIGNUP', 'False').lower() in ('1', 'true', 'yes')

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# PostgreSQL Database Configuration
DATABASE_URL = os.getenv('DATABASE_URL', '').strip()
if DATABASE_URL:
    _parsed_db = urlparse(DATABASE_URL)
    DB_NAME = _parsed_db.path.lstrip('/') or os.getenv('DB_NAME', 'socialsync_db')
    DB_USER = unquote(_parsed_db.username or os.getenv('DB_USER', 'postgres'))
    DB_PASSWORD = unquote(_parsed_db.password or os.getenv('DB_PASSWORD', ''))
    DB_HOST = _parsed_db.hostname or os.getenv('DB_HOST', 'localhost')
    DB_PORT = str(_parsed_db.port or os.getenv('DB_PORT', '5432'))
else:
    DB_NAME = os.getenv('DB_NAME', 'socialsync_db')
    DB_USER = os.getenv('DB_USER', 'postgres')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = os.getenv('DB_PORT', '5432')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': DB_NAME,
        'USER': DB_USER,
        'PASSWORD': DB_PASSWORD,
        'HOST': DB_HOST,
        'PORT': DB_PORT,
        'CONN_MAX_AGE': int(os.getenv('DB_CONN_MAX_AGE', 60)),
        'CONN_HEALTH_CHECKS': True,  # reconnect cleanly after a PostgreSQL restart
    }
}

# Local fallback: set USE_SQLITE=True in backend/.env to run without PostgreSQL
if _env_bool('USE_SQLITE', False):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = []

import sys as _sys
_RUNNING_TESTS = len(_sys.argv) > 1 and _sys.argv[1] == 'test'
if not DEBUG and not _RUNNING_TESTS and not FERNET_KEY:
    raise RuntimeError('FERNET_KEY must be set in backend/.env when DEBUG=False (it encrypts stored tokens).')

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_STORAGE_BACKEND = os.getenv('MEDIA_STORAGE_BACKEND', 'local').strip().lower()
MEDIA_MAX_IMAGE_BYTES = int(os.getenv('MEDIA_MAX_IMAGE_BYTES', 15 * 1024 * 1024))
MEDIA_MAX_VIDEO_BYTES = int(os.getenv('MEDIA_MAX_VIDEO_BYTES', 100 * 1024 * 1024))

if not _RUNNING_TESTS and MEDIA_STORAGE_BACKEND == 's3' and os.getenv('AWS_STORAGE_BUCKET_NAME'):
    AWS_ACCESS_KEY_ID = os.getenv('AWS_ACCESS_KEY_ID', '')
    AWS_SECRET_ACCESS_KEY = os.getenv('AWS_SECRET_ACCESS_KEY', '')
    AWS_STORAGE_BUCKET_NAME = os.getenv('AWS_STORAGE_BUCKET_NAME', '')
    AWS_S3_REGION_NAME = os.getenv('AWS_S3_REGION_NAME', 'us-east-1')
    AWS_S3_ENDPOINT_URL = os.getenv('AWS_S3_ENDPOINT_URL', '') or None
    AWS_DEFAULT_ACL = os.getenv('AWS_DEFAULT_ACL', '').strip() or None
    AWS_QUERYSTRING_AUTH = os.getenv('AWS_QUERYSTRING_AUTH', 'False').lower() in ('1', 'true', 'yes')
    STORAGES = {
        'default': {'BACKEND': 'storages.backends.s3.S3Storage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    }
elif MEDIA_STORAGE_BACKEND == 'cloudinary' and (os.getenv('CLOUDINARY_URL') or os.getenv('CLOUDINARY_CLOUD_NAME')):
    CLOUDINARY_STORAGE = {
        'CLOUD_NAME': os.getenv('CLOUDINARY_CLOUD_NAME', ''),
        'API_KEY': os.getenv('CLOUDINARY_API_KEY', ''),
        'API_SECRET': os.getenv('CLOUDINARY_API_SECRET', ''),
    }
    STORAGES = {
        'default': {'BACKEND': 'cloudinary_storage.storage.MediaCloudinaryStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    }
else:
    MEDIA_STORAGE_BACKEND = 'local'
    STORAGES = {
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    }

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Django REST Framework Settings
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'apps.accounts.authentication.ScopedJWTAuthentication',
        'apps.accounts.authentication.ScopedSessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'DEFAULT_THROTTLE_CLASSES': ('rest_framework.throttling.ScopedRateThrottle',),
    # Login / signup / password reset: limits password guessing
    'DEFAULT_THROTTLE_RATES': {'auth': os.getenv('AUTH_THROTTLE_RATE', '20/min')},
    'PAGE_SIZE': 20,
    # Let views read ?format=pdf|xlsx themselves (report exports)
    'URL_FORMAT_OVERRIDE': None,
}

# SimpleJWT Settings
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(hours=int(os.getenv('JWT_ACCESS_HOURS', 12))),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=30),
    'ROTATE_REFRESH_TOKENS': False,
    'BLACKLIST_AFTER_ROTATION': False,
    'AUTH_HEADER_TYPES': ('Bearer',),
}

# CORS Settings (the web app normally calls the API on the same origin, so this only matters for split hosting)
# Never allow every origin together with credentials; list dev origins in CORS_ALLOWED_ORIGINS.
CORS_ALLOW_ALL_ORIGINS = DEBUG and _env_bool('CORS_ALLOW_ALL_ORIGINS', False)
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = [o.strip() for o in os.getenv(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:5173,https://localhost:5173,http://127.0.0.1:5173',
).split(',') if o.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.getenv(
    'CSRF_TRUSTED_ORIGINS',
    'http://localhost:5173,https://localhost:5173,http://127.0.0.1:5173,https://127.0.0.1:5173',
).split(',') if o.strip()]
if FRONTEND_URL and FRONTEND_URL not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(FRONTEND_URL)

# Built React app (frontend/dist) served by Django in production: one server for app + API
FRONTEND_DIST_DIR = Path(os.getenv('FRONTEND_DIST_DIR', BASE_DIR.parent / 'frontend' / 'dist'))
# Serve uploaded media from Django when no web server / cloud storage does it (local storage in production)
SERVE_MEDIA = _env_bool('SERVE_MEDIA', True)
if FRONTEND_DIST_DIR.is_dir():
    WHITENOISE_ROOT = FRONTEND_DIST_DIR  # /assets/*, /logo.png ... with long-lived cache headers

# Security headers when running for real (DEBUG=False)
if not DEBUG:
    SESSION_COOKIE_SECURE = os.getenv('SECURE_COOKIES', 'True') == 'True'
    CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'False') == 'True'
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    SECURE_HSTS_SECONDS = int(os.getenv('SECURE_HSTS_SECONDS', 0))

# Email (password reset + team invites). Default prints emails in the backend console.
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.console.EmailBackend'
                          if not os.getenv('EMAIL_HOST') else 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 587))
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'SocialSync <no-reply@socialsync.local>')
PASSWORD_RESET_TIMEOUT = 3 * 24 * 3600

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'plain': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'plain'}},
    'root': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')},
    'loggers': {
        'django.server': {'level': 'WARNING' if not DEBUG else 'INFO'},
        # HTTP client request lines include full URLs, and some providers (Pixabay)
        # take the API key as a query parameter.
        'urllib3': {'level': 'WARNING'},
        'httpx': {'level': 'WARNING'},
        'httpx2': {'level': 'WARNING'},
    },
}

# Paid platform AI keys (.env) are limited to these workspaces (IDs or slugs); empty = first workspace only.
PLATFORM_AI_KEYS_ORG_IDS = os.getenv('PLATFORM_AI_KEYS_ORG_IDS', '')
FACTORY_MAX_CONCURRENT_RENDERS = int(os.getenv('FACTORY_MAX_CONCURRENT_RENDERS', '2') or 2)

# Shared cache. Locks and dedup keys (webhook dedup, post previews, AI throttles) only
# work across processes and workers with a shared cache: set CACHE_REDIS_URL (e.g. the
# same Redis Celery uses) in production. Without it each process has its own memory cache.
CACHE_REDIS_URL = os.getenv('CACHE_REDIS_URL', '').strip()
if CACHE_REDIS_URL and not _RUNNING_TESTS:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': CACHE_REDIS_URL,
            'KEY_PREFIX': 'socialsync',
            'TIMEOUT': 300,
        }
    }
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'socialsync'}}

# Celery Configuration
CELERY_BROKER_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
CELERY_ACCEPT_CONTENT = ['json']
CELERY_TASK_SERIALIZER = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE = 'UTC'
CELERY_TASK_ALWAYS_EAGER = _env_bool('CELERY_ALWAYS_EAGER', True)
# Without a Celery worker, run the periodic jobs (publish due posts, sync comments...) inside the web server.
LOCAL_SCHEDULER_ENABLED = _env_bool('LOCAL_SCHEDULER', False) or (
    os.getenv('LOCAL_SCHEDULER', 'auto').strip().lower() == 'auto' and CELERY_TASK_ALWAYS_EAGER
)

# Google Gemini API Settings
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')

# Meta Graph API Settings
META_APP_ID = os.getenv('META_APP_ID', '')
META_APP_SECRET = os.getenv('META_APP_SECRET', '')
# Facebook Login for Business: Configuration IDs from Meta dashboard -> Facebook Login for Business -> Configurations
META_CONFIG_ID = os.getenv('META_CONFIG_ID', '')
META_INSTAGRAM_CONFIG_ID = os.getenv('META_INSTAGRAM_CONFIG_ID', '')
# Instagram API -> API setup with Unified login -> configuration ID ("Instagram Login Compatible")
META_INSTAGRAM_LOGIN_CONFIG_ID = os.getenv('META_INSTAGRAM_LOGIN_CONFIG_ID', '')
META_REDIRECT_URI = os.getenv('META_REDIRECT_URI', 'http://localhost:5173/social-accounts')
META_PUBLIC_MEDIA_BASE_URL = os.getenv('META_PUBLIC_MEDIA_BASE_URL', '')
META_WEBHOOK_VERIFY_TOKEN = os.getenv('META_WEBHOOK_VERIFY_TOKEN', '')
if not META_WEBHOOK_VERIFY_TOKEN:
    # No token in .env: derive a stable one from SECRET_KEY (SocialSync registers it with Meta itself)
    import hashlib as _hashlib
    META_WEBHOOK_VERIFY_TOKEN = 'ss_' + _hashlib.sha256(f'webhook:{SECRET_KEY}'.encode()).hexdigest()[:24]
# Public https address of this backend (e.g. an ngrok/cloudflared tunnel) - used for webhooks + link tracking
PUBLIC_BASE_URL = os.getenv('PUBLIC_BASE_URL', '').rstrip('/')
# Demo Mode: on automatically when META_APP_ID/SECRET are empty. Set DEMO_MODE=False to disable.
DEMO_MODE = os.getenv('DEMO_MODE', 'True')
# Built-in AI fallback when GEMINI_API_KEY is empty (disabled while running the unit test suite)
if not _RUNNING_TESTS and not DEBUG and not PUBLIC_BASE_URL:
    for _candidate_url in (FRONTEND_URL, META_REDIRECT_URI):
        _parsed = urlparse((_candidate_url or '').strip())
        _host = (_parsed.hostname or '').lower()
        if _parsed.scheme == 'https' and _host and _host not in ('localhost', '127.0.0.1', '::1'):
            PUBLIC_BASE_URL = f"{_parsed.scheme}://{_parsed.netloc}"
            break
AI_LOCAL_FALLBACK = (not _RUNNING_TESTS) and _env_bool('AI_LOCAL_FALLBACK', True)
if _RUNNING_TESTS:
    REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'] = {'auth': '100000/min'}
    DEMO_MODE = 'False'
AUTOMATION_ACCOUNT_MAX_ACTIONS_PER_HOUR = int(os.getenv('AUTOMATION_ACCOUNT_MAX_ACTIONS_PER_HOUR', 50))

# Optional: Instagram Login with Instagram API (uses https://www.instagram.com/oauth/authorize)
INSTAGRAM_APP_ID = os.getenv('INSTAGRAM_APP_ID', '')
INSTAGRAM_APP_SECRET = os.getenv('INSTAGRAM_APP_SECRET', '')

# Google Photos Picker API (RAW footage & photos selection)
GOOGLE_PHOTOS_CLIENT_ID = os.getenv('GOOGLE_PHOTOS_CLIENT_ID', '')
GOOGLE_PHOTOS_CLIENT_SECRET = os.getenv('GOOGLE_PHOTOS_CLIENT_SECRET', '')
GOOGLE_PHOTOS_REDIRECT_URI = os.getenv('GOOGLE_PHOTOS_REDIRECT_URI', '')

# Pro AI Video Generation Providers (Hugging Face text-to-video + Pexels stock HD B-roll)
HF_TOKEN = os.getenv('HF_TOKEN', '')
PEXELS_API_KEY = os.getenv('PEXELS_API_KEY', '')

CELERY_BEAT_SCHEDULE = {
    'process-due-scheduled-jobs': {
        'task': 'apps.scheduling.tasks.process_due_scheduled_jobs_task',
        'schedule': 60.0,
    },
    'sync-social-insights': {
        'task': 'apps.analytics.tasks.sync_all_insights_task',
        'schedule': 3600.0,
    },
    'dm-flow-comments': {
        'task': 'apps.automation.tasks.poll_dm_flow_comments_task',
        'schedule': 30.0,
    },
    'sync-social-comments': {
        'task': 'apps.comments.tasks.sync_all_comments_task',
        'schedule': 300.0,
    },
    'sync-audience-activity': {
        'task': 'apps.analytics.tasks.sync_audience_activity_task',
        'schedule': 21600.0,
    },
    'ai-image-autopost': {
        'task': 'apps.ai_images.tasks.run_due_autopilots_task',
        'schedule': 300.0,
    },
    'token-refresh-check': {
        'task': 'apps.social_accounts.tasks.check_and_refresh_tokens_task',
        'schedule': 21600.0,
    },
}
