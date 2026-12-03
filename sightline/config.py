"""Runtime settings, read from the environment (and .env when present)."""
from __future__ import annotations

import functools
import os
import pathlib
from dataclasses import dataclass, field

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]

try:  # optional locally, absent in Lambda
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
except Exception:  # pragma: no cover
    pass


def _b(name: str, default: str = "0") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _api_key() -> str | None:
    """Env var locally; on AWS the key lives in SSM Parameter Store (SecureString), never in the image or env."""
    k = os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")
    param = os.getenv("ANTHROPIC_KEY_PARAM")
    if not k and param:
        try:
            import boto3

            ssm = boto3.client("ssm", region_name=os.getenv("AWS_REGION", "ap-south-1"))
            k = ssm.get_parameter(Name=param, WithDecryption=True)["Parameter"]["Value"]
        except Exception:  # noqa: BLE001 - reported as claude_key=false by /healthz
            k = None
    return k


@dataclass(frozen=True)
class Settings:
    api_key: str | None = field(default_factory=_api_key)
    model_read: str = field(default_factory=lambda: os.getenv("MODEL_READ", "claude-haiku-5-5"))
    model_fallback: str = field(default_factory=lambda: os.getenv("MODEL_FALLBACK", "claude-sonnet-5-5"))
    offline: bool = field(default_factory=lambda: _b("OFFLINE"))
    ocr_provider: str = field(default_factory=lambda: os.getenv("OCR_PROVIDER", "textract"))  # textract|none
    privacy_provider: str = field(default_factory=lambda: os.getenv("PRIVACY_PROVIDER", "auto"))  # rekognition|opencv|auto|none
    store: str = field(default_factory=lambda: os.getenv("STORE", "local"))  # local|aws
    aws_region: str = field(default_factory=lambda: os.getenv("AWS_REGION", os.getenv("AWS_DEFAULT_REGION", "ap-south-1")))
    ddb_table: str = field(default_factory=lambda: os.getenv("DDB_TABLE", "sightline"))
    s3_bucket: str | None = field(default_factory=lambda: os.getenv("S3_BUCKET"))
    bis_mode: str = field(default_factory=lambda: os.getenv("BIS_MODE", "snapshot"))  # snapshot|off
    data_dir: pathlib.Path = field(default_factory=lambda: pathlib.Path(os.getenv("DATA_DIR", ROOT / "data")))
    cache_dir: pathlib.Path = field(default_factory=lambda: pathlib.Path(os.getenv("CACHE_DIR", ROOT / "cache")))
    var_dir: pathlib.Path = field(default_factory=lambda: pathlib.Path(os.getenv("VAR_DIR", ROOT / "var")))
    cache_write: bool = field(default_factory=lambda: _b("CACHE_WRITE", "1"))
    max_image_px: int = field(default_factory=lambda: int(os.getenv("MAX_IMAGE_PX", "1600")))


@functools.lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    settings.cache_clear()


@functools.lru_cache(maxsize=None)
def load_yaml(rel: str) -> dict:
    path = ROOT / rel
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def thresholds() -> dict[str, float]:
    return dict(load_yaml("config/thresholds.yaml"))
