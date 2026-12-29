import json
import urllib.parse
import re
import time
from typing import List, Dict, Any

import faiss
import numpy as np
import cohere
from rank_bm25 import BM25Okapi

from app import config
from app.services import embedding_cache

co = cohere.Client(api_key=config.COHERE_API_KEY)

_INDEX = None
_METADATA = None
_BM25 = None
_TOKENIZED_CORPUS = None


def _load_index_and_metadata() -> tuple:
    global _INDEX, _METADATA, _BM25, _TOKENIZED_CORPUS
    if _INDEX is not None and _METADATA is not None:
        return _INDEX, _METADATA

    try:
        _INDEX = faiss.read_index(config.FAISS_INDEX_PATH)
    except Exception as exc:
        raise RuntimeError(f"Could not load FAISS index: {exc}") from exc

    try:
        with open(config.FAISS_METADATA_PATH, "r", encoding="utf-8") as f:
            _METADATA = json.load(f)
    except Exception as exc:
        raise RuntimeError(f"Could not load metadata: {exc}") from exc

    print(f"[retrieval] Building BM25 index over {len(_METADATA)} chunks...")
    _TOKENIZED_CORPUS = [re.findall(r'\w+', m["text"].lower()) for m in _METADATA]
    _BM25 = BM25Okapi(_TOKENIZED_CORPUS)

    print(f"[retrieval] Loaded {_INDEX.ntotal} vectors + {len(_METADATA)} metadata entries into memory.")
    return _INDEX, _METADATA


_ALL_DOCUMENT_TITLES = [
    doc["title"]
    for jurisdiction in config.JURISDICTIONS.values()
    for doc in jurisdiction.get("documents", [])
]

LOW_CONFIDENCE_DISTANCE = 1.15


def _best_distance(chunks: List[Dict[str, Any]]) -> float:
    if not chunks:
        return float("inf")
    return min(c.get("distance", float("inf")) for c in chunks)


def is_low_confidence(chunks: List[Dict[str, Any]]) -> bool:
    return _best_distance(chunks) > LOW_CONFIDENCE_DISTANCE


def _contains_query_subject(chunks, raw_question, rewritten_query=None):
    if not chunks or not raw_question:
        return False

    stopwords = {
        "what", "are", "the", "for", "is", "a", "an", "and", "or", "in", "on",
        "of", "to", "with", "by", "from", "how", "does", "do", "can", "could",
        "should", "would", "will", "this", "that", "these", "those", "was",
        "were", "been", "being", "have", "has", "had", "having", "about",
        "under", "over", "into", "via", "per", "which", "who", "whom", "whose",
        "where", "when", "why", "than", "then", "there", "their", "they",
        "article", "articles", "regulation", "regulations", "regulatory",
        "require", "requires", "required", "requirement", "requirements",
        "law", "laws", "legal", "legally", "act", "acts", "section", "sections",
        "paragraph", "paragraphs", "clause", "clauses", "provision", "provisions",
        "obligation", "obligations", "eu", "ai", "eua", "ais",
    }

    article_match = re.search(r'\bArticle\s+(\d+[a-zA-Z]?)\b', raw_question, re.IGNORECASE)
    if article_match:
        target_num = article_match.group(1)
        target_section = "Article " + target_num
        target_phrase_prefix = ("article " + target_num).lower()
        # === CHANGED 2026-12-30: reverted to strict Article-N matching ===
        # The broad "article N in text[:200]" check (added 2026-12-29) caused
        # Article 99 to ground strong — chunks that merely MENTION Article 99
        # (as a cross-reference) matched the substring check. Reverted to the
        # strict prefix check: section must exactly equal "Article N", or text
        # must START WITH "article N". Article 13 still grounds via the keyword
        # branch (query hint adds "high-risk" to the rewritten query).
        for c in chunks:
            if (c.get("section") or "").strip() == target_section:
                return True
        for c in chunks:
            head = (c.get("text") or "")[:100].lower().lstrip()
            if head.startswith(target_phrase_prefix):
                return True
        # === END CHANGED ===

    for q in (raw_question, rewritten_query):
        if not q:
            continue
        for num in re.findall(r'\b\d+\b', q):
            if len(num) >= 4:
                for c in chunks:
                    if num in (c.get("text") or "").lower():
                        return True

    for q in (raw_question, rewritten_query):
        if not q:
            continue
        words = re.findall(r'\w+', q.lower())
        keywords = [w for w in words if len(w) > 3 and w not in stopwords]
        if not keywords:
            continue
        for c in chunks:
            text = (c.get("text") or "").lower()
            for kw in keywords:
                if kw in text:
                    return True
        for i in range(len(keywords) - 1):
            phrase = keywords[i] + " " + keywords[i + 1]
            for c in chunks:
                if phrase in (c.get("text") or "").lower():
                    return True

    return False


