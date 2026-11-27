"""Đọc & cập nhật cấu hình môi trường phía máy chủ cho Mầm Từ (không lộ khóa bí mật xuống client)."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{1,63}$")
PROTECTED_KEYS = {"PORT", "SQLITE_PATH", "SESSION_SECRET", "APP_ENV"}


def load_dotenv(dotenv_path: Path | None = None) -> dict[str, str]:
    path = dotenv_path or (ROOT_DIR / ".env")
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            loaded[key] = val
            if key not in os.environ:
                os.environ[key] = val
    return loaded


def _mask_secret(val: str) -> str:
    clean = (val or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "••••" + clean[-2:]
    return f"{clean[:4]}••••{clean[-4:]}"


@dataclass
class AppConfig:
    app_env: str
    port: int
    app_base_url: str
    session_secret: str
    sqlite_path: str
    database_url: str
    gemini_api_key: str
    gemini_ocr_model: str
    gemini_shadowing_model: str
    gemini_audio_model: str
    dictionary_provider: str
    oxford_app_id: str
    oxford_app_key: str
    azure_speech_key: str
    azure_speech_region: str
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str
    extra_api_keys: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> "AppConfig":
        file_kv = load_dotenv()
        port = int(os.environ.get("PORT", "8080"))
        base_url = os.environ.get("APP_BASE_URL", f"http://localhost:{port}").rstrip("/")
        known = {
            "APP_ENV", "PORT", "APP_BASE_URL", "SESSION_SECRET", "SQLITE_PATH", "DATABASE_URL",
            "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "GEMINI_API_KEY", "GEMINI_OCR_MODEL",
            "GEMINI_SHADOWING_MODEL", "GEMINI_AUDIO_MODEL", "DICTIONARY_PROVIDER",
            "OXFORD_APP_ID", "OXFORD_APP_KEY", "AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION",
            "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REDIRECT_URI",
        }
        extras = {k: v for k, v in file_kv.items() if k not in known and v}
        return cls(
            app_env=os.environ.get("APP_ENV", "development"),
            port=port,
            app_base_url=base_url,
            session_secret=os.environ.get("SESSION_SECRET", "mam-tu-dev-secret-change-in-production"),
            sqlite_path=os.environ.get("SQLITE_PATH", str(ROOT_DIR / "data" / "mam_tu.sqlite3")),
            database_url=os.environ.get("DATABASE_URL", "").strip(),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
            gemini_ocr_model=os.environ.get("GEMINI_OCR_MODEL", "gemini-2.5-flash").strip(),
            gemini_shadowing_model=os.environ.get("GEMINI_SHADOWING_MODEL", "gemini-2.5-flash").strip(),
            gemini_audio_model=os.environ.get("GEMINI_AUDIO_MODEL", "gemini-2.5-flash").strip(),
            dictionary_provider=os.environ.get("DICTIONARY_PROVIDER", "freedictionary").strip(),
            oxford_app_id=os.environ.get("OXFORD_APP_ID", "").strip(),
            oxford_app_key=os.environ.get("OXFORD_APP_KEY", "").strip(),
            azure_speech_key=os.environ.get("AZURE_SPEECH_KEY", "").strip(),
            azure_speech_region=os.environ.get("AZURE_SPEECH_REGION", "southeastasia").strip(),
            google_client_id=os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
            google_client_secret=os.environ.get("GOOGLE_CLIENT_SECRET", "").strip(),
            google_redirect_uri=os.environ.get(
                "GOOGLE_REDIRECT_URI", f"{base_url}/api/google/oauth/callback"
            ).strip(),
            extra_api_keys=extras,
        )

    def update_runtime_keys(self, key_name: str, key_value: str, extra_fields: dict[str, str] | None = None) -> None:
        clean_name = (key_name or "").strip().upper()
        if not ENV_KEY_RE.match(clean_name) or clean_name in PROTECTED_KEYS:
            raise ValueError("Tên khóa API không hợp lệ hoặc không được phép ghi đè.")

        clean_val = (key_value or "").strip()
        updates: dict[str, str] = {clean_name: clean_val}
        for ek, ev in (extra_fields or {}).items():
            ek_up = (ek or "").strip().upper()
            if ENV_KEY_RE.match(ek_up) and ek_up not in PROTECTED_KEYS and ev is not None:
                updates[ek_up] = str(ev).strip()

        attr_map = {
            "GEMINI_API_KEY": "gemini_api_key",
            "AZURE_SPEECH_KEY": "azure_speech_key",
            "AZURE_SPEECH_REGION": "azure_speech_region",
            "OXFORD_APP_ID": "oxford_app_id",
            "OXFORD_APP_KEY": "oxford_app_key",
            "GOOGLE_CLIENT_ID": "google_client_id",
            "GOOGLE_CLIENT_SECRET": "google_client_secret",
        }

        for k, v in updates.items():
            os.environ[k] = v
            if k in attr_map:
                setattr(self, attr_map[k], v)
            else:
                if v:
                    self.extra_api_keys[k] = v
                else:
                    self.extra_api_keys.pop(k, None)

        if self.app_env != "test":
            self._persist_to_dotenv(updates)

    @staticmethod
    def _persist_to_dotenv(updates: dict[str, str]) -> None:
        env_path = ROOT_DIR / ".env"
        lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
        remaining = dict(updates)
        new_lines: list[str] = []

        for raw in lines:
            stripped = raw.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                k = stripped.split("=", 1)[0].strip()
                if k in remaining:
                    new_lines.append(f"{k}={remaining.pop(k)}")
                    continue
            new_lines.append(raw)

        for k, v in remaining.items():
            new_lines.append(f"{k}={v}")

        env_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")

    def masked_keys_summary(self) -> list[dict]:
        items = [
            ("GEMINI_API_KEY", self.gemini_api_key),
            ("AZURE_SPEECH_KEY", self.azure_speech_key),
            ("OXFORD_APP_KEY", self.oxford_app_key),
            ("GOOGLE_CLIENT_ID", self.google_client_id),
        ]
        for ek, ev in sorted(self.extra_api_keys.items()):
            items.append((ek, ev))

        return [
            {
                "key_name": k,
                "configured": bool(v),
                "masked": _mask_secret(v) if v else "Chưa nhập",
            }
            for k, v in items
            if v or k == "GEMINI_API_KEY"
        ]

    def provider_capabilities(self) -> dict:
        """Báo trung thực khả năng tích hợp hiện có (không trả thông tin nhạy cảm)."""
        has_oxford = bool(self.oxford_app_id and self.oxford_app_key)
        has_azure = bool(self.azure_speech_key and self.azure_speech_region)
        has_gemini = bool(self.gemini_api_key)
        has_google = bool(self.google_client_id and self.google_client_secret)
        return {
            "ocr": {
                "configured": has_gemini,
                "provider": "gemini_vision" if has_gemini else "none",
            },
            "dictionary": {
                "provider": "oxford" if has_oxford else "freedictionary_wiktionary",
                "oxford_verified": has_oxford,
                "attribution": (
                    "Oxford Dictionaries API"
                    if has_oxford
                    else "Free Dictionary API / Wiktionary (CC BY-SA 3.0)"
                ),
            },
            "pronunciation": {
                "pronunciation_scoring": has_azure,
                "supported_locales": ["en-GB", "en-US"] if has_azure else [],
                "transcript_match_fallback": has_gemini,
                "provider": "azure_speech" if has_azure else ("gemini_stt" if has_gemini else "client_stt_only"),
            },
            "shadowing": {
                "gemini_enabled": has_gemini,
                "curated_fallback": True,
            },
            "google_docs": {
                "oauth_configured": has_google,
            },
        }
