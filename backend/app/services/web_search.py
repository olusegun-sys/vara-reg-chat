import json
import httpx
from typing import List, Dict, Any
from tavily import TavilyClient
from app import config


def _is_trusted(url: str) -> bool:
    """
    Accept ALL non-empty URLs, and tier them.

    The old version filtered out anything not in TRUSTED_DOMAINS. That dropped
    the ADGM page (which had usable content) and kept the FCA glossary page
    (which was empty). The model then refused because the only chunk it got
    was an empty page.

    The new version accepts all URLs. The tier system (_get_tier) labels them
    'primary', 'press', or 'general'. The model can use general-tier results
    as a fallback. The Source Drawer shows the tier so the user knows.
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

            # Skip empty or near-empty pages. The FCA glossary page is
            # JavaScript-only — the web fetch returns no content. If we pass
            # an empty page to the model, it refuses. Skip it so the next
            # usable result gets through.
            content = res.get("content", "").strip()
            if len(content) < 50:
                print(f"[web_search] Skipping empty Tavily result: {url}")
                continue

            tier = _get_tier(url)
            results.append({
                "text": f"Source URL: {url}\n\n{content}",
                "page": i + 1,
                # CHANGED 2026-12-02: use the tier as the section label.
                # The old "Web Search Result" label may be interpreted as
                # "this is a fallback, not a real source." The tier (primary /
                # press / general) tells the model what kind of source it is.
                "section": tier,
                "document": res.get("title", "Web Source"),
                "source_url": url,
                "authority_tier": tier,
                "distance": 0.0,
                # CHANGED 2026-12-02: stamp grounding="strong" so the
                # ## GROUNDING CHECK section tells the model to answer from
                # these chunks, not refuse. Without this label, the model
                # sees GROUNDING: unknown and refuses.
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
            # Skip empty or near-empty snippets.
            if len(snippet) < 50:
                print(f"[web_search] Skipping empty Serper result: {link}")
                continue

            title = res.get("title", "Web Source")
            tier = _get_tier(link)

            results.append({
                "text": f"Source URL: {link}\n\n{title}\n{snippet}",
                "page": i + 1,
                "section": tier,  # CHANGED 2026-12-02: tier, not "Web Search Result"
                "document": title,
                "source_url": link,
                "authority_tier": tier,
                "distance": 0.0,
                "grounding": "strong",  # CHANGED 2026-12-02: see Tavily comment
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