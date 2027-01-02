"""Settings: paths, model names and tunable constants. Change values here, nowhere else.
"""

import os
import ssl
from pathlib import Path

import certifi

# ---------------------------------------------------------------- settings

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
# NSE/BSE trading holidays on weekdays, "YYYY-MM-DD": name. The clock and calendar show these days as closed.
# 2027: NSE circular NSE/CMTR/78111 of 22 Dec 2026, as quoted by a secondary source (nseindia.com blocks automated reads):
# check the dates against the circular on nseindia.com. Holidays that fall on a Saturday or Sunday are left out (closed anyway).
HOLIDAY_NAMES: dict[str, str] = {
    "2026-12-25": "Christmas",
    "2027-01-26": "Republic Day",
    "2027-03-10": "Id-ul-Fitr (Ramadan Eid)",
    "2027-03-22": "Holi",
    "2027-03-26": "Good Friday",
    "2027-04-14": "Dr. Baba Saheb Ambedkar Jayanti",
    "2027-04-15": "Shri Ram Navami",
    "2027-04-19": "Shri Mahavir Jayanti",
    "2027-05-17": "Bakri Id",
    "2027-06-16": "Muharram",
    "2027-10-29": "Diwali Laxmi Pujan (Muhurat trading, timings to be announced)",
}
MARKET_HOLIDAYS: set[str] = set(HOLIDAY_NAMES)
# Exchange holidays that fall on a Saturday or Sunday: no trading lost, shown on the calendar only. Same 2027 circular as above.
WEEKEND_HOLIDAYS: dict[str, str] = {
    "2027-03-06": "Mahashivratri", "2027-05-01": "Maharashtra Day", "2027-08-15": "Independence Day", "2027-09-04": "Ganesh Chaturthi",
    "2027-10-02": "Mahatma Gandhi Jayanti", "2027-10-09": "Dussehra", "2027-10-30": "Diwali Balipratipada",
    "2027-11-14": "Prakash Gurpurb Sri Guru Nanak Dev", "2027-12-25": "Christmas",
}
DB_PATH = DATA_DIR / "prices.db"

YEARS_OF_HISTORY = 10
NSE_SUFFIX = ".NS"
BSE_SUFFIX = ".BO"


def yahoo_ticker(symbol: str) -> str:
    """RELIANCE -> RELIANCE.NS ; BSE (532540.BO) and index (^NSEI) tickers pass through."""
    return symbol if symbol.startswith("^") or symbol.endswith((NSE_SUFFIX, BSE_SUFFIX)) else symbol + NSE_SUFFIX


# ---- Default money and risk level for the decision panel (change them on screen per share, in shares).
MODEL_CAPITAL = 50_000.0
MODEL_RISK_TOLERANCE = "conservative"  # conservative (Low) | moderate (Medium) | aggressive (High) (see portfolio.TOLERANCE)
MODEL_HORIZON = "medium"               # short | medium | long

# ---- Local model (Ollama) and research store ----
RESEARCH_DB = DATA_DIR / "research.db"
PLANNER_MAX = 20_000                                    # Grow long-term: the whole-share planner runs up to this amount
DP_FEE = 15.0                                           # ₹ per share name per sell day (depository charge), for small-plan costs
PRACTICE_RR = 3.0                                       # new intraday practice plans aim for 1:3 (Door 2); every test and backtest keeps 2R
BARS_DB = DATA_DIR / "bars.db"                          # years of 5-minute history from outside repos (Plan 19)
IMPORTS_DIR = DATA_DIR / "imports"                      # downloaded history files, kept so nothing is fetched twice
FILINGS_DIR = DATA_DIR / "filings"                     # drop PDFs in data/filings/<SYMBOL>/
VECTOR_DIR = DATA_DIR / "vectors"                       # LanceDB: the embedded vector database for retrieval (free, a folder of files)
# Official documents fetched per share for retrieval: NSE filings (results, investor presentations, concall transcripts, annual report).
# NSE's terms restrict automated access to its website; this fetches at most a handful of files per share per day, for personal use.
# Set to False to stop it: PDFs you drop into data/filings/<SYMBOL>/ are still indexed.
USE_NSE_FILINGS = True
OFFICIAL_MAX_PDFS = 5                                    # newest important filings fetched per share
OFFICIAL_MAX_PAGES = 40                                  # pages read from each PDF (annual reports run to hundreds)
NSE_MIN_GAP = 0.35                                      # seconds between NSE requests, across every route (own, library)
NSE_LIBRARY = "nselib"                                  # the pinned backup library (requirements.txt), named on the Sources line
OFFICIAL_REFRESH_HOURS = 24
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
EMBED_MODEL = os.environ.get("STOCK_EMBED_MODEL", "nomic-embed-text")
# The model that writes up answers in the Ask section. Chosen by a side-by-side test (Dec 2026, 4 fact sheets, no thinking): both made up
# no numbers and kept the format; gemma4 cited more facts and compared options more fully, qwen2.5 was about 1.7x faster (20 s vs 35 s).
ASK_MODEL = os.environ.get("STOCK_ASK_MODEL", "gemma4:12b")
# One model for everything (gemma4 by default): general questions, the router (what is this message?) and investment answers. With 16 GB
# only one chat model fits in memory, so a single model never waits for a swap. Set STOCK_GENERAL_MODEL to answer general questions with
# another model (e.g. the faster qwen2.5:7b-instruct).
GENERAL_MODEL = os.environ.get("STOCK_GENERAL_MODEL", ASK_MODEL)
CHAT_MODEL = os.environ.get("STOCK_CHAT_MODEL", GENERAL_MODEL)
NUM_CTX = 8192          # one context size for every call: Ollama reloads the model (~10 s) whenever it changes between calls
KEEP_ALIVE = "30m"                                       # how long Ollama keeps the model loaded after the last question
GENERAL_TARGET_WORDS = 90                                # what the model is asked for (fewer words: a faster answer)
GENERAL_MAX_WORDS = 150                                  # answers to general questions stay under this
GENERAL_LONG_MAX_WORDS = 350                             # ...unless the question asks for detail or is long (then a fuller answer + a note)
LONG_QUESTION_WORDS = 25                                 # a question longer than this counts as asking for a fuller answer
# Used only when a comparison names a fixed deposit without a rate ("MIS vs FD"). It is an assumption, said so on screen: set your bank's rate.
FD_RATE_ASSUMED = 7.0
EMBED_DOC_PREFIX = "search_document: "                 # nomic-embed-text expects these task prefixes
EMBED_QUERY_PREFIX = "search_query: "


# ---------------------------------------------------------------- shared HTTPS settings

SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())

BACKGROUND_ANSWERS = True     # write model answers in a background thread so the chat stays usable (tests turn it off)