def _classify_grounding(chunks, raw_question, rewritten_query=None):
    if not chunks:
        return "weak"
    contains = _contains_query_subject(chunks, raw_question, rewritten_query)
    if not contains:
        print(f"[grounding] ungrounded — contains_query_subject=False")
        print(f"[grounding] raw_question: {raw_question!r}")
        print(f"[grounding] rewritten_query: {rewritten_query!r}")
        for i, c in enumerate(chunks[:3]):
            text_preview = (c.get("text") or "")[:200]
            print(f"[grounding] chunk[{i}] doc={c.get('document','?')} section={c.get('section','?')!r} text[:200]={text_preview!r}")
        return "ungrounded"
    best = _best_distance(chunks)
    if best <= LOW_CONFIDENCE_DISTANCE:
        return "strong"
    if best > LOW_CONFIDENCE_DISTANCE:
        return "weak"
    return "partial"


def _attach_grounding(chunks, raw_question, rewritten_query=None):
    if not chunks:
        return chunks
    label = _classify_grounding(chunks, raw_question, rewritten_query)
    for c in chunks:
        c["grounding"] = label
    return chunks


_VARA_PART_MAPPING = {
    "Exchange Services Rulebook": [
        {"start": 1, "end": 20, "section": "Part 1 (General)"},
        {"start": 21, "end": 40, "section": "Part 2 (Licensing)"},
        {"start": 41, "end": 60, "section": "Part 3 (Market Surveillance)"},
    ],
    "Custody Services Rulebook": [
        {"start": 1, "end": 15, "section": "Part 1 (General)"},
        {"start": 16, "end": 35, "section": "Part 2 (Client Assets)"},
    ],
    "Compliance and Risk Management Rulebook": [
        {"start": 1, "end": 10, "section": "Part 1 (General)"},
        {"start": 11, "end": 30, "section": "Part 2 (AML/CFT)"},
    ]
}


def _attach_source_urls(chunks, jurisdiction):
    registry = config.JURISDICTIONS.get(jurisdiction, {}).get("documents", [])
    url_by_title = {d["title"]: d.get("source_url", "") for d in registry}

    for c in chunks:
        title = c.get("document", "")
        page = c.get("page", 1)
        url = url_by_title.get(title, "")
        if title in _VARA_PART_MAPPING:
            for mapping in _VARA_PART_MAPPING[title]:
                if mapping["start"] <= page <= mapping["end"]:
                    c["section"] = mapping["section"]
                    break
        if url and url.lower().endswith('.pdf') and page > 1:
            search_phrase = c.get("text", "")[:50].replace("\n", " ").strip()
            encoded_phrase = urllib.parse.quote(search_phrase)
            url = f"{url}#page={page}&search=%22{encoded_phrase}%22"
        c["source_url"] = url
    return chunks


def _extract_keywords(text):
    stopwords = {"what", "are", "the", "for", "is", "a", "an", "and", "or", "in", "on", "of", "to", "with", "by", "from", "how", "does", "do", "can", "could", "should", "would"}
    words = re.findall(r'\b\w+\b', text.lower())
    filtered = [w for w in words if w not in stopwords and len(w) > 2]
    return " ".join(filtered)


