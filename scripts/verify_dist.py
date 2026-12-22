# -*- coding: utf-8 -*-
"""Verify the built zip: unzip, run the official checker, run a PluginTestHost smoke test.

Requires a Python interpreter that has QwenPaw installed (the same one used
for ``python -m qwenpaw.plugins.check``).
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def extract_zip(archive: Path, target: Path) -> Path:
    with zipfile.ZipFile(archive) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise SystemExit(f"corrupt zip member: {bad}")
        zf.extractall(target)
    plugin_dirs = [path.parent for path in target.rglob("plugin.json")]
    if len(plugin_dirs) != 1:
        raise SystemExit(f"expected one plugin.json in zip, found {len(plugin_dirs)}")
    return plugin_dirs[0]


def run_checker(plugin_dir: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "qwenpaw.plugins.check", str(plugin_dir), "--runtime"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(plugin_dir.parent),
    )
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"checker output is not JSON: {exc}\n{proc.stdout[:500]}\n{proc.stderr[:500]}")
    return report


def text_of(result) -> str:
    return "".join(block.text for block in result.content)


async def smoke(plugin_dir: Path, host_root: Path) -> None:
    from qwenpaw.plugins.testing import PluginTestHost

    workspace = host_root / "workspaces" / "test"
    inbox = workspace / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / "a-report.pdf").write_bytes(b"%PDF-1.7 report")
    (inbox / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"1" * 16)
    (inbox / "z-copy.pdf").write_bytes(b"%PDF-1.7 report")

    async with PluginTestHost(host_root) as host:
        await host.load(plugin_dir)
        tools = await host.available_tools(workspace_id="test")
        for expected in ("inbox_tidy_plan", "inbox_tidy_apply", "inbox_tidy_undo", "inbox_tidy_history"):
            if expected not in tools:
                raise SystemExit(f"tool not registered: {expected}")

        result = await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox"})
        if result.is_error or "p-0001" not in text_of(result):
            raise SystemExit(f"plan failed: {text_of(result)}")

        result = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-0001"})
        if result.is_error or "移动 2 个文件" not in text_of(result):
            raise SystemExit(f"apply failed: {text_of(result)}")
        moved = workspace / "organized" / "inbox" / "documents" / "a-report.pdf"
        if not moved.is_file() or not (inbox / "z-copy.pdf").is_file():
            raise SystemExit("apply result tree is wrong")

        result = await host.call_tool("inbox_tidy_undo", {})
        if result.is_error or "恢复 2 个文件" not in text_of(result):
            raise SystemExit(f"undo failed: {text_of(result)}")
        if not (inbox / "a-report.pdf").is_file() or (workspace / "organized" / "inbox").exists():
            raise SystemExit("undo result tree is wrong")

        escape = await host.call_tool("inbox_tidy_plan", {"source_dir": "../outside"})
        if not escape.is_error:
            raise SystemExit("workspace escape was not rejected")

    print("host smoke: PASS (4 tools, plan -> apply -> undo, escape rejected)")


def main() -> int:
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    archive = ROOT / "dist" / f"{manifest['id']}-{manifest['version']}.zip"
    if not archive.is_file():
        print(f"missing archive: {archive} (run scripts/build_zip.py first)")
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="inbox-tidy-dist-")).resolve()
    try:
        extracted = extract_zip(archive, tmp / "extracted")
        report = run_checker(extracted)
        print(
            "checker: ok={ok} runtime_checked={rt} compatibility={compat} findings={findings}".format(
                ok=report.get("ok"),
                rt=report.get("runtime_checked"),
                compat=report.get("compatibility"),
                findings=report.get("findings"),
            ),
        )
        if not report.get("ok") or not report.get("runtime_checked") or report.get("compatibility") != "compatible":
            return 1
        asyncio.run(smoke(extracted, tmp / "host"))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
