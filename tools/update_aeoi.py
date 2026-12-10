"""Fetch the latest AEOI catalogue and record its source commit."""

from __future__ import annotations

import json
import re
import urllib.request
from pathlib import Path

REPOSITORY = "awesome-spectral-indices/awesome-earth-observation-instruments"
CATALOGUE = "catalogue/catalogue.json"
FOLDER = (
    Path(__file__).resolve().parents[1]
    / "python/taco/extensions/_builtin/instrument/aeoi"
)


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        content: bytes = response.read()
    return content


def main() -> None:
    # Fetch the catalogue by commit so its contents match the recorded source.
    commits = json.loads(
        fetch(
            f"https://api.github.com/repos/{REPOSITORY}/commits?path={CATALOGUE}&per_page=1"
        )
    )
    sha, date = commits[0]["sha"], commits[0]["commit"]["committer"]["date"][:10]
    content = fetch(f"https://github.com/{REPOSITORY}/raw/{sha}/{CATALOGUE}")
    data = json.loads(content)
    if not isinstance(data, dict) or not isinstance(data.get("instruments"), dict):
        raise SystemExit("unexpected catalogue layout; nothing was replaced")
    readme = FOLDER / "README.md"
    text = readme.read_text(encoding="utf-8")
    text, versions = re.subn(
        r"^- Version: .*$", f"- Version: {data['version']}", text, flags=re.MULTILINE
    )
    text, commits_named = re.subn(
        r"^- Commit: .*$", f"- Commit: {sha[:12]} ({date})", text, flags=re.MULTILINE
    )
    if versions != 1 or commits_named != 1:
        raise SystemExit(
            "README.md needs one Version and one Commit line; no files were updated"
        )
    (FOLDER / "catalogue.json").write_bytes(content)
    (FOLDER / "source.json").write_text(
        json.dumps({"commit": sha, "date": date}, indent=2) + "\n", encoding="utf-8"
    )
    readme.write_text(text, encoding="utf-8")
    print(
        f"Updated {data['name']} {data['version']} at {sha[:12]} with {len(data['instruments'])} instruments"
    )
    print(
        "Run python -m pytest python/tests/test_extension_instrument.py python/tests/test_extension_schemas.py"
    )


if __name__ == "__main__":
    main()
