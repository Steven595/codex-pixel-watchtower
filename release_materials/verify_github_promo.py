"""Playwright smoke check for the public GitHub project promo pages."""
from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright


REPO = "https://github.com/Steven595/codex-pixel-watchtower"
RELEASE = REPO + "/releases/tag/v1.0.1"
OUTPUT = Path(__file__).resolve().parent / "screenshots" / "playwright-verification"


def image_report(locator):
    return locator.evaluate_all("""images => images.map(image => ({
      alt: image.alt,
      width: image.naturalWidth,
      height: image.naturalHeight,
      visible: image.getBoundingClientRect().width > 0 &&
               image.getBoundingClientRect().height > 0
    }))""")


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1100},
                                      device_scale_factor=1)
        page = context.new_page()
        page.goto(REPO, wait_until="domcontentloaded", timeout=60_000)
        # GitHub may render repository README previews in an ARTICLE and
        # file/release previews with different wrapper tags. The shared class
        # is stable across all three surfaces.
        readme = page.locator(".markdown-body").first
        readme.wait_for(state="visible", timeout=60_000)
        page.wait_for_function("""() => {
          const images = [...document.querySelectorAll('article.markdown-body img')];
          return images.length >= 5 && images.every(image => image.complete && image.naturalWidth > 0);
        }""", timeout=60_000)
        gallery_images = readme.locator("table img")
        gallery_alts = gallery_images.evaluate_all("els => els.map(image => image.alt)")
        if len(gallery_alts) != 4 or any(not alt for alt in gallery_alts):
            raise AssertionError(f"README should show four labeled preview images in a compact gallery: {gallery_alts!r}")
        links = readme.locator("a").evaluate_all(
            "els => els.map(a => ({text: a.innerText, href: a.href}))")
        feature_link = next((item for item in links
                             if "功能说明逐项列出" in item["text"]), None)
        feature_url = feature_link["href"] if feature_link else None
        if not feature_url:
            raise AssertionError("README is missing the feature guide link")
        list_items = readme.locator("li").all_text_contents()
        if any("**" in item for item in list_items):
            raise AssertionError("README feature labels expose raw Markdown emphasis")
        homepage_title = readme.locator("h1").first.inner_text()
        if "Codex 像素哨塔" not in homepage_title:
            raise AssertionError(f"README title is not rendered in Chinese: {homepage_title!r}")
        report["homepage"] = {
            "url": page.url,
            "title": page.title(),
            "heading": homepage_title,
            "images": image_report(readme.locator("img")),
            "gallery_images": gallery_alts,
            "feature_link": feature_url,
            "summary_items": len(list_items),
            "preview_screenshot": str((OUTPUT / "github-homepage.png").relative_to(OUTPUT.parents[1])),
        }
        page.screenshot(path=str(OUTPUT / "github-homepage.png"), full_page=True)

        page.goto(feature_url, wait_until="domcontentloaded", timeout=60_000)
        guide = page.locator(".markdown-body").first
        guide.wait_for(state="visible", timeout=60_000)
        feature_rows = guide.locator("table tbody tr").count()
        guide_text = guide.inner_text()
        if feature_rows != 72 or "截图总数：45" not in guide_text:
            raise AssertionError(f"Feature guide mismatch: rows={feature_rows}")
        report["feature_guide"] = {
            "url": page.url,
            "feature_rows": feature_rows,
            "screenshot_count_listed": 45,
            "png_links": guide.locator('a[href$=".png"]').count(),
        }
        page.screenshot(path=str(OUTPUT / "github-feature-guide.png"), full_page=True)

        page.goto(RELEASE, wait_until="domcontentloaded", timeout=60_000)
        release = page.locator(".markdown-body").first
        release.wait_for(state="visible", timeout=60_000)
        page.wait_for_function("""() => {
          const images = [...document.querySelectorAll('.markdown-body img')];
          return images.length === 4 && images.every(image => image.complete && image.naturalWidth > 0);
        }""", timeout=60_000)
        release_title = release.locator("h1").first.inner_text()
        if "????" in release_title or "像素哨塔" not in release_title:
            raise AssertionError(f"Release title is not rendered in Chinese: {release_title!r}")
        body_text = release.inner_text()
        if "45 张" not in body_text or "72 项" not in body_text:
            raise AssertionError("Release body does not explain the full screenshot/feature catalogue")
        report["release"] = {
            "url": page.url,
            "title": release_title,
            "images": image_report(release.locator("img")),
            "contains_feature_count": "72 项" in body_text,
            "contains_full_screenshot_count": "45 张" in body_text,
            "preview_screenshot": str((OUTPUT / "github-release.png").relative_to(OUTPUT.parents[1])),
        }
        page.screenshot(path=str(OUTPUT / "github-release.png"), full_page=True)
        context.close()
        browser.close()

    report_path = OUTPUT / "verification.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "homepage_loaded_images": len(report["homepage"]["images"]),
        "guide_feature_rows": report["feature_guide"]["feature_rows"],
        "guide_screenshot_links": report["feature_guide"]["png_links"],
        "release_loaded_images": len(report["release"]["images"]),
        "verified_title": "Codex project pages render in Chinese",
        "proof": str(report_path),
    }, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
