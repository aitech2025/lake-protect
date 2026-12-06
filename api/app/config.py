"""Process settings, read from the environment. Secrets have no defaults."""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LP_", extra="ignore")

    database_url: str
    test_database_url: str | None = None
    jwt_secret: str
    jwt_ttl_minutes: int = 720
    # Shared secret the pipeline sends to POST /candidates. Ingest is off when unset.
    pipeline_token: str | None = None
    # The admin's WhatsApp conversation simulator (D-070): on by default. Its reports and incidents are
    # flagged is_demo: officials whose area holds them see them in the desk, marked as tests, and are told in
    # the inbox; no outside channel sends them, and the published figures leave them out (D-077).
    enable_whatsapp_simulator: bool = True
    # Ask GeoGuard, the read-only copilot (D-071). Off until a key is given (or ANTHROPIC_API_KEY is set).
    anthropic_api_key: str | None = None
    copilot_model: str = "claude-opus-5-5"
    # Or Google Gemini (D-086): LP_GEMINI_API_KEY, and LP_COPILOT_PROVIDER=gemini when both keys are set.
    # Empty provider: Anthropic when its key is set, else Gemini. On Gemini's free tier, Google may use what
    # is sent to improve its products.
    copilot_provider: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"
    # Tried in order, once each, when the model above is busy, out of free quota or not available (D-086).
    gemini_fallback_models: str = "gemini-3.5-flash,gemini-2.5-flash"
    # ISRO's Bhoonidhi catalogue (D-074): the State's account, for image series. Never stored or shown.
    bhoonidhi_user: str | None = None
    bhoonidhi_password: str | None = None
    bhoonidhi_url: str = "https://bhoonidhi-api.nrsc.gov.in"
    storage_dir: Path = Path("/var/lp/storage")
    archive_dir: Path = Path("/var/lp/archive")
    data_dir: Path = Path("/srv/data")
    repo_dir: Path = Path("/srv/repo")
    # Stays False until counsel has reviewed the section 63(4) template. Not settable from the UI.
    counsel_reviewed_template: bool = False

    # Notifications (DECISIONS.md D-059). The desk's address, for links in emails and messages.
    public_url: str = "http://localhost:8180"
    # Email: "file" writes each email to <storage>/outbox/email (the default: nothing leaves the
    # machine); "smtp" sends through the State's mail relay; "off" sends none.
    email_transport: str = "file"
    email_from: str = "GeoGuard <no-reply@geoguard.invalid>"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_starttls: bool = True


settings = Settings()
