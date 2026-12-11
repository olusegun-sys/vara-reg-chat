"""
Answer cache — Supabase-backed.

Same shape as embedding_cache.py. Caches the full (answer, sources) pair from
a successful generation. On a repeat question (same raw text, same jurisdiction,
same last-N-messages of history, same model, same corpus_version), the cached
answer is returned instantly with zero LLM calls.

Design principles (unchanged from embedding_cache.py):
1. Cache failures NEVER break the app. Every function returns a safe default
   (None or no-op) on any error.
2. The cache key includes LLM_MODEL and CORPUS_VERSION. A model change or a
   corpus re-ingest auto-invalidates old entries.
3. The service-role key is used. Never expose it to the frontend.
"""

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional, List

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
        print("[answer_cache] supabase-py not installed — cache disabled.")
        _CLIENT_INIT_FAILED = True
        return None
    if not config.SUPABASE_URL or not config.SUPABASE_SERVICE_ROLE_KEY:
        print("[answer_cache] Supabase credentials missing — cache disabled.")
        _CLIENT_INIT_FAILED = True
        return None
    try:
        _CLIENT = create_client(config.SUPABASE_URL, config.SUPABASE_SERVICE_ROLE_KEY)
        print("[answer_cache] Supabase client initialized.")
        return _CLIENT
    except Exception as e:
        print(f"[answer_cache] Supabase client init failed: {e} — cache disabled.")
        _CLIENT_INIT_FAILED = True
        return None


def make_key(
    raw_question: str,
    jurisdiction: str,
    history: Optional[List[dict]] = None,
) -> str:
    """Stable cache key for (question, jurisdiction, history-slice, model, corpus).
    History is truncated to the last ANSWER_CACHE_HISTORY_WINDOW messages,
    serialized as role+content[:200], so tiny follow-up variations don't
    create different keys unnecessarily."""
    history_sig = ""
    if history:
        window = config.ANSWER_CACHE_HISTORY_WINDOW
        tail = history[-window:] if window > 0 else []
        parts = []
        for m in tail:
            role = m.get("role", "")
            content = (m.get("content") or "")[:200]
            parts.append(f"{role}:{content}")
        history_sig = "|".join(parts)
    payload = (
        f"{raw_question}"
        f"|{jurisdiction}"
        f"|{history_sig}"
        f"|{config.LLM_MODEL}"
        f"|{config.CORPUS_VERSION}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get(cache_key: str) -> Optional[dict]:
    """Return {"answer": str, "sources": list} on hit, None on miss or any error."""
    client = _get_client()
    if client is None:
        return None
    try:
        response = (
            client.table("answer_cache")
            .select("answer,sources")
            .eq("cache_key", cache_key)
            .limit(1)
            .execute()
        )
        if response.data and len(response.data) > 0:
            row = response.data[0]
            print(f"[answer_cache] hit for key={cache_key[:12]}...")
            return {"answer": row["answer"], "sources": row.get("sources") or []}
        print(f"[answer_cache] miss for key={cache_key[:12]}...")
        return None
    except Exception as e:
        print(f"[answer_cache] lookup failed (non-fatal): {e}")
        return None


def set(cache_key: str, answer: str, sources: list) -> None:
    """Write to the cache. Silently ignores failures. Never raises."""
    client = _get_client()
    if client is None:
        return
    try:
        client.table("answer_cache").upsert({
            "cache_key": cache_key,
            "answer": answer,
            "sources": sources,
            "model_version": config.LLM_MODEL,
            "corpus_version": config.CORPUS_VERSION,
        }).execute()
        print(f"[answer_cache] stored key={cache_key[:12]}...")
    except Exception as e:
        print(f"[answer_cache] write failed (non-fatal): {e}")


def cleanup_old_entries(max_age_days: int) -> int:
    """Delete entries older than max_age_days. Returns count deleted. Never raises."""
    client = _get_client()
    if client is None:
        return 0
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max_age_days)).isoformat()
        response = client.table("answer_cache").delete().lt("created_at", cutoff).execute()
        deleted = len(response.data) if response.data else 0
        print(f"[answer_cache] cleaned up {deleted} entries older than {max_age_days} days.")
        return deleted
    except Exception as e:
        print(f"[answer_cache] cleanup failed: {e}")
        return 0


def cleanup_stale_corpus_versions(current_version: str) -> int:
    """Delete entries whose corpus_version differs from current_version.
    Call this whenever CORPUS_VERSION is bumped. Returns count deleted."""
    client = _get_client()
    if client is None:
        return 0
    try:
        response = client.table("answer_cache").delete().neq("corpus_version", current_version).execute()
        deleted = len(response.data) if response.data else 0
        print(f"[answer_cache] cleaned up {deleted} stale-corpus entries (current={current_version}).")
        return deleted
    except Exception as e:
        print(f"[answer_cache] cleanup_stale failed: {e}")
        return 0
