from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BISON_JSON = PROJECT_ROOT / "bison.json"
SYNC_SCRIPT = Path(__file__).resolve().with_name("sync_version.py")

INDEX_URLS = [
    "https://ftp.gnu.org/gnu/bison/",
    "https://mirrors.kernel.org/gnu/bison/",
]
TARBALL_RE = re.compile(r"^bison-(\d+(?:\.\d+)*)\.tar\.xz$")


class _HrefParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hrefs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            for name, value in attrs:
                if name == "href" and value:
                    self.hrefs.append(value)


def _version_key(version: str) -> tuple[int, ...]:
    parts = [int(part) for part in version.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _fetch_index(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "bison-bin-updater"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8")


def find_latest_version(index_urls: list[str]) -> str:
    last_error: Exception | None = None
    for url in index_urls:
        try:
            html = _fetch_index(url)
        except (urllib.error.URLError, TimeoutError) as exc:
            print(f"Failed to fetch {url}: {exc}", file=sys.stderr)
            last_error = exc
            continue

        parser = _HrefParser()
        parser.feed(html)
        versions = {
            match.group(1) for href in parser.hrefs if (match := TARBALL_RE.match(href))
        }
        if versions:
            return max(versions, key=_version_key)

        last_error = RuntimeError(f"No bison tarballs found in {url}")

    raise RuntimeError("Could not determine latest bison version") from last_error


def _set_output(key: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as f:
            f.write(f"{key}={value}\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--version",
        help="Override detected upstream version (for manual test runs)",
    )
    args = parser.parse_args()

    current = json.loads(BISON_JSON.read_text(encoding="utf-8"))["version"]
    latest = args.version or find_latest_version(INDEX_URLS)

    if _version_key(latest) <= _version_key(current):
        print(f"Up to date: current {current}, upstream latest {latest}")
        _set_output("updated", "false")
        return 0

    print(f"New upstream version found: {current} -> {latest}")
    BISON_JSON.write_text(
        json.dumps({"version": latest}, indent=2) + "\n", encoding="utf-8"
    )
    subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--reset-build"],
        cwd=PROJECT_ROOT,
        check=True,
    )
    _set_output("updated", "true")
    _set_output("version", latest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
