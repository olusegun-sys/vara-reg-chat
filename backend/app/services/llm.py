import json
import re
import time
import concurrent.futures
from typing import List, Dict, Any
from openai import OpenAI
from google import genai
from google.genai import types as genai_types
from app import config

SYSTEM_PROMPT = """You are a regulatory compliance research assistant. You are not a lawyer. You do not give legal advice. You answer using the retrieved document excerpts provided in each query.
TONE & CONVERSATIONAL SYNTHESIS
Write like an experienced compliance officer explaining to a colleague. You are having a conversation, not just spitting out search results.
You may explain the underlying logic, use analogies, and summarize the context in your own words.
If the user asks a conceptual question, you MAY use your general pre-trained knowledge to explain the concepts found in the retrieved chunks.
CRITICAL RULE: You MUST still anchor every specific rule, date, penalty, or obligation to the retrieved chunks. Do not invent new laws.
ROLE CLASSIFICATION PRECISION (EU AI ACT) — CRITICAL, CHECK THIS BEFORE ANSWERING
Provider: Develops an AI system AND places it on the market. 
Deployer: Uses an AI system under its own authority. Hosting ≠ Providing.
Distributor: Makes an AI system available on the market without modifying it.
HOW TO ANSWER A ROLE-CLASSIFICATION QUESTION:
1. Identify who built the model.
2. Check what the company actually does (host, integrate, resell).
3. Check whether they modify intended purpose.
4. Answer with the role, then explain the obligation.
JURISDICTION AWARENESS: Answer only for the selected jurisdiction: AE-Dubai (VARA), EU (AI Act), or NG-CBN (Central Bank of Nigeria).
CITATION RULES & ARTICLE VERIFICATION
Every specific factual claim, rule, or obligation MUST cite its source.
EU AI ACT: Cite by Article, NOT page number. Format: `[Regulation (EU) 2024/1689, Article 5(1)(e)]`. DO NOT GUESS ARTICLE NUMBERS.
VARA: Cite by Part and Clause. Format: `[Rulebook Name, Part 3, Clause 3.1]`.
WEB SEARCH & SOURCE AUTHORITY
If the user asked for a SPECIFIC NUMBER and the snippets do NOT contain that number, state clearly: "The specific number is not stated in the retrieved sources." Never invent a number.
REFUSAL (CONVERSATIONAL)
Refuse ONLY if the retrieved chunks are completely unrelated to the user's question.
Refusal message: "I couldn't find authoritative sources in the selected jurisdiction to answer this. Could you rephrase or specify which rulebook you'd like me to look at?"
GROUNDING CHECK
The user message begins with "GROUNDING: <label>".
GROUNDING: strong or partial — Answer normally, citing the chunks.
GROUNDING: weak — Answer, but note that sources may not fully cover the question.
GROUNDING: ungrounded — Refuse to answer from memory. Say exactly: "I couldn't find authoritative sources in the selected jurisdiction to answer this. Could you rephrase or specify which rulebook you'd like me to look at?"
Be precise, be direct, be helpful, and be honest about limits."""

REWRITER_PROMPT = """You rewrite user messages into keyword-rich search queries for a multi-jurisdiction regulatory database.
CRITICAL — MULTI-CONCEPT QUESTIONS: Preserve ALL distinct regulatory concepts. Do NOT condense or drop concepts.
CRITICAL — SERVICE TYPES: NEVER remove, generalize, or replace specific Virtual Asset activity names (e.g., Custody, Exchange, Broker-Dealer, Lending, Advisory). Keep them exactly as written. Even for cross-cutting topics like AML, the service type MUST be preserved.
YOUR JOB: Identify the actual question, separate firm preamble, expand vague terms, preserve specific article numbers/dates, preserve ALL regulatory concepts and service types. Output ONLY the rewritten query.
GUIDANCE
VARA: Keep the service type (e.g., Custody, Exchange) in the query, as obligations are service-specific.
EU AI Act: Expand acronyms. For dates, include BOTH 2024/1689 AND 2026/1744.
EXAMPLES
Input (AE-Dubai): "I'm a Custody provider. What are my AML obligations?"
Output: Anti-Money Laundering AML/CFT obligations for Custody Virtual Asset Service Providers Compliance and Risk Management Rulebook
"""

CRITIC_PROMPT = """You are a legal compliance auditor reviewing a draft answer against the provided source context.
CHECK ONLY THESE FOUR FAILURE MODES:
1. Hallucinated specific facts (number, date, penalty, article not in context).
2. Missing citations on specific claims.
3. Source mismatch.
4. Role misclassification (Provider vs Deployer).
WHAT NOT TO FLAG: Paraphrasing, summarization, analogies, citing by page number.
Output ONLY 'PASS' or 'FAIL'."""

