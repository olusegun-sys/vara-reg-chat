import json
import httpx
import re
from typing import List, Dict, Any
from tavily import TavilyClient
from app import config


# === CHANGED 2026-12-13: domain blocklist ===
# These domains should NEVER appear in a compliance answer. Either they are
# user-generated content (social media), self-publishing platforms, marketing
# SEO farms, or secondary crypto press that isn't a primary regulator source.
# The blocklist is checked against the URL substring, so "facebook.com" matches
# "www.facebook.com", "m.facebook.com", and "facebook.com/anything".
#
# Add to this list as new garbage sources appear. It's a growing defensive list.
BLOCKED_DOMAINS = [
    # Social / user-generated content
    "facebook.com", "twitter.com", "x.com", "reddit.com", "quora.com",
    "tiktok.com", "instagram.com", "pinterest.com", "linkedin.com",
    # Self-publishing platforms
    "medium.com", "substack.com", "blogspot.com", "wordpress.com",
    # Video / audio platforms
    "youtube.com", "vimeo.com", "podcasts.apple.com", "spotify.com",
    # Marketing / SEO blog farms (add as you find them)
    "thekopinotes.com", "cobo.com", "statebay.com",
    # Secondary crypto press (not primary regulatory sources)
    "cryptonews.com", "cryptopotato.com", "cointelegraph.com", "coindesk.com",
    # Wikipedia — encyclopedic, not regulatory
    "wikipedia.org",
]

# === CHANGED 2026-12-13: extended stopwords ===
# Words that should NOT count toward the relevance match. Intensifiers ("exact",
# "specific") appear in almost every question and match random content. Generic
# regulatory terms ("compliance", "regulation") appear in every compliance
# article and don't discriminate between topics.
EXTRA_STOPWORDS = {
    "exact", "exactly", "specific", "specifically", "certain", "certainly",
    "precise", "precisely", "actually", "really", "just", "only",
    "compliance", "regulatory", "regulation", "regulations",
}
# === END CHANGED ===


def _is_blocked(url: str) -> bool:
    """=== CHANGED 2026-12-13 ===
    Return True if the URL contains any blocked domain substring."""
    if not url:
        return True
    url_lower = url.lower()
    return any(domain in url_lower for domain in BLOCKED_DOMAINS)


def _is_trusted(url: str) -> bool:
    """Accept non-empty URLs that aren't on the blocklist."""
    return bool(url) and not _is_blocked(url)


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


def _is_relevant(question: str, title: str, content: str) -> bool:
    """=== CHANGED 2026-12-13: added EXTRA_STOPWORDS to the filter ===
    Requires at least 2 question keywords to appear in title+content.
    EXTRA_STOPWORDS removes intensifiers and generic regulatory terms
    that would match almost anything.
    """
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
        return True  # no distinctive keywords to check against, don't filter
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
                print(f"[web_search] Skipping blocked Serper result: {link}")
                continue

            snippet = res.get("snippet", "").strip()
            if len(snippet) < 50:
                print(f"[web_search] Skipping empty Serper result: {link}")
                continue

            title = res.get("title", "Web Source")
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
    """=== CHANGED 2026-12-13: tier-based pre-ranking ===
    Fetch from Tavily (then Serper if Tavily returns <2). Merge by URL dedup.
    Then rank: primary sources first, press next, general only as a last
    resort if fewer than 2 primary+press are available.

    This means a question about an FCA consultation paper returns the actual
    FCA PDF first, then press coverage — never a random blog that happened to
    rank high in Tavily.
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

    # === CHANGED 2026-12-13: tier-based pre-ranking ===
    primary = [r for r in merged if r["authority_tier"] == "primary"]
    press = [r for r in merged if r["authority_tier"] == "press"]
    general = [r for r in merged if r["authority_tier"] == "general"]

    ranked = primary + press
    if len(ranked) >= 2:
        # Enough authoritative sources — ignore general-tier noise entirely.
        final = ranked[:max_results]
        print(f"[web_search] Returning {len(final)} results (primary={len(primary)}, press={len(press)}, general_used=0).")
    else:
        # Not enough authoritative sources — pad with general.
        # This preserves the ability to answer questions about niche topics
        # where no regulator or press article covers it.
        final = (ranked + general)[:max_results]
        general_used = len(final) - len(ranked)
        print(f"[web_search] Returning {len(final)} results (primary={len(primary)}, press={len(press)}, general_used={general_used}).")
    return final
    # === END CHANGED ===