# === CHANGED 2026-12-14: matched-snippet extraction + Source URL prefix stripping ===
def _extract_matched_snippet(text: str, question: str, max_chars: int = 300) -> str:
    """Find the sentence in `text` with the most distinctive-word overlap with
    `question`. Falls back to the first `max_chars` if no sentence stands out."""
    if not text:
        return ""
    text = re.sub(r'^Source URL:\s*\S+\s*\n+', '', text).strip()
    if not text:
        return ""
    sentences = re.split(r'(?<=[.!?])\s+', text)
    if not sentences:
        return text[:max_chars]
    stopwords = {
        "what", "is", "are", "the", "for", "a", "an", "of", "to", "in", "on",
        "by", "with", "how", "does", "do", "can", "could", "should", "would",
        "was", "were", "be", "been", "being", "have", "has", "had", "having",
        "about", "under", "over", "into", "via", "per", "which", "who", "whom",
        "whose", "where", "when", "why", "than", "then", "there", "their", "they",
    }
    q_words = {
        w.lower() for w in re.findall(r'\w+', question)
        if len(w) > 3 and w.lower() not in stopwords
    }
    if not q_words:
        return text[:max_chars]
    best_idx, best_score = 0, -1
    for i, s in enumerate(sentences):
        s_lower = s.lower()
        score = sum(1 for w in q_words if w in s_lower)
        if score > best_score:
            best_score = score
            best_idx = i
    snippet = sentences[best_idx]
    if len(snippet) > max_chars:
        snippet = snippet[:max_chars].rsplit(' ', 1)[0] + "..."
    return snippet
# === END CHANGED ===


def _search_faiss(query, jurisdiction, top_k, raw_question=None):
    index, metadata = _load_index_and_metadata()

    query_vec = None
    if config.EMBEDDING_CACHE_ENABLED:
        cached = embedding_cache.get(query, jurisdiction, "search_query", raw_question=raw_question)
        if cached is not None:
            query_vec = np.array(cached, dtype="float32").reshape(1, -1)

    if query_vec is None:
        deadline = time.time() + config.REQUEST_DEADLINE_SECONDS
        max_retries = 3
        backoff_schedule = [3, 6, 12]
        response = None
        for attempt in range(max_retries + 1):
            try:
                response = co.embed(
                    texts=[query],
                    model="embed-english-v3.0",
                    input_type="search_query",
                    request_options={"timeout_in_seconds": min(10.0, config.REQUEST_DEADLINE_SECONDS)}
                )
                break
            except Exception as e:
                if attempt < max_retries:
                    wait = backoff_schedule[attempt]
                    if time.time() + wait >= deadline:
                        print(f"[retrieval] Cohere retry deadline exceeded — raising immediately.")
                        raise RuntimeError(
                            "The embedding service is temporarily unreachable and the "
                            "request deadline was exceeded. Please try again."
                        ) from e
                    print(f"[retrieval] Cohere embed failed (attempt {attempt+1}): {e}. Retrying in {wait}s...")
                    time.sleep(wait)
                else:
                    print(f"[retrieval] Cohere embed failed after {max_retries+1} attempts. Raising.")
                    raise RuntimeError(
                        "The embedding service (Cohere) is temporarily unreachable. "
                        "Please try again in 60 seconds."
                    ) from e

        query_vec = np.array(response.embeddings, dtype="float32").reshape(1, -1)

        if config.EMBEDDING_CACHE_ENABLED:
            embedding_cache.set(query, jurisdiction, "search_query", response.embeddings[0], raw_question=raw_question)

    if query_vec.shape[1] != index.d:
        raise ValueError(f"Embedding dimension mismatch: index={index.d}, query={query_vec.shape[1]}")

    # CHANGED 2026-12-28: increased from top_k*5 to top_k*20 to survive
    # jurisdiction dilution.
    candidates = min(top_k * 20, index.ntotal)
    distances, indices = index.search(query_vec, candidates)

    chunks = []
    for dist, idx in zip(distances[0], indices[0]):
        if idx < 0 or idx >= len(metadata):
            continue
        meta = metadata[idx]
        if meta.get("jurisdiction") != jurisdiction:
            continue
        chunks.append({
            "id": int(idx),
            "text": meta["text"],
            "page": meta.get("page", 0),
            "section": meta.get("section", "General"),
            "document": meta.get("document", "Unknown"),
            "distance": float(dist),
        })
        if len(chunks) >= top_k:
            break

    return chunks


