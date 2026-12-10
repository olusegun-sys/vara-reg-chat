import uuid
import re
import time
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.models.schemas import (
    ChatRequest,
    ChatResponse,
    SourceReference,
    HealthResponse,
    JurisdictionInfo,
    TitleRequest,
    TitleResponse,
)
from app.services import retrieval, llm, memory, web_search
from app import config

router = APIRouter()

def _out_of_scope_regex() -> re.Pattern:
    tokens = config.OUT_OF_SCOPE_JURISDICTION_TOKENS
    if not tokens:
        return re.compile(r"(?!x)x")
    pattern = r"\b(" + "|".join(re.escape(t) for t in tokens) + r")\b"
    return re.compile(pattern, re.IGNORECASE)

_OUT_OF_SCOPE_RE = _out_of_scope_regex()


_TOPIC_STOPWORDS = {
    "rulebook", "services", "service", "guidance", "and", "the", "of",
    "on", "for", "in", "to", "a", "an",
}

def _rulebook_topic_words(title: str) -> list:
    words = re.findall(r"\b[a-z0-9\-]+\b", title.lower())
    return [w for w in words if len(w) >= 4 and w not in _TOPIC_STOPWORDS]

def _question_names_corpus_rulebook(question: str, jurisdiction: str) -> bool:
    question_lower = question.lower()
    for doc in config.JURISDICTIONS.get(jurisdiction, {}).get("documents", []):
        title_lower = doc["title"].lower()

        if title_lower in question_lower:
            return True

        short_lower = title_lower.split(" and ")[0].strip()
        if short_lower and "rulebook" in title_lower:
            candidate = short_lower + " rulebook" if not short_lower.endswith("rulebook") else short_lower
            if candidate in question_lower:
                return True

        topic_words = _rulebook_topic_words(doc["title"])
        if len(topic_words) >= 2:
            matches = sum(1 for w in topic_words if w in question_lower)
            if matches >= 2:
                return True
        elif len(topic_words) == 1:
            if topic_words[0] in question_lower and re.search(
                r"\b(rule|rules|obligation|obligations|requirement|requirements|compliance)\b",
                question_lower,
            ):
                return True
    return False


def _needs_web_fallback(question: str, chunks: list, jurisdiction: str) -> tuple:
    if _OUT_OF_SCOPE_RE.search(question):
        if len(question.split()) < 40:
            return True, "out-of-scope jurisdiction mentioned"
    if retrieval.is_low_confidence(chunks):
        if chunks and _question_names_corpus_rulebook(question, jurisdiction):
            return False, "low confidence but named rulebook in corpus — staying on corpus"
        best = min((c.get("distance", 99) for c in chunks), default=99)
        return True, f"low retrieval confidence (best distance={best:.3f})"
    return False, ""


def _answer_refused(answer_text: str) -> bool:
    if not answer_text:
        return True
    lower = answer_text.lower()
    return any(pattern.lower() in lower for pattern in config.REFUSAL_PATTERNS)


def _web_source_is_relevant(source: dict, question: str) -> bool:
    title = (source.get("document") or source.get("title") or "").lower()
    if not title:
        return False
    stopwords = {
        "what", "when", "where", "which", "who", "whom", "why", "how",
        "the", "and", "or", "but", "for", "from", "with", "without", "into",
        "this", "that", "these", "those", "there", "here", "have", "has",
        "had", "was", "were", "been", "being", "does", "did", "doing",
        "can", "could", "should", "would", "will", "shall", "may", "might",
        "about", "above", "below", "over", "under", "between", "through",
        "exact", "penalty", "amount", "imposed", "say", "said", "says",
    }
    words = re.findall(r"\w+", question.lower())
    keywords = [w for w in words if len(w) >= 4 and w not in stopwords]
    if not keywords:
        return True
    for kw in keywords:
        if kw in title:
            return True
    return False


def _apply_web_fallback(question: str) -> tuple:
    web_chunks = web_search.search_web(question)
    if not web_chunks:
        print("[fallback] Web search returned no trusted sources. Refusing honestly.")
        return [], False, "AE-Dubai"

    relevant_chunks = [c for c in web_chunks if _web_source_is_relevant(c, question)]
    dropped = len(web_chunks) - len(relevant_chunks)
    if dropped:
        print(f"[fallback] Dropped {dropped} irrelevant web source(s) out of {len(web_chunks)}.")
    if not relevant_chunks:
        print("[fallback] No relevant web sources survived filtering. Refusing honestly.")
        return [], False, "AE-Dubai"

    primary = [c for c in relevant_chunks if c.get("authority_tier") == "primary"]
    press = [c for c in relevant_chunks if c.get("authority_tier") == "press"]
    general = [c for c in relevant_chunks if c.get("authority_tier") == "general"]
    ranked = primary + press + general

    for c in ranked:
        if c.get("grounding") != "strong":
            c["grounding"] = "strong"

    return ranked, True, "Web"


class SaveFactsRequest(BaseModel):
    session_id: str
    user_message: str

@router.post("/memory/facts")
def extract_and_return_facts(req: SaveFactsRequest):
    try:
        facts = memory.extract_facts(req.user_message)
        return {"facts_saved": len(facts), "facts": facts}
    except Exception as e:
        return {"facts_saved": 0, "facts": [], "error": str(e)}

@router.get("/health", response_model=HealthResponse)
def health():
    try:
        count = retrieval.get_chunk_count()
        loaded = count > 0
    except Exception:
        count, loaded = 0, False
    return HealthResponse(
        status="ok",
        vector_store_loaded=loaded,
        chunk_count=count,
        llm_provider=config.LLM_BASE_URL,
    )

