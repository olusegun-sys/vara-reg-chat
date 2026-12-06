import json
import httpx
import re
from typing import List, Dict, Any
from tavily import TavilyClient
from app import config


def _is_trusted(url: str) -> bool:
    """
    Accept ALL non-empty URLs, and tier them.
    """
    return bool(url)


def _get_tier(url: str) -> str:
    """Classify the source as primary, press, or general."""
    if not url:
        return "general"
    primary = ["eur-lex", "fca.org.uk", "sec.gov", "gov.uk", "mas.gov.sg", "finma.ch", "cbn.gov.ng", "vara.ae"]
    press = ["reuters.com", "ft.com", "bloomberg.com"]
    if any(d in url.lower() for d in primary):
        return "primary"
    if any(d in url.lower() for d in press):
        return "press"
    return "general"


# NEW 2026-12-03: relevance filter. The web search was returning noise results
# (e.g., a Wikipedia page about a Chilean science prize, matched because the
# question contained "exact"). The noise poisoned the model's context and it
# refused. This filter requires at least 2 question keywords to appear in the
# result's title + content. If fewer, the result is dropped.
def _is_relevant(question: str, title: str, content: str) -> bool:
    stopwords = {
        "what", "is", "are", "the", "for", "a", "an", "of", "to", "in", "on",
        "by", "with", "how", "does", "do", "can", "could", "should", "would",
        "was", "were", "be", "been", "being", "have", "has", "had", "having",
        "about", "under", "over", "into", "via", "per", "which", "who", "whom",
        "whose", "where", "when", "why", "than", "then", "there", "their", "they",
    }
    question_words = {
        w.lower() for w in re.findall(r'\w+', question)
        if len(w) > 2 and w.lower() not in stopwords
    }
    if not question_words:
        return True  # no keywords to check against, don't filter
    result_text = (title + " " + content).lower()
    matches = sum(1 for w in question_words if w in result_text)
    return matches >= 2


def _search_tavily(query: str) -> List[Dict[str, Any]]:
    if not config.TAVILY_API_KEY:
        return []
    try:
        client = TavilyClient(api_key=config.TAVILY_API_KEY)
        response = client.search(query=query, search_depth=config.WEB_SEARCH_DEPTH, max_results=5)

        results = []
        for i, res in enumerate(response.get("results", [])):
            url = res.get("url", "")
            if not _is_trusted(url):
                continue

            content = res.get("content", "").strip()
            if len(content) < 50:
                print(f"[web_search] Skipping empty Tavily result: {url}")
                continue

            # NEW 2026-12-03: relevance filter. See _is_relevant comment.
            title = res.get("title", "Web Source")
            if not _is_relevant(query, title, content):
                print(f"[web_search] Skipping irrelevant Tavily result: {url}")
                continue

            tier = _get_tier(url)
            results.append({
                "text": f"Source URL: {url}\n\n{content}",
                "page": i + 1,
                "section": tier,
                "document": title,
                "source_url": url,
                "authority_tier": tier,
                "distance": 0.0,
                "grounding": "strong",
            })
        return results
    except Exception as e:
        print(f"[web_search] Tavily failed: {e}")
        return []


def _search_serper(query: str) -> List[Dict[str, Any]]:
    if not config.SERPER_API_KEY:
        return []
    try:
        url = "https://google.serper.dev/search"
        payload = json.dumps({"q": query, "num": 5})
        headers = {
            "X-API-KEY": config.SERPER_API_KEY,
            "Content-Type": "application/json",
        }
        response = httpx.post(url, headers=headers, data=payload, timeout=15.0)
        response.raise_for_status()
        data = response.json()

        results = []
        for i, res in enumerate(data.get("organic", [])):
            link = res.get("link", "")
            if not _is_trusted(link):
                continue

            snippet = res.get("snippet", "").strip()
            if len(snippet) < 50:
                print(f"[web_search] Skipping empty Serper result: {link}")
                continue

            title = res.get("title", "Web Source")
            # NEW 2026-12-03: relevance filter. See _is_relevant comment.
            if not _is_relevant(query, title, snippet):
                print(f"[web_search] Skipping irrelevant Serper result: {link}")
                continue

            tier = _get_tier(link)
            results.append({
                "text": f"Source URL: {link}\n\n{title}\n{snippet}",
                "page": i + 1,
                "section": tier,
                "document": title,
                "source_url": link,
                "authority_tier": tier,
                "distance": 0.0,
                "grounding": "strong",
            })
        return results
    except Exception as e:
        print(f"[web_search] Serper failed: {e}")
        return []


def search_web(query: str, max_results: int = 3) -> List[Dict[str, Any]]:
    """
    Try Tavily first. If it returns fewer than 2 results, ALSO try Serper and merge.
    """
    print(f"[web_search] Searching for: {query}")

    tavily_results = _search_tavily(query)
    print(f"[web_search] Tavily found {len(tavily_results)} results.")

    serper_results = []
    if len(tavily_results) < 2:
        print("[web_search] Tavily found fewer than 2 results. Falling back to Serper...")
        serper_results = _search_serper(query)
        print(f"[web_search] Serper found {len(serper_results)} results.")

    seen_urls = set()
    merged = []
    for r in tavily_results + serper_results:
        url = r.get("source_url", "")
        if url and url not in seen_urls:
            seen_urls.add(url)
            merged.append(r)

    if not merged:
        print("[web_search] No usable results found.")
        return []

    print(f"[web_search] Returning {min(len(merged), max_results)} merged results.")
    return merged[:max_results]