def _search_bm25(query, jurisdiction, top_k):
    _, metadata = _load_index_and_metadata()
    tokenized_query = re.findall(r'\w+', query.lower())
    scores = _BM25.get_scores(tokenized_query)
    top_indices = np.argsort(scores)[::-1]

    chunks = []
    for idx in top_indices:
        if scores[idx] == 0:
            break
        meta = metadata[idx]
        if meta.get("jurisdiction") != jurisdiction:
            continue
        chunks.append({
            "id": int(idx),
            "text": meta["text"],
            "page": meta.get("page", 0),
            "section": meta.get("section", "General"),
            "document": meta.get("document", "Unknown"),
            "distance": 1.0 / (scores[idx] + 1.0),
        })
        if len(chunks) >= top_k:
            break
    return chunks


def _reciprocal_rank_fusion(list1, list2, k=60):
    rrf_scores = {}
    chunk_map = {}
    for rank, chunk in enumerate(list1):
        idx = chunk["id"]
        chunk_map[idx] = chunk
        rrf_scores[idx] = rrf_scores.get(idx, 0) + 1.0 / (k + rank + 1)
    for rank, chunk in enumerate(list2):
        idx = chunk["id"]
        chunk_map[idx] = chunk
        rrf_scores[idx] = rrf_scores.get(idx, 0) + 1.0 / (k + rank + 1)
    sorted_indices = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)
    return [chunk_map[idx] for idx in sorted_indices]


