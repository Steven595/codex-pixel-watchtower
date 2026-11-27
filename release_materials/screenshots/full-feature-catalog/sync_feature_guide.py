"""Embed the generated per-feature screenshot matrix in the project guide."""
from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
CATALOG = Path(__file__).resolve().parent
index = next(path for path in CATALOG.glob("*.md") if path.stat().st_size > 10_000)
content = index.read_text(encoding="utf-8")
content = content.replace(
    "[`capture_catalog.py`](capture_catalog.py)",
    "[`capture_catalog.py`](../release_materials/screenshots/full-feature-catalog/capture_catalog.py)")
content = content.replace(
    "[`screenshots.json`](screenshots.json)",
    "[`screenshots.json`](../release_materials/screenshots/full-feature-catalog/screenshots.json)")
content = re.sub(r"\]\(<([^<>]+\.png)>\)",
                 r"](../release_materials/screenshots/full-feature-catalog/\1)", content)
content = content.replace("`python capture_catalog.py`",
                          "`python release_materials/screenshots/full-feature-catalog/capture_catalog.py`")
content = content.replace("`python build_feature_index.py`",
                          "`python release_materials/screenshots/full-feature-catalog/build_feature_index.py`")
content = content.replace(
    "`python release_materials/screenshots/full-feature-catalog/build_feature_index.py`。",
    "`python release_materials/screenshots/full-feature-catalog/build_feature_index.py`; "
    "then run `python release_materials/screenshots/full-feature-catalog/sync_feature_guide.py`.")
content = content.replace("`python sync_feature_guide.py`",
                          "`python release_materials/screenshots/full-feature-catalog/sync_feature_guide.py`")

doc_candidates = list((ROOT / "docs").glob("*.md"))
guide = max(doc_candidates, key=lambda path: path.stat().st_size)
guide.write_text(content, encoding="utf-8")
print(f"Updated {guide.relative_to(ROOT)} from {index.relative_to(ROOT)}")
