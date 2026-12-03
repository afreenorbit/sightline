"""Tests run fully offline: recorded Textract/Claude responses are replayed from cache/, faces use OpenCV,
results go to a temporary local store. No API keys, no cost."""
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update({"OFFLINE": "1", "STORE": "local", "CACHE_WRITE": "0", "PRIVACY_PROVIDER": "auto", "PYTHONUTF8": "1"})
os.environ.pop("SIGHTLINE_PUBLIC", None)
os.environ.pop("ORIGIN_VERIFY_SECRET", None)

import pytest  # noqa: E402

from sightline.config import reset_settings  # noqa: E402
from sightline.store import LocalStore, set_store  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_store(tmp_path):
    reset_settings()
    set_store(LocalStore(tmp_path / "var"))
    yield
    set_store(None)


@pytest.fixture(scope="session")
def project():
    from sightline import records

    return records.load("demo_dc_extension")
