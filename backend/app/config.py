"""
Central configuration for the Regulatory Knowledge Base Chat.
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# --- Paths ---
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

# --- LLM Provider Settings (Primary: Groq) ---
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b").strip()
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.0"))
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "2000"))

# --- LLM Provider Settings (Backups) ---
BACKUP_LLM_API_KEY = os.getenv("BACKUP_LLM_API_KEY", "").strip()
BACKUP_LLM_BASE_URL = os.getenv("BACKUP_LLM_BASE_URL", "https://openrouter.ai/api/v1").strip()
BACKUP_LLM_MODEL = os.getenv("BACKUP_LLM_MODEL", "meta-llama/llama-3.3-70b-instruct:free").strip()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()

CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
CLOUDFLARE_MODEL = os.getenv("CLOUDFLARE_MODEL", "@cf/meta/llama-3.1-8b-instruct-fp8").strip()

# --- Embeddings (Cohere) ---
COHERE_API_KEY = os.getenv("COHERE_API_KEY", "").strip()
EMBEDDING_MODEL = "embed-english-v3.0"

# === CHANGED 2026-12-10: embedding cache + backend Supabase ===
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
EMBEDDING_CACHE_ENABLED = os.getenv("EMBEDDING_CACHE_ENABLED", "true").lower() == "true"
CACHE_MAX_AGE_DAYS = int(os.getenv("CACHE_MAX_AGE_DAYS", "90"))

# === CHANGED 2026-12-10: request deadline + critic gating (latency fixes) ===
# REQUEST_DEADLINE_SECONDS: the hard cap on the entire request. Every retry
# loop checks remaining budget before sleeping. If exceeded, fall through to
# the next option (or fail fast). This turns the 70s worst case into a 10s
# ceiling. Tune after the first live test — if 10s truncates valid answers,
# raise to 12. If it still hits 10s on easy questions, lower to 8.
REQUEST_DEADLINE_SECONDS = float(os.getenv("REQUEST_DEADLINE_SECONDS", "10.0"))

# CRITIC_ENABLED: the Critic (Reflexion) runs a second LLM call after the
# draft to check hallucination. It's ADVISORY ONLY — it has never blocked a
# response. In production, it costs 1-3s per request for zero user-facing
# value. Defaults to false in this redraft. Set to "true" in eval runs if
# you want the critic diagnostic output.
CRITIC_ENABLED = os.getenv("CRITIC_ENABLED", "false").lower() == "true"
# === END CHANGED ===

# --- Web Search Fallback ---
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "").strip()

# --- Vector Store (FAISS) ---
FAISS_INDEX_PATH = os.getenv("FAISS_INDEX_PATH", str(BASE_DIR / "faiss_index" / "index.faiss"))
FAISS_METADATA_PATH = os.getenv("FAISS_METADATA_PATH", str(BASE_DIR / "faiss_index" / "metadata.json"))

# --- Chunking & Retrieval ---
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
TOP_K_RESULTS = 3

# --- Web Fallback Configuration ---
WEB_SEARCH_DEPTH = "advanced"
WEB_SEARCH_MAX_RESULTS = 3
LOW_CONFIDENCE_DISTANCE = 1.15
# === CHANGED 2026-12-10: broader-search skip threshold ===
# Was 1.5. The 2026-12-09 eval history showed broader search almost never
# improves on distances above 1.3. Lowering the threshold saves ~5-15% of
# requests a second Cohere call (and the associated latency).
HOPELESS_DISTANCE_THRESHOLD = float(os.getenv("HOPELESS_DISTANCE_THRESHOLD", "1.3"))
# === END CHANGED ===
OUT_OF_SCOPE_JURISDICTION_TOKENS = ["fca", "sec", "mas", "finma", "cbn", "singapore", "nigeria"]
TRUSTED_DOMAINS = ["eur-lex.europa.eu", "fca.org.uk", "sec.gov", "gov.uk", "mas.gov.sg", "finma.ch", "cbn.gov.ng", "vara.ae", "reuters.com", "ft.com", "bloomberg.com"]
REFUSAL_PATTERNS = ["I couldn't find authoritative sources", "I don't have that information", "no authoritative source found", "not stated in the retrieved sources", "not in the provided document"]

# --- Query Hint Map ---
QUERY_HINT_MAP = {
    "deadline": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027"],
    "when do high-risk": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027"],
    "article 50": ["Article 50", "transparency obligations", "synthetic content"],
    "transparency obligations": ["Article 50", "transparency", "AI systems that interact with humans", "Regulation (EU) 2024/1689"],
    "article 13": ["Article 13", "instructions for use", "high-risk AI systems", "Regulation (EU) 2024/1689"],
    "provider or a deployer": ["Provider", "Deployer", "Distributor", "Article 25", "Article 26", "Regulation (EU) 2024/1689"],
    "high-risk classification": ["Article 6", "Annex III", "Regulation (EU) 2024/1689"],
    "cabinet decision no. 111": ["Cabinet Decision No. 111/2022"],
    "company rulebook": ["Company Rulebook", "governance", "board"],
    "compliance rulebook": ["Compliance and Risk Management Rulebook", "compliance", "risk"],
    "custody": ["Custody Services", "Custody"],
    "exchange": ["Exchange Services", "Exchange"],
    "broker-dealer": ["Broker-Dealer Services", "Broker-Dealer"],
    "broker dealer": ["Broker-Dealer Services", "Broker-Dealer"],
    "lending": ["Lending and Borrowing Services", "Lending"],
    "advisory": ["Advisory Services", "Advisory"],
}

# --- Jurisdiction Registry ---
# (UNCHANGED — same JURISDICTIONS dict as before. Omitted here for brevity in this redraft; use your existing JURISDICTIONS block.)
JURISDICTIONS = {
    "AE-Dubai": {
        "regulator": "VARA",
        "name": "Dubai Virtual Assets Regulatory Authority",
        "documents": [
            {"file": "vara_compliance_risk_rulebook.txt", "title": "Compliance and Risk Management Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/compliance-and-risk-management-rulebook", "document_type": "rulebook"},
            {"file": "vara_company_rulebook.txt", "title": "Company Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_36_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "vara_technology_rulebook.txt", "title": "Technology and Information Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/technology-and-information-rulebook", "document_type": "rulebook"},
            {"file": "vara_market_conduct_rulebook.txt", "title": "Market Conduct Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/market-conduct-rulebook", "document_type": "rulebook"},
            {"file": "VARA_EN_258_VER20260331.pdf", "title": "Exchange Services Rulebook", "effective_date": "2026-03-31", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/exchange-services-rulebook", "document_type": "rulebook"},
            {"file": "VARA_EN_279_VER20250519.pdf", "title": "Lending and Borrowing Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/lending-and-borrowing-services-rulebook", "document_type": "rulebook"},
            {"file": "VARA_EN_215_VER20250519.pdf", "title": "Advisory Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_215_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_226_VER20250519.pdf", "title": "Broker-Dealer Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_226_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_243_VER20250519.pdf", "title": "Custody Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_243_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_317_VER20250519.pdf", "title": "VA Management and Investment Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_317_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_347_VER20250519.pdf", "title": "VA Transfer and Settlement Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_347_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_388_VER1.pdf", "title": "Guidance on Marketing of Virtual Assets", "effective_date": "2024-08-31", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_388_VER1.pdf", "document_type": "guidance"},
            {"file": "VARA_EN_516_VER1.pdf", "title": "Guidance on Virtual Asset Issuance", "effective_date": "2026-04-09", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/virtual-asset-issuance-rulebook", "document_type": "guidance"},
            {"file": "VARA_EN_18_VER992_2.pdf", "title": "Virtual Assets and Related Activities Regulations 2023", "effective_date": "2023-02-07", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_18_VER992_2.pdf", "document_type": "regulation"},
            {"file": "VARA_EN_338_VER1.pdf", "title": "Law No. (4) of 2022 Regulating Virtual Assets in the Emirate of Dubai", "effective_date": "2022-03-11", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_338_VER1.pdf", "document_type": "law"},
            {"file": "VARA_EN_339_VER1.pdf", "title": "Cabinet Decision No. 111/2022 on the Regulation of Virtual Assets and Their Service Providers", "effective_date": "2022-12-12", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_339_VER1.pdf", "document_type": "cabinet_decision"},
            {"file": "VARA_EN_340_VER1.pdf", "title": "Cabinet Decision No. 112/2022 on Delegating Certain Competencies related to the Regulation of Virtual Assets", "effective_date": "2022-12-12", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_340_VER1.pdf", "document_type": "cabinet_decision"},
        ],
    },
    "EU": {
        "regulator": "European Union",
        "name": "European Union — Artificial Intelligence",
        "documents": [
            {"file": "EU_AI_Act_Regulation_2024_1689.pdf", "title": "Regulation (EU) 2024/1689 — EU Artificial Intelligence Act", "effective_date": "2026-08-02", "source_url": "https://eur-lex.europa.eu/eli/reg/2024/1689/oj", "document_type": "regulation"},
            {"file": "EU_AI_Act_Omnibus_2026_1744.pdf", "title": "Regulation (EU) 2026/1744 — Digital Omnibus on AI (amending the EU AI Act)", "effective_date": "2026-07-27", "source_url": "https://eur-lex.europa.eu/eli/reg/2026/1744/oj", "document_type": "amendment"},
        ],
    },
    "NG-CBN": {
        "regulator": "Central Bank of Nigeria",
        "name": "Nigeria — Central Bank of Nigeria",
        "documents": [
            {"file": "cbn_regulatory_capital_2021.pdf", "title": "Guidelines on Regulatory Capital", "effective_date": "2021-01-01", "source_url": "https://cbn.gov.ng/out/2021/bsd/1.%20guidelines%20on%20regulatory%20capital.pdf", "document_type": "guideline"},
            {"file": "cbn_vasp_bank_accounts_2024.pdf", "title": "Guidelines on Operations of Bank Accounts for Virtual Asset Providers", "effective_date": "2024-01-01", "source_url": "https://www.cbn.gov.ng/Out/2024/FPRD/GUIDELINES%20ON%20OPERATIONS%20OF%20BANK%20ACCOUNTS%20FOR%20VIRTUAL%20Asset%20Providers.pdf", "document_type": "guideline"},
            {"file": "cbn_consumer_protection_framework.pdf", "title": "Consumer Protection Framework", "effective_date": "2016-01-01", "source_url": "https://www.cbn.gov.ng/Out/2016/CFPD/Consumer%20Protection%20Framework%20(Final).pdf", "document_type": "framework"},
            {"file": "cbn_corporate_governance_code.pdf", "title": "Code of Corporate Governance for Banks", "effective_date": "2003-01-01", "source_url": "https://www.cbn.gov.ng/out/publications/bsd/2003/corpgov.pdf", "document_type": "code"},
            {"file": "cbn_rule_book_volume_2.pdf", "title": "CBN Rule Book Volume 2", "effective_date": "2020-01-01", "source_url": "https://www.cbn.gov.ng/out/2020/fmd/cbn%20rule%20book%20volume%202.pdf", "document_type": "rulebook"},
        ],
    },
}

def validate_config() -> None:
    if not LLM_API_KEY:
        raise ValueError("LLM_API_KEY is not set.")
    if not COHERE_API_KEY:
        raise ValueError("COHERE_API_KEY is not set.")