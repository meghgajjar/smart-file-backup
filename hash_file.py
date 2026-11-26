import argparse
import hashlib
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:
        while chunk := file.read(64 * 1024):
            digest.update(chunk)

    return digest.hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Print a file's SHA-256 hash.")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()

    try:
        print(sha256_file(args.path))
    except OSError as error:
        parser.error(str(error))