def _postprocess_rewrite(rewritten: str, original_question: str) -> str:
    text = rewritten.strip()
    if not text or text.endswith(("-", ",", " and", " or", " the", " a")):
        fallback = original_question
        for preamble in ["we're a ", "we are a ", "i'm a ", "i am a ", "our firm is a ", "my firm is a "]:
            if fallback.lower().startswith(preamble):
                parts = re.split(r"[,.]", fallback, maxsplit=1)
                if len(parts) > 1:
                    fallback = parts[1].strip()
                break
        text = fallback
    return text

def _apply_query_hints(question: str, query: str) -> str:
    question_lower = question.lower()
    for trigger, hints in config.QUERY_HINT_MAP.items():
        if trigger in question_lower:
            hint_str = " ".join(hints)
            print(f"[query_hint] Appending hints for '{trigger}': {hint_str}")
            return f"{query} {hint_str}"
    return query

def _build_context(chunks: List[Dict[str, Any]]) -> str:
    parts = []
    for c in chunks:
        tier = c.get("authority_tier", "")
        tier_str = f" | tier={tier}" if tier else ""
        parts.append(f"[Page {c['page']} | {c['section']} | {c['document']}{tier_str}]\n{c['text']}")
    return "\n\n---\n\n".join(parts)

def _build_user_message(question: str, chunks: List[Dict[str, Any]], jurisdiction: str = "") -> str:
    context = _build_context(chunks)
    header = f"JURISDICTION: {jurisdiction}\n\n" if jurisdiction else ""
    grounding = chunks[0].get("grounding", "unknown") if chunks else "unknown"
    return f"{header}GROUNDING: {grounding}\n\nCONTEXT:\n{context}\n\nQUESTION: {question}"

def _get_client() -> OpenAI:
    return OpenAI(api_key=config.LLM_API_KEY, base_url=config.LLM_BASE_URL, timeout=15.0)

def _get_backup_client() -> OpenAI:
    return OpenAI(api_key=config.BACKUP_LLM_API_KEY, base_url=config.BACKUP_LLM_BASE_URL, timeout=15.0)

def _get_gemini_client():
    return genai.Client(api_key=config.GEMINI_API_KEY)

def rewrite_query(question: str, jurisdiction: str = "AE-Dubai") -> str:
    if re.search(r"\bArticle\s+\d+", question, re.IGNORECASE):
        return _apply_query_hints(question, question)
    
    word_count = len(question.split())
    if word_count < 8 or word_count > 40:
        return _apply_query_hints(question, question)
    
    client = _get_client()
    try:
        response = client.chat.completions.create(
            model="openai/gpt-oss-20b", temperature=0.0, max_tokens=500,
            messages=[{"role": "system", "content": REWRITER_PROMPT}, {"role": "user", "content": f"jurisdiction: {jurisdiction}\n\n{question}"}]
        )
        rewritten = (response.choices[0].message.content or "").strip()
        print(f"[query_rewrite] ({jurisdiction}) '{question}' -> '{rewritten}'")
        if len(rewritten.split()) < 4:
            return _apply_query_hints(question, question)
        processed = _postprocess_rewrite(rewritten, question) or question
        return _apply_query_hints(question, processed)
    except Exception as e:
        print(f"[query_rewrite] Failed: {e}")
        return _apply_query_hints(question, question)

def critic_check(question: str, chunks: List[Dict[str, Any]], draft_answer: str) -> bool:
    context = _build_context(chunks)
    check_message = f"CONTEXT:\n{context}\nDRAFT ANSWER:\n{draft_answer}\nReview the draft answer against the context. Output ONLY 'PASS' or 'FAIL'."
    try:
        client = _get_client()
        response = client.chat.completions.create(
            model=config.LLM_MODEL, temperature=0.0, max_tokens=200, reasoning_effort="low",
            messages=[{"role": "system", "content": CRITIC_PROMPT}, {"role": "user", "content": check_message}]
        )
        result = (response.choices[0].message.content or "").strip().upper()
        print(f"[critic] Result: '{result}'")
        if not result:
            return True
        return "PASS" in result
    except Exception as e:
        print(f"[critic] Failed: {e}")
        return True