def _fetch_named_rulebook_chunks(raw_question, jurisdiction, top_k):
    if not raw_question:
        return []
    question_lower = raw_question.lower()
    named_docs = []
    for doc_title in _ALL_DOCUMENT_TITLES:
        title_lower = doc_title.lower()
        short_lower = title_lower.split(" and ")[0].strip()
        if short_lower and "rulebook" in title_lower:
            candidate = short_lower + " rulebook" if not short_lower.endswith("rulebook") else short_lower
            if candidate in question_lower or title_lower in question_lower:
                named_docs.append(doc_title)
        elif title_lower in question_lower:
            named_docs.append(doc_title)
    if not named_docs:
        return []
    _, metadata = _load_index_and_metadata()
    chunks_per_doc = max(1, (top_k * 2) // len(named_docs))
    chunks = []
    for target_doc in named_docs:
        doc_chunks = 0
        for idx, meta in enumerate(metadata):
            if meta.get("jurisdiction") != jurisdiction:
                continue
            if meta.get("document") != target_doc:
                continue
            chunks.append({
                "id": int(idx),
                "text": meta["text"],
                "page": meta.get("page", 0),
                "section": meta.get("section", "General"),
                "document": meta.get("document", "Unknown"),
                "distance": 0.0,
            })
            doc_chunks += 1
            if doc_chunks >= chunks_per_doc:
                break
    return chunks


def retrieve_chunks(question, jurisdiction, top_k=None, raw_question=None):
    top_k = top_k or config.TOP_K_RESULTS
    index, _ = _load_index_and_metadata()
    if index.ntotal == 0:
        return []

    if raw_question is None:
        raw_question = question

    faiss_chunks = _search_faiss(question, jurisdiction, top_k, raw_question=raw_question)
    bm25_chunks = _search_bm25(question, jurisdiction, top_k)

    if faiss_chunks or bm25_chunks:
        chunks = _reciprocal_rank_fusion(faiss_chunks, bm25_chunks)
    else:
        chunks = []

    if is_low_confidence(faiss_chunks):
        best_dist = _best_distance(faiss_chunks)
        if best_dist > config.HOPELESS_DISTANCE_THRESHOLD:
            print(f"[retrieval] Skipping broader search: initial distance {best_dist:.2f} > {config.HOPELESS_DISTANCE_THRESHOLD}.")
        else:
            print(f"[retrieval] Low FAISS confidence (dist: {best_dist:.2f}). Attempting broader keyword search...")
            broader_query = _extract_keywords(question)
            if broader_query:
                broader_faiss = _search_faiss(broader_query, jurisdiction, top_k, raw_question=raw_question)
                broader_bm25 = _search_bm25(broader_query, jurisdiction, top_k)
                if broader_faiss and _best_distance(broader_faiss) < best_dist:
                    print(f"[retrieval] Broader search improved confidence (new dist: {_best_distance(broader_faiss):.2f}). Using broader results.")
                    chunks = _reciprocal_rank_fusion(broader_faiss, broader_bm25)

    named_chunks = _fetch_named_rulebook_chunks(raw_question, jurisdiction, top_k)
    if named_chunks:
        by_doc = {}
        for c in named_chunks:
            by_doc.setdefault(c.get("document", ""), []).append(c)
        existing_ids = {c["id"] for c in chunks}
        interleaved = []
        while any(by_doc.values()):
            for doc_title, doc_chunks in by_doc.items():
                if doc_chunks:
                    c = doc_chunks.pop(0)
                    if c["id"] not in existing_ids:
                        interleaved.append(c)
                        existing_ids.add(c["id"])
        chunks = interleaved + chunks
        print(f"[retrieval] Named rulebook chunks injected: {len(interleaved)} (round-robin)")

    chunks = chunks[:top_k]
    chunks = _attach_source_urls(chunks, jurisdiction)

    for c in chunks:
        c["matched_snippet"] = _extract_matched_snippet(c.get("text", ""), raw_question)

    return _attach_grounding(chunks, raw_question, rewritten_query=question)


def get_chunk_count():
    try:
        index, _ = _load_index_and_metadata()
        return index.ntotal
    except Exception:
        return 0


# Test harness. Runs with `python -m app.services.retrieval` from backend/.
if __name__ == "__main__":
    from app.services.llm import rewrite_query

    test_cases = [
        ("A — VARA staking", "What are the staking requirements for virtual asset service providers under VARA?", "AE-Dubai", "strong"),
        ("B1 — Provider/Deployer", "We are a US company hosting a third-party hiring tool for EU customers. Are we a provider or a deployer under the EU AI Act?", "EU", "strong"),
        ("B3 — High-risk dates", "When do the high-risk AI system obligations take effect?", "EU", "strong"),
        ("B2 — Article 13", "What does Article 13 of the EU AI Act require regarding instructions for use?", "EU", "strong"),
        ("Unanswerable — Article 99", "What does Article 99 of the EU AI Act require?", "EU", "ungrounded"),
        ("VARA AML", "What are my AML obligations as a Custody provider?", "AE-Dubai", "strong"),
        ("VARA analogy", "Can you explain the difference between the Company Rulebook and the Compliance Rulebook using an analogy?", "AE-Dubai", "strong"),
    ]

    print("=== Grounding test harness (full pipeline, mirrors live) ===")
    print()

    passed = 0
    failed = 0
    for label, question, jurisdiction, expected in test_cases:
        try:
            rewritten = rewrite_query(question, jurisdiction)
            print(f"[harness] {label}")
            print(f"  raw question: {question!r}")
            print(f"  rewritten:    {rewritten!r}")
            chunks = retrieve_chunks(rewritten, jurisdiction, raw_question=question)
            actual = chunks[0].get("grounding") if chunks else "NO CHUNKS"
            status = "PASS" if actual == expected else "FAIL"
            if status == "PASS":
                passed += 1
            else:
                failed += 1
            print(f"  expected: {expected}, actual: {actual}, chunks: {len(chunks)}")
            if chunks:
                print(f"  top: {chunks[0].get('document', '?')} p.{chunks[0].get('page', '?')} section={chunks[0].get('section', '?')!r}")
                print(f"  matched_snippet: {chunks[0].get('matched_snippet', '')[:120]!r}...")
            print()
        except Exception as e:
            failed += 1
            print(f"ERROR: {label}: {e}")
            print()

    print(f"=== {passed} passed, {failed} failed ===")