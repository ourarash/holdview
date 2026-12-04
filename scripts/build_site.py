"""Build Holdview's static website into an output directory for GitHub Pages."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SITE = REPO / "site"

LANDING_IMAGES = (
    "hero-market.png", "hero-market-dark.png",
    "ai-bull-bear.png", "ai-bull-bear-dark.png",
    "ticker-chart-light.png", "ticker-chart-dark.png",
    "home-dashboard-light.png", "home-dashboard-dark.png",
    "portfolio-overview-light.png", "portfolio-overview-dark.png",
    "lots-tax-light.png", "lots-tax-dark.png",
    "pretrade-check-light.png", "pretrade-check-dark.png",
    "research-pdf-light.png", "research-pdf-dark.png",
    "claims-tracker-light.png", "claims-tracker-dark.png",
    "review-passes-light.png", "review-passes-dark.png",
    "agents-group-light.png", "agents-group-dark.png",
    "journal-entries-light.png", "journal-entries-dark.png",
    "phone-remote-light.png", "phone-remote-dark.png",
)


def build_site(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name in ("index.html", "landing.css", "install.sh"):
        shutil.copyfile(SITE / name, out / name)
    fonts_src = SITE / "fonts"
    if fonts_src.is_dir():
        shutil.copytree(fonts_src, out / "fonts", dirs_exist_ok=True)
    images_out = out / "images"
    images_out.mkdir(exist_ok=True)
    for name in LANDING_IMAGES:
        shutil.copyfile(REPO / "docs" / "images" / name, images_out / name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Output folder for the static site.")
    args = parser.parse_args(argv)
    build_site(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