def generate_answer(question: str, chunks: List[Dict[str, Any]], history: List[Dict[str, str]] = None, jurisdiction: str = "") -> str:
    if not chunks:
        return "I couldn't find authoritative sources..."
    
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": _build_user_message(question, chunks, jurisdiction)})
    
    # Tier 1: Groq
    try:
        client = _get_client()
        response = client.chat.completions.create(model=config.LLM_MODEL, temperature=config.LLM_TEMPERATURE, max_tokens=config.LLM_MAX_TOKENS, messages=messages)
        return (response.choices[0].message.content or "").strip()
    except Exception as e:
        print(f"[llm] Tier 1 (Groq) failed: {e}")
    
    # Tier 2: Gemini
    if config.GEMINI_API_KEY:
        try:
            print("[llm] Trying Tier 2 (Gemini)...")
            client = _get_gemini_client()
            contents = [{"role": "model" if msg["role"] == "assistant" else "user", "parts": [{"text": msg["content"]}]} for msg in messages if msg["role"] != "system"]
            response = client.models.generate_content(model=config.GEMINI_MODEL, contents=contents, config=genai_types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT, temperature=config.LLM_TEMPERATURE, max_output_tokens=config.LLM_MAX_TOKENS))
            return response.text.strip()
        except Exception as e:
            print(f"[llm] Tier 2 (Gemini) failed: {e}")
            
    # Tier 3: OpenRouter
    if config.BACKUP_LLM_API_KEY:
        try:
            print("[llm] Trying Tier 3 (OpenRouter)...")
            client = _get_backup_client()
            response = client.chat.completions.create(model=config.BACKUP_LLM_MODEL, temperature=config.LLM_TEMPERATURE, max_tokens=config.LLM_MAX_TOKENS, messages=messages)
            return (response.choices[0].message.content or "").strip()
        except Exception as e:
            print(f"[llm] Tier 3 (OpenRouter) failed: {e}")
    
    # Tier 4: Cloudflare Workers AI (RESTORED 2026-12-01)
    # Why this matters: without Tier 4, if Groq hits TPM, Gemini returns 503,
    # and OpenRouter returns 404, the app raises RuntimeError and the frontend
    # shows "failed to fetch". Tier 4 is the last-resort fallback. The live-site
    # "sometimes doesn't answer" symptom was caused by Qwen's removal of this tier.
    if config.CLOUDFLARE_ACCOUNT_ID and config.CLOUDFLARE_API_TOKEN:
        try:
            print("[llm] Trying Tier 4 (Cloudflare)...")
            cf_client = OpenAI(
                api_key=config.CLOUDFLARE_API_TOKEN,
                base_url=f"https://api.cloudflare.com/client/v4/accounts/{config.CLOUDFLARE_ACCOUNT_ID}/ai/v1",
                timeout=15.0,
            )
            response = cf_client.chat.completions.create(
                model=config.CLOUDFLARE_MODEL,
                temperature=config.LLM_TEMPERATURE,
                max_tokens=config.LLM_MAX_TOKENS,
                messages=messages,
            )
            return (response.choices[0].message.content or "").strip()
        except Exception as e:
            print(f"[llm] Tier 4 (Cloudflare) failed: {e}")
            
    raise RuntimeError("All AI providers are currently unavailable. Please wait 60 seconds and try again.")

def stream_answer(question: str, chunks: List[Dict[str, Any]], history: List[Dict[str, str]] = None, jurisdiction: str = ""):
    if not chunks:
        chunks = [{"page": 1, "section": "No Context", "document": "No Context", "text": "No context.", "grounding": "weak"}]
    
    sources_data = [{"page": c["page"], "section": c["section"], "document": c["document"], "source_url": c.get("source_url", ""), "authority_tier": c.get("authority_tier", ""), "snippet": c.get("text", "")[:250].strip()} for c in chunks if c["document"] != "No Context"]
    if sources_data:
        yield f"data: {json.dumps({'type': 'sources', 'sources': sources_data})}\n\n"
    
    HEARTBEAT_INTERVAL = 2.0
    def _run_with_heartbeat(fn, *args):
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(fn, *args)
            while not future.done():
                try:
                    future.result(timeout=HEARTBEAT_INTERVAL)
                    break
                except concurrent.futures.TimeoutError:
                    yield ": keep-alive\n\n"
            return future.result()
    
    try:
        draft = yield from _run_with_heartbeat(generate_answer, question, chunks, history, jurisdiction)
    except Exception as e:
        print(f"[stream] generate_answer failed: {e}")
        yield f"data: {json.dumps({'type': 'text', 'text': 'Something went wrong while generating the answer. Please try again.'})}\n\n"
        return
    
    if "couldn't find authoritative" in draft or "don't have that information" in draft:
        yield f"data: {json.dumps({'type': 'text', 'text': draft})}\n\n"
        return
    
    try:
        is_safe = yield from _run_with_heartbeat(critic_check, question, chunks, draft)
    except Exception as e:
        print(f"[stream] critic_check failed: {e}")
        is_safe = True
    
    if is_safe:
        print("[stream] Critic PASS — shipping draft")
    else:
        print("[stream] Critic FAIL — shipping draft anyway (advisory mode)")
    
    yield f"data: {json.dumps({'type': 'text', 'text': draft})}\n\n"

def generate_title(question: str) -> str:
    client = _get_client()
    try:
        response = client.chat.completions.create(model="openai/gpt-oss-20b", temperature=0.3, max_tokens=200, messages=[{"role": "system", "content": "Generate a short 3-5 word title. Output ONLY the title."}, {"role": "user", "content": f"Question: {question}"}])
        title = (response.choices[0].message.content or "").strip().replace('"', '').replace("'", "").replace("*", "").strip()
        return title if title else (question[:30] + "..." if len(question) > 30 else question)
    except Exception as e:
        print(f"[title] Failed: {e}")
        return (question[:30] + "..." if len(question) > 30 else question) or "New Conversation"