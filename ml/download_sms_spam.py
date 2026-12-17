"""Download the public UCI SMS Spam Collection into the repository data folder.

Source: https://archive.ics.uci.edu/dataset/228/sms+spam+collection
Citation: Almeida, T.A., Gomez Hidalgo, J.M., Yamakami, A. (2011),
"Contributions to the Study of SMS Spam Filtering: New Collection and Results",
Proceedings of the 2011 ACM Symposium on Document Engineering (ACM DOCENG'11).
"""

from __future__ import annotations

import argparse
import io
import urllib.request
import zipfile
from pathlib import Path


DATASET_URL = "https://archive.ics.uci.edu/static/public/228/sms+spam+collection.zip"
DEFAULT_DATA_PATH = Path("ml/data/sms_spam/SMSSpamCollection")
ARCHIVE_MEMBER = "SMSSpamCollection"


def download_dataset(destination: Path = DEFAULT_DATA_PATH, url: str = DATASET_URL) -> Path:
    """Download and extract SMSSpamCollection to ``destination`` if not present."""

    if destination.is_file() and destination.stat().st_size > 0:
        return destination
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - fixed public URL
        payload = response.read()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        with archive.open(ARCHIVE_MEMBER) as member:
            destination.write_bytes(member.read())
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the UCI SMS Spam Collection.")
    parser.add_argument("--destination", type=Path, default=DEFAULT_DATA_PATH)
    arguments = parser.parse_args()
    path = download_dataset(arguments.destination)
    print(f"Dataset ready: {path}")


if __name__ == "__main__":
    main()
