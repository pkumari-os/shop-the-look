from slowapi import Limiter
from slowapi.util import get_remote_address

# No default_limits — rate limits are applied explicitly on AI endpoints only.
# /health and /generated/* are never rate-limited.
limiter = Limiter(key_func=get_remote_address)