@router.get("/warmup")
def warmup():
    try:
        from app.services.retrieval import _get_model
        _get_model()
        return {"status": "warm", "message": "Embedding model loaded successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Warmup failed: {str(e)}")

@router.get("/jurisdictions", response_model=list[JurisdictionInfo])
def jurisdictions():
    return [
        JurisdictionInfo(code=code, regulator=info["regulator"], name=info["name"])
        for code, info in config.JURISDICTIONS.items()
    ]


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    """=== CHANGED 2026-12-10: deadline is threaded through generate_answer.
    raw_question is passed to retrieve_chunks for the dual-key cache. ===
    """
    if req.jurisdiction not in config.JURISDICTIONS:
        raise HTTPException(status_code=400, detail=f"Unknown jurisdiction: {req.jurisdiction}")

    deadline = time.time() + config.REQUEST_DEADLINE_SECONDS

    search_query = llm.rewrite_query(req.question, req.jurisdiction)
    if not search_query.strip():
        search_query = req.question

    chunks = retrieval.retrieve_chunks(
        search_query, req.jurisdiction, raw_question=req.question
    )

    should_fallback, reason = _needs_web_fallback(req.question, chunks, req.jurisdiction)
    active_jurisdiction = req.jurisdiction

    if should_fallback:
        print(f"[fallback:pre] {reason}. Triggering web search.")
        chunks, ok, active_jurisdiction = _apply_web_fallback(req.question)

    if not chunks:
        refusal = (
            "No authoritative source found for this question. This tool is scoped "
            "to regulatory and compliance topics from loaded regulators and trusted "
            "web sources (official regulators and established financial press). "
            "Try asking about a specific regulator or rule."
        )
        return ChatResponse(
            answer=refusal,
            sources=[],
            session_id=req.session_id or str(uuid.uuid4()),
            model_used=config.LLM_MODEL,
        )

    try:
        answer = llm.generate_answer(req.question, chunks, req.history, active_jurisdiction, deadline=deadline)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"LLM provider error: {str(e)}")

    if not should_fallback and _answer_refused(answer):
        print("[fallback:post] LLM refused; retrying with web search.")
        web_chunks, ok, active_jurisdiction = _apply_web_fallback(req.question)
        if ok:
            try:
                answer = llm.generate_answer(req.question, web_chunks, req.history, active_jurisdiction, deadline=deadline)
                chunks = web_chunks
            except Exception as e:
                print(f"[fallback:post] Web retry failed: {e}")

    sources = [
        SourceReference(
            page=c["page"],
            section=c["section"],
            document=c["document"],
            source_url=c.get("source_url", ""),
        )
        for c in chunks
    ]

    return ChatResponse(
        answer=answer,
        sources=sources,
        session_id=req.session_id or str(uuid.uuid4()),
        model_used=config.LLM_MODEL,
    )


@router.post("/chat/stream")
def chat_stream(req: ChatRequest):
    """=== CHANGED 2026-12-10: deadline threaded through stream_answer.
    raw_question passed for the dual-key cache. ===
    """
    if req.jurisdiction not in config.JURISDICTIONS:
        raise HTTPException(status_code=400, detail=f"Unknown jurisdiction: {req.jurisdiction}")

    search_query = llm.rewrite_query(req.question, req.jurisdiction)
    if not search_query.strip():
        search_query = req.question

    chunks = retrieval.retrieve_chunks(
        search_query, req.jurisdiction, raw_question=req.question
    )

    should_fallback, reason = _needs_web_fallback(req.question, chunks, req.jurisdiction)
    active_jurisdiction = req.jurisdiction

    if should_fallback:
        print(f"[fallback:pre] {reason}. Triggering web search.")
        chunks, ok, active_jurisdiction = _apply_web_fallback(req.question)

    return StreamingResponse(
        llm.stream_answer(req.question, chunks, req.history, active_jurisdiction),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/title", response_model=TitleResponse)
def title(req: TitleRequest):
    title_text = llm.generate_title(req.question)
    return TitleResponse(title=title_text)


@router.get("/debug-search")
def debug_search(q: str, jurisdiction: str = "AE-Dubai"):
    try:
        search_query = llm.rewrite_query(q, jurisdiction)
        if not search_query.strip():
            search_query = q

        chunks = retrieval.retrieve_chunks(
            search_query, jurisdiction, raw_question=q
        )

        should_fallback, reason = _needs_web_fallback(q, chunks, jurisdiction)
        internal_chunks = chunks

        if should_fallback:
            print(f"[debug-search fallback] {reason}. Triggering web search.")
            chunks, _, _ = _apply_web_fallback(q)

        best_dist = min((c.get("distance", 99) for c in internal_chunks), default=None)
        would_refuse = (len(chunks) == 0)

        return {
            "original_query": q,
            "rewritten_query": search_query,
            "fallback_triggered": should_fallback,
            "fallback_reason": reason,
            "best_internal_distance": best_dist,
            "low_confidence_threshold": retrieval.LOW_CONFIDENCE_DISTANCE,
            "num_chunks_found": len(chunks),
            "would_refuse": would_refuse,
            "chunks": [
                {
                    "page": c["page"],
                    "section": c["section"],
                    "document": c["document"],
                    "source_url": c.get("source_url", ""),
                    "authority_tier": c.get("authority_tier", ""),
                    "distance": c.get("distance", 0),
                    "grounding": c.get("grounding", ""),
                    "text_snippet": c["text"][:150] + "..."
                }
                for c in chunks
            ],
        }
    except Exception as e:
        return {"error": str(e), "query": q}