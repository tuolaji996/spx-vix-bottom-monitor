#!/usr/bin/env python3
"""Build a flat, fresh-install ZIP for shared PHP hosting."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
WEBAPP = ROOT / "webapp"
RUNTIME_FILES = (
    "AI-SETUP.md", "API-FAQ.md", "VERSION", "api.php", "composer.json",
    "config.example.php", "cron.php", "index.html", "install.php",
    "spx-chart.css", "spx-chart.js", "lib/admin.php", "lib/ai.php",
    "lib/backup.php", "lib/engine.php", "lib/install_text.php",
    "lib/level_store.php", "lib/schwab.php", "lib/update.php",
)


def add_file(archive, path, name):
    entry = ZipInfo.from_file(path, name)
    entry.create_system = 3
    entry.external_attr = 0o100644 << 16
    archive.writestr(entry, path.read_bytes(), compress_type=ZIP_DEFLATED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("spx-monitor-php.zip"))
    args = parser.parse_args()
    prompt = ROOT / "SPX-VIX-Bottom-Detection-Prompt.md"
    with ZipFile(args.output, "w", ZIP_DEFLATED) as archive:
        for filename in RUNTIME_FILES:
            add_file(archive, WEBAPP / filename, filename)
        add_file(archive, prompt, prompt.name)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
