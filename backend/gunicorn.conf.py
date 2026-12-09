import os

# Instagram/Facebook Reel and video container polling can take 1-3+ minutes.
# Gunicorn's default 30s timeout kills the worker mid-poll.
timeout = int(os.getenv('GUNICORN_TIMEOUT', '300'))
graceful_timeout = int(os.getenv('GUNICORN_GRACEFUL_TIMEOUT', '300'))
