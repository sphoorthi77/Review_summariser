"""Application configuration, dataset registry, and environment loading."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import dotenv_values, load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# Load .env if present; never overwrite already-exported process env vars
load_dotenv(dotenv_path=ENV_PATH, override=False)


@dataclass(frozen=True)
class DatasetSpec:
    """Metadata describing one of the supported input CSV datasets."""

    dataset_id: str
    display_name: str
    short_label: str
    description: str
    file_path: Path
    is_primary: bool


DATASETS: dict[str, DatasetSpec] = {
    "varied_100": DatasetSpec(
        dataset_id="varied_100",
        display_name="Varied Reviews — 100",
        short_label="100 Varied Reviews (Primary Assignment)",
        description="Primary internship assignment dataset containing 100 varied Bukhara reviews.",
        file_path=BASE_DIR / "Bukhara_100_varied_reviews.csv",
        is_primary=True,
    ),
    "all_3961": DatasetSpec(
        dataset_id="all_3961",
        display_name="All Reviews — 3,961",
        short_label="All Reviews (Extended Dataset)",
        description="Complete extended dataset containing 3,961 Bukhara reviews.",
        file_path=BASE_DIR / "Bukhara_all_reviews.csv",
        is_primary=False,
    ),
}

DEFAULT_DATASET_ID = "varied_100"
DATA_OUTPUT_DIR = BASE_DIR / "data" / "output"
FRONTEND_DIR = BASE_DIR / "frontend"

DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_THEME_BATCH_SIZE = 5
DEFAULT_RESPONSE_BATCH_SIZE = 5


def get_groq_api_key() -> str:
    """Read GROQ_API_KEY from live .env file or environment, returning stripped key."""
    if ENV_PATH.exists():
        file_val = (dotenv_values(ENV_PATH).get("GROQ_API_KEY") or "").strip()
        if file_val:
            return file_val
    return os.getenv("GROQ_API_KEY", "").strip()


def get_groq_model() -> str:
    """Return configured Groq model name from live .env or environment."""
    if ENV_PATH.exists():
        file_val = (dotenv_values(ENV_PATH).get("GROQ_MODEL") or "").strip()
        if file_val:
            return file_val
    env_val = os.getenv("GROQ_MODEL", "").strip()
    return env_val or DEFAULT_GROQ_MODEL


def get_dataset_output_dir(dataset_id: str) -> Path:
    """Return isolated output directory for the given dataset ID."""
    if dataset_id not in DATASETS:
        raise ValueError(f"Unknown dataset_id: {dataset_id}")
    out_dir = DATA_OUTPUT_DIR / dataset_id
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir
