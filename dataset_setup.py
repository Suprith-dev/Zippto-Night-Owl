"""Reproducible private local dataset setup, without committing raw records.

Only the exact organizer-provided v1.1 archive is accepted. Cloud startup can
retrieve the same official resource when the data are missing. If access is
restricted, obtain the organizer's permission rather than republishing data.
"""
from pathlib import Path
import hashlib
import shutil
import tempfile
import urllib.request
import zipfile

DATASET_URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797833337810-zippto_night_owl_v1.1.zip"
ARCHIVE_NAME = "1797833337810-zippto_night_owl_v1.1.zip"
ARCHIVE_SHA256 = "51695f151f550dbf3268389acac242c2fae7973002977125c353b34df342946e"
FILES = ("orders.csv", "customers.csv", "stores.csv", "riders.csv",
         "experiment_assignment.csv", "cost_sheet.json", "cost_rider_by_hour.csv",
         "questions.md", "README.md")
ROOT = Path(__file__).resolve().parent
MAX_BYTES = 20 * 1024 * 1024

def extract_verified(archive: Path, target: Path) -> None:
    """Validate archive SHA-256 and extract only expected members."""
    payload = archive.read_bytes()
    if len(payload) > MAX_BYTES or hashlib.sha256(payload).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("The dataset archive does not match the supplied v1.1 archive (SHA-256).")
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for name in FILES:
            with z.open(name) as source, (target / name).open("wb") as output:
                shutil.copyfileobj(source, output)

def ensure_dataset(target: Path = ROOT / "data" / "raw") -> Path:
    if all((target / f).is_file() and (target / f).stat().st_size > 0 for f in FILES):
        return target
    local_archive = ROOT / ARCHIVE_NAME
    if local_archive.exists():
        extract_verified(local_archive, target)
        return target
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / ARCHIVE_NAME
        try:
            req = urllib.request.Request(DATASET_URL, headers={"User-Agent": "Zippto-Night-Owl/1.0"})
            with urllib.request.urlopen(req, timeout=45) as response, archive.open("wb") as out:
                total = 0
                while chunk := response.read(65536):
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise ValueError("Dataset download exceeds expected size.")
                    out.write(chunk)
            extract_verified(archive, target)
        except Exception as exc:
            raise RuntimeError(
                "The organizer dataset could not be fetched or verified. "
                "Place the original v1.1 ZIP in the application root or ask the organizer "
                "for permitted deployment access. Raw files are intentionally excluded from Git."
            ) from exc
    return target

if __name__ == "__main__":
    print(f"Dataset ready at {ensure_dataset()}")
