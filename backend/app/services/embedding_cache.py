"""
Embedding cache — Supabase-backed.

Why this file exists:
- Cohere's free tier is 1,000 calls/month. That is the strategic ceiling on
  this app's product viability (~22-33 questions/day).
- The most common source of Cohere calls is _search_faiss, which embeds the
  rewritten query on every request. Many queries are repeats (same user
  rephrasing, eval re-runs, demo runs).
- This module caches the embedding by (query, jurisdiction, input_type, model).
  A cache hit skips the Cohere call entirely.

Design principles:
1. **Cache failures NEVER break the app.** Every function returns a safe default
   (None or no-op) on any error. If Supabase is down, the cache is a no-op and
   Cohere is called as before.
2. **The cache key includes the embedding model version.** If Cohere ships a new
   model, old cache entries miss instead of returning wrong vectors.
3. **The service-role key is used.** RLS does not apply — the backend needs
   write access to the cache table regardless of user context. Never expose
   this key to the frontend.
"""

import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from app import config

# Lazy import — supabase is optional. If it's missing or fails to init, the
# cache simply disables and the app keeps working.
try:
    from supabase import create_client, Client as SupabaseClient
    _SUPABASE_AVAILABLE = True
except ImportError:
    _SUPABASE_AVAILABLE = False
    SupabaseClient = None  # type: ignore

_CLIENT: Optional[SupabaseClient] = None
_CLIENT_INIT_FAILED: bool = False


def _get_client() -> Optional[SupabaseClient]:
    """Lazy-init the Supabase client. Returns None if credentials are missing
    or if the client already failed to init once (avoid retrying on every call)."""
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
    """Deterministic SHA-256 hash of the query + jurisdiction + input_type
    + embedding model. The model version is in the key so that a model upgrade
    invalidates old entries automatically."""
    payload = f"{query}|{jurisdiction}|{input_type}|{config.EMBEDDING_MODEL}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def get(query: str, jurisdiction: str, input_type: str) -> Optional[List[float]]:
    """Look up a cached embedding. Returns None on miss or any error.
    Never raises."""
    client = _get_client()
    if client is None:
        return None
    key = _make_cache_key(query, jurisdiction, input_type)
    try:
        response = client.table("embedding_cache").select("embedding").eq("cache_key", key).limit(1).execute()
        if response.data and len(response.data) > 0:
            print(f"[cache] hit for key={key[:12]}...")
            return response.data[0]["embedding"]
        print(f"[cache] miss for key={key[:12]}...")
        return None
    except Exception as e:
        print(f"[cache] lookup failed (non-fatal): {e}")
        return None


def set(query: str, jurisdiction: str, input_type: str, embedding: List[float]) -> None:
    """Write a fresh embedding to the cache. Silently ignores failures.
    Never raises."""
    client = _get_client()
    if client is None:
        return
    key = _make_cache_key(query, jurisdiction, input_type)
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
    """Delete cache entries older than max_age_days. Returns count deleted.
    Intended to be called manually or via a cron job. Never raises."""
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