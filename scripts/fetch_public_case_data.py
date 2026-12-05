"""Download public-report photos and HOS listing thumbnails for evaluation.

The supplied HOS BV PDF currently serves bot-verification HTML to scripted
downloads. Two plate thumbnails from its same-model HOS listing are accessible,
but are not claimed to be crops from the supplied PDF.
All downloads and crops stay in ignored data/external/.
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

import httpx
from PIL import Image
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "external" / "public_cases"
SOURCES = (
    ("dc_facility.pdf", "https://dgs.dc.gov/sites/default/files/dc/sites/dgs/publication/attachments/University%20of%20the%20District%20of%20Columbia%2C%20Ingenuity%20Pre%20-%20Final%20Report%202018_Part1.pdf",
     "d5bf6481ea11eca1930f141f55688634c0d8d166656be64bc0dedba11eec815a"),
    ("metro_investigation.pdf", "https://wmsc.gov/wp-content/uploads/2023/01/W-0195-Evacuation-for-Life-Safety-at-Dupont-Circle-Station-July-30-2022.pdf",
     "4e06526e46ecd75959c308c8b1fc74fadeb49b8c3320400fa57148f913ff86a6"),
)


def save_rgb(blob: bytes, path: Path) -> None:
    Image.open(io.BytesIO(blob)).convert("RGB").save(path, quality=95)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    extracted = OUT / "extracted"
    extracted.mkdir(exist_ok=True)
    for name, url, digest in SOURCES:
        path = OUT / name
        if not path.exists():
            response = httpx.get(url, timeout=90, follow_redirects=True)
            response.raise_for_status()
            path.write_bytes(response.content)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != digest:
            raise ValueError(f"{name}: source SHA-256 changed; inspect before evaluating: {actual}")
        print(f"{name}: {actual}")

    dc = PdfReader(OUT / "dc_facility.pdf")
    for page in (102, 103):
        photo = dc.pages[page - 1].images[4]
        save_rgb(photo.data, extracted / f"dc_facility_p{page}_4_rgb.jpg")

    metro = PdfReader(OUT / "metro_investigation.pdf")
    strips = [Image.open(io.BytesIO(metro.pages[58].images[i].data)).convert("RGB")
              for i in (1, 2)]
    joined = Image.new("RGB", (strips[0].width, sum(s.height for s in strips)))
    joined.paste(strips[0], (0, 0))
    joined.paste(strips[1], (0, strips[0].height))
    # The left 1108 pixels contain the breaker and tag; the right is another photo.
    joined.crop((0, 0, 1108, joined.height)).save(extracted / "metro_switchgear_crop.jpg", quality=95)
    print("Extracted DC pages 102–103 nameplates and Metro page 59 switchgear")
    hos = OUT / "hos"
    hos.mkdir(exist_ok=True)
    for photo_id in (4404, 6714):
        path = hos / f"{photo_id}.jpg"
        if not path.exists():
            url = f"https://www.hosbv.com/images/products/thumbs/{photo_id}-gram-hc-6100.jpg"
            response = httpx.get(url, timeout=30)
            response.raise_for_status()
            if not response.headers.get("content-type", "").startswith("image/jpeg"):
                raise ValueError(f"HOS served non-image content for {url}")
            path.write_bytes(response.content)
        print(f"HOS {photo_id}: {hashlib.sha256(path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
