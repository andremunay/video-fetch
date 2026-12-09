"""Render the Video Fetch logo SVG to the MSIX and Store PNG assets.

Uses the Playwright Chromium from the README setup. Run from the repository root:

    py -3 scripts/render-logo.py
"""

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "docs" / "logo" / "video-fetch-logo.svg"

# Output path relative to the repository root, and its square size in pixels.
OUTPUTS = (
    ("packaging/windows/Assets/Square150x150Logo.png", 150),
    ("packaging/windows/Assets/Square44x44Logo.png", 44),
    ("packaging/windows/Assets/StoreLogo.png", 50),
    ("docs/logo/video-fetch-logo-300.png", 300),
)


def render(source: Path, outputs=OUTPUTS, root: Path = REPO) -> list[Path]:
    svg = source.read_text(encoding="utf-8")
    written = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for relative, size in outputs:
                page = browser.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
                page.set_content(
                    "<!DOCTYPE html><style>html,body{margin:0;background:transparent}"
                    f"svg{{display:block;width:{size}px;height:{size}px}}</style>{svg}"
                )
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(target), omit_background=True, clip={"x": 0, "y": 0, "width": size, "height": size})
                page.close()
                written.append(target)
        finally:
            browser.close()
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, default=SOURCE)
    args = parser.parse_args()
    for path in render(args.source):
        print(path.relative_to(REPO))


if __name__ == "__main__":
    main()
