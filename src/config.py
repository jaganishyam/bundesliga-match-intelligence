"""Settings used across the project. Anything secret comes from .env."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

BASE_URL = "https://api.openligadb.de"
RAW_DIR = Path(os.getenv("RAW_DIR", ROOT / "data" / "raw"))
SQL_DIR = ROOT / "sql"
DOCS_DIR = ROOT / "docs"
CONFIG_DIR = ROOT / "config"
SNAPSHOT_PATH = ROOT / "data" / "bundesliga.db"

DEFAULT_DATABASE_URL = "postgresql+psycopg2://analyst:change_me@localhost:5432/capstone"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)

LEAGUES = {"bl1": 1, "bl2": 2}
FIRST_SEASON = 2010
# 2025 means 2025/26. Set LAST_SEASON=2026 in .env to follow the running season.
LAST_SEASON = int(os.getenv("LAST_SEASON", "2025"))
SEASONS = range(FIRST_SEASON, LAST_SEASON + 1)

MATCHES_PER_SEASON = 306
MATCHDAYS = 34

# The model is fitted on 2010-2018 and never looks at the seasons after that.
TRAIN_SEASONS = range(2010, 2019)
TEST_SEASONS = range(2019, LAST_SEASON + 1)

N_SIMS = 10_000
RANDOM_SEED = 1963  # first Bundesliga season
