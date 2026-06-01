import os
from pathlib import Path

BASE_DIR = Path(__file__).parent

DATA_PATH = BASE_DIR / "data" / "bcom_daily.csv"
LOG_PATH = BASE_DIR / "commentary_log" / "commentary_log.json"
PROMPTS_DIR = BASE_DIR / "prompts"

LLM_MODEL = "claude-sonnet-4-5"  # update to latest as needed

ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")

INDEX_TICKER = "BCOMTRCUST"

SAMPLE_COMMENTARY_PATH = BASE_DIR / "sample_commentary.txt"
