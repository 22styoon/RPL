"""Source fingerprints and saved case report lookup."""

import json
from hashlib import sha256


def source_records(root, case):
    return {
        path.relative_to(root).as_posix(): {
            "sha256": sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size,
        }
        for path in case.inputs
    }


def current_report_path(root, output, case, case_id):
    directory = output / "reports" / case_id
    page = directory / "index.html"
    if not page.is_file():
        return None
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(manifest, dict) and manifest.get("source_files") == source_records(root, case):
        return page
    return None
