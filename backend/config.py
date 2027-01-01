"""
Application configuration loaded from environment variables.
Uses Pydantic Settings for validation and type coercion.
"""

import json
from pathlib import Path
from typing import Optional
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """All configuration is read from environment variables or a .env file."""

    # Firebase Admin SDK — provide EITHER a file path OR an inline JSON string
    FIREBASE_SERVICE_ACCOUNT_PATH: Optional[str] = None
    FIREBASE_SERVICE_ACCOUNT_JSON: Optional[str] = None

    # Gemini API
    GEMINI_API_KEY: str = ""

    # CORS — comma-separated origins
    ALLOWED_ORIGINS: str = "http://localhost:3000"

    # Server
    PORT: int = 8080

    # Local project data directory (Dropbox-synced data kept outside the git repo)
    PROJECT_DATA_DIR: str = "~/Library/CloudStorage/Dropbox/Projects/Recipes/Recipes_plannerApp/Data"

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
    }

    @property
    def project_data_dir(self) -> Path:
        """Return resolved Path to the project's local/Dropbox data directory."""
        path = Path(self.PROJECT_DATA_DIR).expanduser()
        if not path.is_absolute():
            repo_root = Path(__file__).resolve().parent.parent
            path = (repo_root / path).resolve()
        return path

    @property
    def firebase_credentials(self) -> dict | str:
        """Return parsed service account info for firebase_admin.credentials.Certificate."""
        if self.FIREBASE_SERVICE_ACCOUNT_JSON:
            raw_json = self.FIREBASE_SERVICE_ACCOUNT_JSON.strip()
            
            # Check if it's Base64 (usually doesn't start with '{')
            if not raw_json.startswith("{"):
                try:
                    import base64
                    raw_json = base64.b64decode(raw_json).decode("utf-8")
                except Exception:
                    pass # Fallback to original if decoding fails

            # Clean up potential shell mangling
            if raw_json.startswith("FIREBASE_SERVICE_ACCOUNT_JSON="):
                raw_json = raw_json.replace("FIREBASE_SERVICE_ACCOUNT_JSON=", "", 1)
            if raw_json.startswith("'") and raw_json.endswith("'"):
                raw_json = raw_json[1:-1]
            if raw_json.startswith('"') and raw_json.endswith('"'):
                raw_json = raw_json[1:-1]
                
            creds = json.loads(raw_json)
            if isinstance(creds, dict) and "private_key" in creds:
                creds["private_key"] = creds["private_key"].replace("\\n", "\n")
            return creds
        if self.FIREBASE_SERVICE_ACCOUNT_PATH:
            import os
            path = self.FIREBASE_SERVICE_ACCOUNT_PATH
            if not os.path.isabs(path):
                path = os.path.abspath(os.path.join(os.path.dirname(__file__), path))
            return path
        raise ValueError(
            "Set FIREBASE_SERVICE_ACCOUNT_PATH or FIREBASE_SERVICE_ACCOUNT_JSON"
        )

    @property
    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
