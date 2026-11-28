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
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))
# CHANGED 2026-11-28: reduced from 700 to 500 to fit two requests in Groq's
# 8,000 TPM window. The 2-minute slowness was Groq hitting TPM and falling
# through to Gemini. 500 tokens is enough for most compliance answers.
# Do NOT raise without checking Groq's TPM budget.
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "500"))

# --- LLM Provider Settings (Backup 1: OpenRouter) ---
BACKUP_LLM_API_KEY = os.getenv("BACKUP_LLM_API_KEY", "").strip()
BACKUP_LLM_BASE_URL = os.getenv("BACKUP_LLM_BASE_URL", "https://openrouter.ai/api/v1").strip()
BACKUP_LLM_MODEL = os.getenv("BACKUP_LLM_MODEL", "meta-llama/llama-3.3-70b-instruct:free").strip()

# --- LLM Provider Settings (Backup 2: Google Gemini) ---
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()

# --- LLM Provider Settings (Backup 3: Cloudflare Workers AI) ---
CLOUDFLARE_ACCOUNT_ID = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
CLOUDFLARE_API_TOKEN = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
# Cloudflare model naming: @cf/<provider>/<model>. This model has ~8K context window,
# enough for RAG chunks but tight. Do NOT route the Critic here (reasoning_effort is Groq-only).
CLOUDFLARE_MODEL = os.getenv("CLOUDFLARE_MODEL", "@cf/meta/llama-3.1-8b-instruct-fp8").strip()

# --- Embeddings (Cohere) ---
COHERE_API_KEY = os.getenv("COHERE_API_KEY", "").strip()
EMBEDDING_MODEL = "embed-english-v3.0"

# --- Web Search Fallback (Tier 1: Tavily, Tier 2: Serper) ---
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "").strip()
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "").strip()

# --- Vector Store (FAISS) ---
FAISS_INDEX_PATH = os.getenv("FAISS_INDEX_PATH", str(BASE_DIR / "faiss_index" / "index.faiss"))
FAISS_METADATA_PATH = os.getenv("FAISS_METADATA_PATH", str(BASE_DIR / "faiss_index" / "metadata.json"))

# --- Chunking & Retrieval ---
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "800"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
# CHANGED 2026-11-28: reduced from 4 to 3 to fit two requests in Groq's
# 8,000 TPM window. 3 chunks × ~800 tokens = ~2,400 tokens of context.
# Combined with the ~1,500-token SYSTEM_PROMPT and a short history, that's
# ~4,000 input tokens. Two requests fit in the 8,000 TPM cap.
# Do NOT raise without checking Groq's TPM budget. The 2-minute slowness
# (2026-11-28) was Groq hitting TPM and falling through to Gemini.
TOP_K_RESULTS = 3

# --- Web Fallback Configuration ---
WEB_SEARCH_DEPTH = "advanced"
WEB_SEARCH_MAX_RESULTS = 3
LOW_CONFIDENCE_DISTANCE = 1.15
OUT_OF_SCOPE_JURISDICTION_TOKENS = ["fca", "sec", "mas", "finma", "cbn", "singapore", "nigeria"]

TRUSTED_DOMAINS = [
    "eur-lex.europa.eu", "fca.org.uk", "sec.gov", "gov.uk", "mas.gov.sg",
    "finma.ch", "cbn.gov.ng", "vara.ae", "reuters.com", "ft.com", "bloomberg.com"
]

REFUSAL_PATTERNS = [
    "I couldn't find authoritative sources",
    "I don't have that information",
    "no authoritative source found",
    "not stated in the retrieved sources",
    "not in the provided document",
]

