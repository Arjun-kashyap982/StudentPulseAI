"""Shared helpers for external API integrations (TTL caching in SQLite/PostgreSQL)."""

import json
from datetime import datetime, timedelta, timezone

from ..db import get_db


def _now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_cached(cache_key):
    """Return cached payload dict/list if unexpired, else None."""
    try:
        row = get_db().execute(
            "SELECT payload_json, expires_at FROM api_cache WHERE cache_key=?",
            (cache_key[:180],),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] <= _now_iso():
            return None
        return json.loads(row["payload_json"])
    except Exception:
        return None


def set_cached(cache_key, payload, source="", ttl_seconds=3600):
    """Store JSON payload in api_cache with UTC expiry timestamp."""
    try:
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=max(60, int(ttl_seconds)))
        ).replace(microsecond=0).isoformat()
        raw = json.dumps(payload, ensure_ascii=True)
        if len(raw) > 500_000:
            return
        db = get_db()
        db.execute(
            "INSERT INTO api_cache(cache_key, payload_json, source, expires_at) "
            "VALUES (?, ?, ?, ?) "
            "ON CONFLICT(cache_key) DO UPDATE SET payload_json=excluded.payload_json, "
            "source=excluded.source, expires_at=excluded.expires_at",
            (cache_key[:180], raw, str(source)[:60], expires_at),
        )
        db.commit()
    except Exception:
        pass
