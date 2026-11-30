"""Runtime configuration.

Everything has a working default so a plain `docker run` needs no settings.
Secrets that must persist (the session key) are generated on first start and
kept under the data directory.
"""

from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TABBERHEALTH_", env_file=".env", extra="ignore")

    data_dir: Path = Path("/data")
    database_url: str = ""  # empty: the embedded Postgres under data_dir/db
    backup_dir: Path = Path("/backups")
    watch_dir: Path | None = None  # optional folder to import from
    public_url: str = ""  # e.g. https://tabberhealth.example.com, for OIDC redirects
    host: str = "0.0.0.0"
    port: int = 8080
    dev: bool = False  # serve the web UI from Vite instead of the bundled build
    ai_local_only: bool = True  # refuse any AI address that isn't on this network, and Ollama's cloud models
    # Outside hosts TabberHealth's own messages may go to (notifications), over https only, comma-separated, e.g.
    # "ntfy.sh". Empty: notifications, the AI and speech to text stay on this network. See house.py.
    outside_hosts: str = ""
    # A Wyoming speech-to-text server (faster-whisper) on this network, e.g. tcp://whisper:10300, for recording a
    # visit. Empty: recording isn't offered. See visit_audio.py.
    stt_url: str = ""
    setup_code: str = ""  # the first-run setup code; empty: generated and printed in the log
    heartbeat_url: str = ""  # check in here every few minutes (Uptime Kuma push, Healthchecks); overrides the setting
    # Where people using this server can get its source code (AGPL-3.0 section 13). If you run a changed
    # copy, point this at your changes.
    source_url: str = "https://github.com/swapanshridhar/tabberhealth"
    commit: str = ""  # the commit this image was built from (a build argument), so the link above is to this version
    scan_import_max_bytes: int = 5_000_000_000  # one import of scan files: a DVD holds 4.7 GB
    scan_decoders: int = 1  # helper processes that open scan images at once (ingest/scan_render.py)
    scan_decoder_memory_mb: int = 1024  # the most each of them may use
    metrics: bool = False  # serve /metrics for Prometheus (counts only, no health data)
    metrics_token: str = ""  # if set, /metrics needs "Authorization: Bearer <token>" or ?token=

    # Connections that bring a person's records in from a health system or Whoop (connect/). Off unless the
    # outside hosts they may reach are named here: whether the server may reach them is the operator's choice.
    connect_hosts: str = ""  # comma-separated, e.g. "fhir.hospital.example.com,api.prod.whoop.com"
    connect_private_hosts: str = ""  # of those, any that may be on a private network: only a stand-in for testing
    connect_directory: Path | None = None  # a copy of a published list of hospitals, to find one by name: see connect/directory.py
    # A folder shared with the host's firewall, where one that allows connections by address
    # can be asked to look its outside names up again when a connection can't get through. Empty: never asked.
    guard_dir: Path | None = None
    connect_ca_file: Path | None = None  # a certificate authority to trust for them as well, such as a test server's own
    whoop_url: str = "https://api.prod.whoop.com"  # Whoop's API; something else only for a stand-in when testing
    wyze_url: str = ""  # one stand-in for all of Wyze's hosts, only when testing; empty is Wyze's own
    # Lab reports by email, read from Gmail (connect/mail.py). Something else only for stand-ins when testing.
    gmail_url: str = "https://gmail.googleapis.com"
    google_oauth_url: str = "https://oauth2.googleapis.com"
    google_accounts_url: str = "https://accounts.google.com"

    # OIDC (optional): any standard provider (Authentik, Keycloak, Pocket ID, Google)
    oidc_issuer: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_name: str = "Single sign-on"
    oidc_admin_group: str = ""  # members of this group become household admins
    oidc_trust_email: bool = False  # link accounts by email even if the provider doesn't mark it verified

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def incoming_dir(self) -> Path:
        return self.data_dir / "incoming"  # scan files on their way in; not in backups until they're in files_dir

    @property
    def secret_file(self) -> Path:
        return self.data_dir / "secret.key"

    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        sock = self.data_dir / "run"
        return f"postgresql+psycopg://tabberhealth@/tabberhealth?host={sock}"  # an older install's is renamed at start (docker/entrypoint.sh)

    def secret_key(self) -> str:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.secret_file.exists():
            self.secret_file.write_text(secrets.token_urlsafe(48))
            self.secret_file.chmod(0o600)
        return self.secret_file.read_text().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
