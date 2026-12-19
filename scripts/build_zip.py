# -*- coding: utf-8 -*-
"""Build the marketplace zip for Inbox Tidy (plugin runtime files only)."""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ("plugin.json", "main.py", "core.py", "README.md", "LICENSE")


def main() -> int:
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    plugin_id = manifest["id"]
    out_dir = ROOT / "dist"
    out_dir.mkdir(exist_ok=True)
    archive = out_dir / f"{plugin_id}-{version}.zip"

    missing = [name for name in INCLUDE if not (ROOT / name).is_file()]
    if missing:
        print("missing files:", missing)
        return 1

    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in INCLUDE:
            zf.write(ROOT / name, arcname=f"{plugin_id}/{name}")

    data = archive.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    print(f"built {archive.relative_to(ROOT).as_posix()} ({len(data)} bytes)")
    print(f"sha256 {digest}")
    with zipfile.ZipFile(archive) as zf:
        for item in zf.infolist():
            print(f"  {item.filename}  {item.file_size} bytes")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
