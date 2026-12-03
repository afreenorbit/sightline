"""Download the public data Sightline uses (not committed to git).

  python scripts/fetch_public_data.py

Writes into data/external/<source>/ . Every source, URL and licence is listed in
data/external/SOURCES.md (committed).
"""
from __future__ import annotations

import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXT = ROOT / "data" / "external"

SOURCES = {
    # IIT Kanpur Institute Works Department: public electrical tender documents
    "iitk": [
        "https://iitk.ac.in/iwd/file/2025/ED-EE-260/Approved-Make-List.pdf",
        "https://iitk.ac.in/iwd/file/2024/13-AC-EE-2024-72/List-of-approved-make-Electrical-Works.pdf",
    ],
    # Hugging Face: 286 real motor nameplate photos + auto-labelled fields (MIT)
    "hf_motor_nameplate": [
        "https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels/resolve/main/data/train-00000-of-00001.parquet",
        "https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels/resolve/main/labels_final.json",
        "https://huggingface.co/datasets/sergiudanstan/motor-nameplate-labels/resolve/main/README.md",
    ],
    # Hugging Face: small nameplate OCR set (MIT)
    "hf_nameplate_sample2": [
        "https://huggingface.co/datasets/darjja/nameplate_sample2/resolve/main/data/test-00000-of-00001.parquet",
        "https://huggingface.co/datasets/darjja/nameplate_sample2/resolve/main/data/train-00000-of-00001.parquet",
    ],
}


def fetch(url: str, dest: pathlib.Path) -> None:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  have {dest.relative_to(ROOT)}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "sightline-data-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        f.write(r.read())
    print(f"  got  {dest.relative_to(ROOT)} ({dest.stat().st_size/1e6:.1f} MB)")


def main() -> int:
    only = set(sys.argv[1:])
    for name, urls in SOURCES.items():
        if only and name not in only:
            continue
        print(name)
        for u in urls:
            fetch(u, EXT / name / u.rsplit("/", 1)[-1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