# --- Query Hint Map (Fixes retrieval precision) ---
# Each entry: a trigger phrase that, when present in the user's question,
# appends specific keywords to the search query. Use these when a question
# has failed to retrieve the right chunks because the phrasing didn't match.
#
# Add new entries as users reveal phrasings we haven't anticipated. The
# 2026-11-09 additions were driven by hard-test failures on Article 13,
# the Omnibus deadline date, and role classification.
QUERY_HINT_MAP = {
    # --- EU: High-risk AI system dates (Omnibus 2026/1744) ---
    "deadline": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027"],
    "when do high-risk": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027"],
    "when do the high-risk": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027", "2 August 2028"],
    "obligations take effect": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027", "2 August 2028"],
    "high-risk system obligations": ["Regulation (EU) 2026/1744", "Digital Omnibus", "2 December 2027", "2 August 2028"],
    "1 january 2026": ["Regulation (EU) 2026/1744", "2 December 2027"],

    # --- EU: Transparency / Article 50 ---
    "article 50": ["Article 50", "transparency obligations", "synthetic content"],
    "transparency": ["Article 50", "transparency obligations", "synthetic content"],

    # --- EU: Article 13 (instructions for use) — added 2026-11-09 ---
    "article 13": ["Article 13", "instructions for use", "high-risk AI systems", "Regulation (EU) 2024/1689"],
    "instructions for use": ["Article 13", "instructions for use", "high-risk AI systems", "Regulation (EU) 2024/1689"],

    # --- EU: Provider vs Deployer role classification — added 2026-11-09 ---
    # When the question is about what role a company has, force retrieval of the
    # chunks that define Provider, Deployer, and Distributor, plus the rules on
    # when a Deployer becomes a Provider (Article 25).
    "provider or a deployer": ["Provider", "Deployer", "Distributor", "Article 25", "Article 26", "Regulation (EU) 2024/1689"],
    "provider or deployer": ["Provider", "Deployer", "Distributor", "Article 25", "Article 26", "Regulation (EU) 2024/1689"],
    "am i a provider": ["Provider", "Deployer", "Article 25", "Article 26", "Regulation (EU) 2024/1689"],
    "are we a provider": ["Provider", "Deployer", "Article 25", "Article 26", "Regulation (EU) 2024/1689"],

    # --- EU: High-risk classification ---
    "high-risk classification": ["Article 6", "Annex III", "Regulation (EU) 2024/1689"],
    "classification rules": ["Article 6", "Annex III", "Regulation (EU) 2024/1689"],

    # --- VARA: Cabinet Decision disambiguation ---
    "cabinet decision no. 111": ["Cabinet Decision No. 111/2022"],
    "cabinet decision 111": ["Cabinet Decision No. 111/2022"],
}

# --- Jurisdiction Registry ---
# Each entry describes one regulatory corpus: who the regulator is, the display name,
# and the list of documents to ingest. Adding a new jurisdiction is purely additive —
# add a new key here, drop the PDFs into backend/data/, and run ingestion.ingest_document()
# once per document. retrieval.py filters FAISS/BM25 hits by the "jurisdiction" field
# stored in metadata, so no code change is needed to serve a new jurisdiction.
JURISDICTIONS = {
    "AE-Dubai": {
        "regulator": "VARA",
        "name": "Dubai Virtual Assets Regulatory Authority",
        "documents": [
            # Compulsory Rulebooks (4)
            {"file": "vara_compliance_risk_rulebook.txt", "title": "Compliance and Risk Management Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/compliance-and-risk-management-rulebook", "document_type": "rulebook"},
            {"file": "vara_company_rulebook.txt", "title": "Company Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_36_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "vara_technology_rulebook.txt", "title": "Technology and Information Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/technology-and-information-rulebook", "document_type": "rulebook"},
            {"file": "vara_market_conduct_rulebook.txt", "title": "Market Conduct Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/market-conduct-rulebook", "document_type": "rulebook"},
            # VA Activity Rulebooks (9)
            {"file": "VARA_EN_258_VER20260331.pdf", "title": "Exchange Services Rulebook", "effective_date": "2026-03-31", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/exchange-services-rulebook", "document_type": "rulebook"},
            {"file": "VARA_EN_279_VER20250519.pdf", "title": "Lending and Borrowing Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/lending-and-borrowing-services-rulebook", "document_type": "rulebook"},
            {"file": "VARA_EN_215_VER20250519.pdf", "title": "Advisory Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_215_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_226_VER20250519.pdf", "title": "Broker-Dealer Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_226_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_243_VER20250519.pdf", "title": "Custody Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_243_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_317_VER20250519.pdf", "title": "VA Management and Investment Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_317_VER20250519.pdf", "document_type": "rulebook"},
            {"file": "VARA_EN_347_VER20250519.pdf", "title": "VA Transfer and Settlement Services Rulebook", "effective_date": "2025-05-19", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_347_VER20250519.pdf", "document_type": "rulebook"},
            # Guidance (2)
            {"file": "VARA_EN_388_VER1.pdf", "title": "Guidance on Marketing of Virtual Assets", "effective_date": "2024-08-31", "source_url": "https://rulebooks.vara.ae/sites/default/files/en_net_file_store/VARA_EN_388_VER1.pdf", "document_type": "guidance"},
            {"file": "VARA_EN_516_VER1.pdf", "title": "Guidance on Virtual Asset Issuance", "effective_date": "2026-04-09", "source_url": "https://rulebooks.vara.ae/index.php/rulebook/virtual-asset-issuance-rulebook", "document_type": "guidance"},
            # Framework Documents (4)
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