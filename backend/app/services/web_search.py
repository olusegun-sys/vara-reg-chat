import json
import httpx
import re
from typing import List, Dict, Any
from urllib.parse import urlparse
from tavily import TavilyClient
from app import config


BLOCKED_DOMAINS = [
    # Social / user-generated content
    "facebook.com", "twitter.com", "x.com", "reddit.com", "quora.com",
    "tiktok.com", "instagram.com", "pinterest.com", "linkedin.com",
    # Self-publishing platforms
    "medium.com", "substack.com", "blogspot.com", "wordpress.com",
    # Video / audio platforms
    "youtube.com", "vimeo.com", "podcasts.apple.com", "spotify.com",
    # Marketing / SEO blog farms
    "thekopinotes.com", "cobo.com", "statebay.com",
    # Secondary crypto press
    "cryptonews.com", "cryptopotato.com", "cointelegraph.com", "coindesk.com",
    # Wikipedia
    "wikipedia.org",
]

EXTRA_STOPWORDS = {
    "exact", "exactly", "specific", "specifically", "certain", "certainly",
    "precise", "precisely", "actually", "really", "just", "only",
    "compliance", "regulatory", "regulation", "regulations",
}


def _is_blocked(url: str) -> bool:
    if not url:
        return True
    url_lower = url.lower()
    return any(domain in url_lower for domain in BLOCKED_DOMAINS)


def _is_trusted(url: str) -> bool:
    return bool(url) and not _is_blocked(url)


def _get_tier(url: str) -> str:
    if not url:
        return "general"
    primary = ["eur-lex", "fca.org.uk", "sec.gov", "gov.uk", "mas.gov.sg", "finma.ch", "cbn.gov.ng", "vara.ae"]
    press = ["reuters.com", "ft.com", "bloomberg.com"]
    if any(d in url.lower() for d in primary):
        return "primary"
    if any(d in url.lower() for d in press):
        return "press"
    return "general"


# === CHANGED 2026-12-14: clean title fallback ===
def _clean_title(raw_title: str, url: str) -> str:
    """If Tavily/Serper returned a URL-shaped title (or an empty one), derive a
    readable display title from the URL path. Prevents the Sources drawer from
    showing 'https://www.fca.org.uk/publication/consultation/cp40.pdf' as the
    document name.
    """
    title = (raw_title or "").strip()
    if title and not title.startswith("http"):
        return title
    if not url:
        return "Web Source"
    try:
        path = urlparse(url).path or ""
    except Exception:
        return "Web Source"
    leaf = path.split("/")[-1]
    leaf = leaf.replace(".pdf", "").replace(".html", "").replace(".htm", "")
    leaf = leaf.replace("-", " ").replace("_", " ").strip()
    if not leaf:
        return "Web Source"
    # Title-case each word but keep short all-caps acronyms (FCA, SEC, MAS, FINMA)
    words = leaf.split()
    formatted = " ".join(w.upper() if len(w) <= 4 and w.isalpha() else w.title() for w in words)
    return formatted or "Web Source"
# === END CHANGED ===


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
        if len(w) > 2
        and w.lower() not in stopwords
        and w.lower() not in EXTRA_STOPWORDS
    }
    if not question_words:
        return True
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
                print(f"[web_search] Skipping blocked Tavily result: {url}")
                continue

            content = res.get("content", "").strip()
            if len(content) < 50:
                print(f"[web_search] Skipping empty Tavily result: {url}")
                continue

            # === CHANGED 2026-12-14: use _clean_title fallback ===
            title = _clean_title(res.get("title"), url)
            # === END CHANGED ===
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
                print(f"[web_search] Skipping blocked Serper result: {link}")
                continue

            snippet = res.get("snippet", "").strip()
            if len(snippet) < 50:
                print(f"[web_search] Skipping empty Serper result: {link}")
                continue

            # === CHANGED 2026-12-14: use _clean_title fallback ===
            title = _clean_title(res.get("title"), link)
            # === END CHANGED ===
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

    # Tier-based pre-ranking
    primary = [r for r in merged if r["authority_tier"] == "primary"]
    press = [r for r in merged if r["authority_tier"] == "press"]
    general = [r for r in merged if r["authority_tier"] == "general"]

    ranked = primary + press
    if len(ranked) >= 2:
        final = ranked[:max_results]
        print(f"[web_search] Returning {len(final)} results (primary={len(primary)}, press={len(press)}, general_used=0).")
    else:
        final = (ranked + general)[:max_results]
        general_used = len(final) - len(ranked)
        print(f"[web_search] Returning {len(final)} results (primary={len(primary)}, press={len(press)}, general_used={general_used}).")
    return final