"""
Embedding cache — Supabase-backed.

=== CHANGED 2026-12-10: dual cache key (raw + rewritten) ===
The cache is now keyed on BOTH the rewritten query AND the raw question.
On lookup, we try both keys. If the raw-question key hits, we skip Cohere
even if the rewriter produced a different rewrite this run. This turns
the "2 misses" in the 2026-12-10 harness into 0 misses.

Design principles (unchanged):
1. Cache failures never break the app. Every function returns a safe
   default (None or no-op) on any error.
2. The cache key includes the embedding model version.
3. The service-role key is used.
"""

import hashlib
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from app import config

try:
    from supabase import create_client, Client as SupabaseClient
    _SUPABASE_AVAILABLE = True
except ImportError:
    _SUPABASE_AVAILABLE = False
    SupabaseClient = None  # type: ignore

_CLIENT: Optional[SupabaseClient] = None
_CLIENT_INIT_FAILED: bool = False


def _get_client() -> Optional[SupabaseClient]:
    global _CLIENT, _CLIENT_INIT_FAILED
    if _CLIENT is not None:
        return _CLIENT
    if _CLIENT_INIT_FAILED:
        return None
    if not _SUPABASE_AVAILABLE:
        print("[cache] supabase-py not installed — cache disabled.")
        _CLIENT_INIT_FAILED = True
        return None
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_ROLE_KEY:
        print("[cache] Supabase credentials missing — cache disabled.")
        _CLIENT_INIT_FAILED = True
        return None
    try:
        _CLIENT = create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_ROLE_KEY)
        print("[cache] Supabase client initialized.")
        return _CLIENT
    except Exception as e:
        print(f"[cache] Supabase client init failed: {e} — cache disabled.")
        _CLIENT_INIT_FAILED = True
        return None


def _make_cache_key(query: str, jurisdiction: str, input_type: str) -> str:
    payload = f"{query}|{jurisdiction}|{input_type}|{config.EMBEDDING_MODEL}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get(query: str, jurisdiction: str, input_type: str, raw_question: Optional[str] = None) -> Optional[List[float]]:
    """=== CHANGED 2026-12-10: dual-key lookup (rewritten + raw) ===
    Tries the rewritten-query key first, then the raw-question key.
    Returns None on miss or any error. Never raises."""
    client = _get_client()
    if client is None:
        return None

    keys_to_try = [_make_cache_key(query, jurisdiction, input_type)]
    if raw_question and raw_question != query:
        keys_to_try.append(_make_cache_key(raw_question, jurisdiction, input_type))

    for key in keys_to_try:
        try:
            response = client.table("embedding_cache").select("embedding").eq("cache_key", key).limit(1).execute()
            if response.data and len(response.data) > 0:
                print(f"[cache] hit for key={key[:12]}...")
                return response.data[0]["embedding"]
        except Exception as e:
            print(f"[cache] lookup failed (non-fatal): {e}")
            return None

    print(f"[cache] miss for key={keys_to_try[0][:12]}...")
    return None


def set(query: str, jurisdiction: str, input_type: str, embedding: List[float], raw_question: Optional[str] = None) -> None:
    """=== CHANGED 2026-12-10: dual-key write (rewritten + raw) ===
    Writes both keys. Silently ignores failures. Never raises."""
    client = _get_client()
    if client is None:
        return

    keys_to_write = [_make_cache_key(query, jurisdiction, input_type)]
    if raw_question and raw_question != query:
        keys_to_write.append(_make_cache_key(raw_question, jurisdiction, input_type))

    for key in keys_to_write:
        try:
            client.table("embedding_cache").upsert({
                "cache_key": key,
                "embedding": embedding,
                "model_version": config.EMBEDDING_MODEL,
            }).execute()
            print(f"[cache] stored key={key[:12]}...")
        except Exception as e:
            print(f"[cache] write failed (non-fatal): {e}")


def cleanup_old_entries(max_age_days: int) -> int:
    client = _get_client()
    if client is None:
        return 0
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()
        response = client.table("embedding_cache").delete().lt("created_at", cutoff).execute()
        deleted = len(response.data) if response.data else 0
        print(f"[cache] cleaned up {deleted} entries older than {max_age_days} days.")
        return deleted
    except Exception as e:
        print(f"[cache] cleanup failed: {e}")
        return 0