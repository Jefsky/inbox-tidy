# -*- coding: utf-8 -*-
"""Host integration tests using the real QwenPaw public SDK PluginTestHost.

Run with a Python interpreter that has QwenPaw installed:
    python -m unittest tests.test_plugin_host -v
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from qwenpaw.plugins.testing import PluginTestHost
except Exception:  # pragma: no cover - plain python without QwenPaw
    PluginTestHost = None

TOOLS = (
    "inbox_tidy_plan",
    "inbox_tidy_apply",
    "inbox_tidy_undo",
    "inbox_tidy_history",
)


def write(path: Path, data: bytes | str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    return path


def text_of(result) -> str:
    return "".join(block.text for block in result.content)


@unittest.skipIf(PluginTestHost is None, "QwenPaw runtime is not installed in this interpreter")
class PluginHostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="inbox-tidy-host-")).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def workspace(self, workspace_id: str = "test") -> Path:
        return self.tmp / "workspaces" / workspace_id

    async def test_tools_registered(self):
        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            tools = await host.available_tools()
            for name in TOOLS:
                self.assertIn(name, tools)

    async def test_plan_apply_undo_via_tools(self):
        ws = self.workspace()
        write(ws / "inbox" / "发票.pdf", b"%PDF-1.7 invoice")
        write(ws / "inbox" / "截图.png", b"\x89PNG\r\n\x1a\n" + b"1" * 20)
        write(ws / "inbox" / "旧合同.pdf", b"%PDF-1.7 invoice")
        write(ws / "inbox" / "未知.xyz", b"plain text")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            await host.available_tools(workspace_id="test")

            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox"})
            self.assertFalse(result.is_error, text_of(result))
            text = text_of(result)
            self.assertIn("p-0001", text)
            self.assertIn("尚未移动任何文件", text)
            self.assertIn("计划移动 3", text)
            self.assertIn("重复跳过 1", text)
            self.assertIn(str(ws / "organized" / "inbox"), text)
            self.assertTrue((ws / "inbox" / "发票.pdf").is_file())
            self.assertFalse((ws / "organized").exists())

            result = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-0001"})
            self.assertFalse(result.is_error, text_of(result))
            self.assertIn("移动 3 个文件", text_of(result))
            self.assertEqual((ws / "organized" / "inbox" / "documents" / "发票.pdf").read_bytes(), b"%PDF-1.7 invoice")
            self.assertTrue((ws / "organized" / "inbox" / "images" / "截图.png").is_file())
            self.assertTrue((ws / "organized" / "inbox" / "others" / "未知.xyz").is_file())
            self.assertFalse((ws / "inbox" / "发票.pdf").exists())
            self.assertTrue((ws / "inbox" / "旧合同.pdf").is_file())

            again = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-0001"})
            self.assertFalse(again.is_error, text_of(again))
            self.assertIn("已经执行过", text_of(again))
            self.assertTrue((ws / "organized" / "inbox" / "documents" / "发票.pdf").is_file())

            history = await host.call_tool("inbox_tidy_history", {})
            self.assertFalse(history.is_error, text_of(history))
            history_text = text_of(history)
            self.assertIn("p-0001 [applied]", history_text)
            self.assertIn("b-0001 [applied]", history_text)
            self.assertIn("已移动 3/3", history_text)

            undo = await host.call_tool("inbox_tidy_undo", {})
            self.assertFalse(undo.is_error, text_of(undo))
            self.assertIn("恢复 3 个文件", text_of(undo))
            for name in ("发票.pdf", "截图.png", "旧合同.pdf", "未知.xyz"):
                self.assertTrue((ws / "inbox" / name).is_file(), name)
            self.assertEqual((ws / "inbox" / "发票.pdf").read_bytes(), b"%PDF-1.7 invoice")
            self.assertFalse((ws / "organized" / "inbox").exists())

            history = await host.call_tool("inbox_tidy_history", {"limit": 5})
            self.assertIn("p-0001 [undone]", text_of(history))
            self.assertIn("b-0001 [undone]", text_of(history))

    async def test_validation_and_escape_errors(self):
        ws = self.workspace()
        write(ws / "inbox" / "a.pdf", b"%PDF-1.7 a")
        write(self.tmp / "outside" / "secret.txt", "top secret")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            await host.available_tools(workspace_id="test")

            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "missing"})
            self.assertTrue(result.is_error)
            self.assertIn("源目录不存在", text_of(result))

            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "../outside"})
            self.assertTrue(result.is_error)
            self.assertIn("工作区", text_of(result))

            result = await host.call_tool(
                "inbox_tidy_plan",
                {"source_dir": str(self.tmp / "outside")},
            )
            self.assertTrue(result.is_error)
            self.assertIn("工作区", text_of(result))

            with self.assertRaises(Exception) as layout_ctx:
                await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox", "layout": "year"})
            self.assertIn("year", str(layout_ctx.exception))

            result = await host.call_tool(
                "inbox_tidy_plan",
                {"source_dir": "inbox", "rules": {"../evil": [".log"]}},
            )
            self.assertTrue(result.is_error)
            self.assertIn("类别名不合法", text_of(result))

            result = await host.call_tool("inbox_tidy_plan", {"source_dir": ""})
            self.assertTrue(result.is_error)
            self.assertIn("source_dir", text_of(result))

            result = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-9999"})
            self.assertTrue(result.is_error)
            self.assertIn("未知的计划编号", text_of(result))

            result = await host.call_tool("inbox_tidy_undo", {})
            self.assertTrue(result.is_error)
            self.assertIn("没有可撤回", text_of(result))

            with self.assertRaises(Exception) as limit_ctx:
                await host.call_tool("inbox_tidy_history", {"limit": 0})
            self.assertIn("minimum", str(limit_ctx.exception))

            self.assertTrue((self.tmp / "outside" / "secret.txt").is_file())
            self.assertFalse((self.tmp / "outside" / "organized").exists())

    async def test_month_layout_rules_and_workspace_isolation(self):
        alpha = self.workspace("alpha")
        beta = self.workspace("beta")
        stamp = datetime(2026, 10, 15, 12, 0, 0).timestamp()
        for name, data in (
            ("oct.pdf", b"%PDF-1.7 oct"),
            ("server.log", "log line"),
            ("design.psd", "psd bytes"),
        ):
            path = write(alpha / "inbox" / name, data)
            os.utime(path, (stamp, stamp))
        write(beta / "inbox" / "notes.txt", "beta notes")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            await host.available_tools(workspace_id="alpha")
            await host.available_tools(workspace_id="beta")

            result = await host.call_tool(
                "inbox_tidy_plan",
                {
                    "source_dir": "inbox",
                    "layout": "month",
                    "rules": {"Logs": [".log"], "design": [".psd"]},
                },
                workspace_id="alpha",
            )
            self.assertFalse(result.is_error, text_of(result))
            text = text_of(result)
            self.assertIn("p-0001", text)
            self.assertIn("logs/2026-10/server.log", text)
            self.assertIn("design/2026-10/design.psd", text)
            self.assertIn("documents/2026-10/oct.pdf", text)

            result = await host.call_tool(
                "inbox_tidy_apply",
                {"plan_id": "p-0001"},
                workspace_id="alpha",
            )
            self.assertFalse(result.is_error, text_of(result))
            self.assertTrue((alpha / "organized" / "inbox" / "logs" / "2026-10" / "server.log").is_file())
            self.assertTrue((alpha / "organized" / "inbox" / "design" / "2026-10" / "design.psd").is_file())
            self.assertTrue((alpha / "organized" / "inbox" / "documents" / "2026-10" / "oct.pdf").is_file())

            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox"}, workspace_id="beta")
            self.assertFalse(result.is_error, text_of(result))
            self.assertIn("p-0001", text_of(result))  # independent per-workspace state
            result = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-0001"}, workspace_id="beta")
            self.assertFalse(result.is_error, text_of(result))
            self.assertTrue((beta / "organized" / "inbox" / "documents" / "notes.txt").is_file())
            self.assertFalse((beta / "inbox" / "notes.txt").exists())

            alpha_history = text_of(await host.call_tool("inbox_tidy_history", {}, workspace_id="alpha"))
            self.assertIn(str(alpha), alpha_history)
            self.assertNotIn(str(beta), alpha_history)

    async def test_stale_plan_rejected_via_tool(self):
        ws = self.workspace()
        source = write(ws / "inbox" / "report.pdf", b"%PDF-1.7 original")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            await host.available_tools(workspace_id="test")
            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox"})
            self.assertFalse(result.is_error, text_of(result))

            source.write_bytes(b"%PDF-1.7 edited by user")
            result = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-0001"})
            self.assertTrue(result.is_error)
            self.assertIn("已过期", text_of(result))
            self.assertTrue(source.is_file())
            self.assertFalse((ws / "organized").exists())

            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox"})
            self.assertFalse(result.is_error, text_of(result))
            self.assertIn("p-0002", text_of(result))
            result = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-0002"})
            self.assertFalse(result.is_error, text_of(result))
            self.assertEqual(
                (ws / "organized" / "inbox" / "documents" / "report.pdf").read_bytes(),
                b"%PDF-1.7 edited by user",
            )


    async def test_lock_released_after_failed_calls(self):
        ws = self.workspace()
        write(ws / "inbox" / "a.pdf", b"%PDF-1.7 a")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            await host.available_tools(workspace_id="test")
            bad_apply = await host.call_tool("inbox_tidy_apply", {"plan_id": "p-9999"})
            self.assertTrue(bad_apply.is_error)
            bad_undo = await host.call_tool("inbox_tidy_undo", {})
            self.assertTrue(bad_undo.is_error)
            result = await host.call_tool("inbox_tidy_plan", {"source_dir": "inbox"})
            self.assertFalse(result.is_error, text_of(result))
            self.assertIn("p-0001", text_of(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
