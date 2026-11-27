"""Playwright smoke check for the public GitHub project promo pages."""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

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


def open_markdown(page, url):
    """Open a GitHub Markdown view, tolerating transient preview delays."""
    last_error = None
    for attempt in range(3):
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        try:
            body = page.locator(".markdown-body").first
            body.wait_for(state="visible", timeout=20_000)
            return body
        except Exception as error:
            last_error = error
            page.wait_for_timeout(1500 * (attempt + 1))
    raise AssertionError(f"GitHub Markdown preview did not render: {url}") from last_error


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 1100},
                                      device_scale_factor=1)
        page = context.new_page()
        # GitHub may render repository README previews in an ARTICLE and
        # file/release previews with different wrapper tags. The shared class
        # is stable across all three surfaces.
        readme = open_markdown(page, REPO)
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

        guide = open_markdown(page, feature_url)
        feature_rows = guide.locator("table tbody tr").count()
        guide_text = guide.inner_text()
        if feature_rows != 72 or "截图总数：45" not in guide_text:
            raise AssertionError(f"Feature guide mismatch: rows={feature_rows}")
        row_screenshot_counts = guide.locator("table tbody tr").evaluate_all(
            "rows => rows.map(row => row.querySelectorAll('a[href$=\".png\"]').length)")
        if len(row_screenshot_counts) != feature_rows or any(count == 0 for count in row_screenshot_counts):
            raise AssertionError("At least one listed feature has no linked runtime screenshot")
        png_links = guide.locator('a[href$=".png"]').evaluate_all("els => els.map(a => a.href)")
        unique_png_links = list(dict.fromkeys(png_links))
        if len(unique_png_links) != 45:
            raise AssertionError(f"Expected 45 unique screenshots, found {len(unique_png_links)}")

        # Fetch the PNG bytes through GitHub's raw host. The rendered blob page
        # is HTML; the raw endpoint lets this check verify that every linked
        # screenshot exists and is actually a PNG without launching 45 tabs.
        checked_pngs = []
        for link in unique_png_links:
            parsed = urlparse(link)
            repo_path = parsed.path.split("/blob/", 1)[-1]
            raw_url = f"https://raw.githubusercontent.com/Steven595/codex-pixel-watchtower/{repo_path}"
            response = None
            for attempt in range(3):
                response = context.request.get(raw_url, timeout=60_000)
                if response.status == 200:
                    break
                page.wait_for_timeout(1000 * (attempt + 1))
            payload = response.body()
            content_type = response.headers.get("content-type", "").lower()
            if response.status != 200 or not content_type.startswith("image/png") or not payload.startswith(b"\x89PNG\r\n\x1a\n"):
                raise AssertionError(f"Screenshot failed PNG check: {link} (HTTP {response.status}, {content_type})")
            checked_pngs.append(link)
        report["feature_guide"] = {
            "url": page.url,
            "feature_rows": feature_rows,
            "screenshot_count_listed": 45,
            "png_links": guide.locator('a[href$=".png"]').count(),
            "features_without_screenshots": sum(count == 0 for count in row_screenshot_counts),
            "unique_png_files_verified": len(checked_pngs),
        }
        page.screenshot(path=str(OUTPUT / "github-feature-guide.png"), full_page=True)

        release = open_markdown(page, RELEASE)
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
        "features_without_screenshots": report["feature_guide"]["features_without_screenshots"],
        "unique_png_files_verified": report["feature_guide"]["unique_png_files_verified"],
        "release_loaded_images": len(report["release"]["images"]),
        "verified_title": "Codex project pages render in Chinese",
        "proof": str(report_path),
    }, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
