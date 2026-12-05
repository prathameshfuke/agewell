"""Shared cache for paid AI calls, in Postgres (public.ai_cache, migration 20261208000000).

Never raises: if the cache is unreachable the caller just makes the real call.
"""
import hashlib
import json
import logging
import random
from datetime import datetime, timedelta, timezone

from services.settings_service import get_supabase_client

logger = logging.getLogger(__name__)


def key(kind, parts):
    digest = hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return f'{kind}:{digest}'


def get(kind, parts):
    try:
        now = datetime.now(timezone.utc).isoformat()
        rows = get_supabase_client().table('ai_cache').select('value') \
            .eq('key', key(kind, parts)).gt('expires_at', now).limit(1).execute().data
        return rows[0]['value'] if rows else None
    except Exception as exc:
        logger.warning('ai_cache get failed: %s', type(exc).__name__)
        return None


def put(kind, parts, value, ttl_seconds):
    try:
        now = datetime.now(timezone.utc)
        table = get_supabase_client().table('ai_cache')
        table.upsert({'key': key(kind, parts), 'value': value,
                      'expires_at': (now + timedelta(seconds=ttl_seconds)).isoformat()}, on_conflict='key').execute()
        if random.random() < 0.02:  # ponytail: prune on ~2% of writes; a pg_cron job if the table grows large
            table.delete().lt('expires_at', now.isoformat()).execute()
    except Exception as exc:
        logger.warning('ai_cache put failed: %s', type(exc).__name__)
