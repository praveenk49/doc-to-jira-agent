from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ROOT = REPO_ROOT / "backend"


class Settings(BaseSettings):
    """All configuration comes from the repo-root .env file or the environment."""

    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    groq_api_keys: SecretStr = SecretStr("")  # comma-separated
    groq_api_key: SecretStr = SecretStr("")  # single-key fallback
    groq_model: str = "openai/gpt-oss-120b"
    # Document text allowed into one drafting prompt; longer documents are condensed first.
    doc_token_budget: int = 3500

    jira_url: str = ""
    jira_username: str = ""
    jira_api_token: SecretStr = SecretStr("")
    jira_project_key: str = ""
    jira_bug_type: str = "Bug"
    jira_feature_type: str = "Story"

    max_upload_mb: int = 20
    frontend_origin: str = "http://localhost:5173"

    data_dir: Path = BACKEND_ROOT / "data"

    @property
    def groq_keys(self) -> list[str]:
        # GROQ_API_KEY is only a fallback: a machine-wide GROQ_API_KEY (e.g. another project's)
        # must not slip into this app's pool when GROQ_API_KEYS is set.
        raw = self.groq_api_keys.get_secret_value() or self.groq_api_key.get_secret_value()
        keys: list[str] = []
        for part in raw.split(","):
            key = part.strip()
            if key and key not in keys:
                keys.append(key)
        return keys

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def checkpoint_db(self) -> Path:
        return self.data_dir / "checkpoints.sqlite"


@lru_cache
def get_settings() -> Settings:
    return Settings()
