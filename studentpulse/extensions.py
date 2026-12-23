from flask import g, session
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


def user_or_ip_key():
    """Key authenticated rate limits by user ID to avoid campus-NAT collisions."""
    user = getattr(g, "user", None)
    if user is not None:
        return f"user:{user['id']}"
    user_id = session.get("user_id")
    if user_id:
        return f"user:{user_id}"
    return f"ip:{get_remote_address()}"


limiter = Limiter(key_func=get_remote_address, default_limits=[])
