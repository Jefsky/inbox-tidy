# -*- coding: utf-8 -*-
"""Inbox Tidy plugin entry: four tools over the deterministic core engine."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager

from qwenpaw.plugins import PluginContext, SDKAccessError, SDKError
from qwenpaw.plugins.tools import ToolContext, ToolResult, ToolSpec

import core

STATE_FILE = "state.json"
STATE_LOCK_FILE = "state.lock"
TOOL_NAMES = (
    "inbox_tidy_plan",
    "inbox_tidy_apply",
    "inbox_tidy_undo",
    "inbox_tidy_history",
)


def _string_arg(arguments: dict, key: str, *, required: bool = False, default: str = "") -> str:
    value = arguments.get(key, default)
    if value is None:
        value = default
    if not isinstance(value, str):
        raise core.TidyError(f"参数 {key} 必须是字符串")
    value = value.strip()
    if required and not value:
        raise core.TidyError(f"缺少必填参数：{key}")
    return value


class Plugin:
    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    @asynccontextmanager
    async def _serialized(self, call: ToolContext):
        """Serialize state access in-process and across processes (per-workspace lock file)."""
        async with self._locks[call.workspace_id]:
            call.workspace_ops.directory
            lock = core.WorkspaceLock(call.storage.path(STATE_LOCK_FILE))
            await asyncio.to_thread(lock.acquire)
            try:
                yield
            finally:
                await asyncio.to_thread(lock.release)

    @staticmethod
    async def _resolve(call: ToolContext, path_text: str, label: str):
        try:
            return await call.workspace_ops.resolve_path(path_text)
        except SDKAccessError as exc:
            raise core.TidyError(
                f"{label} 必须位于当前工作区内：{path_text}（{exc}）",
            ) from exc

    @staticmethod
    def _load_state(call: ToolContext) -> dict:
        return core.load_state(call.storage.read_json(STATE_FILE, None))

    @staticmethod
    def _persister(call: ToolContext):
        def persist(state: dict) -> None:
            call.storage.write_json(STATE_FILE, state)

        return persist

    async def plan(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            source_text = _string_arg(arguments, "source_dir", required=True)
            dest_text = _string_arg(arguments, "dest_dir")
            layout = _string_arg(arguments, "layout", default="category") or "category"
            rules = arguments.get("rules")
            async with self._serialized(call):
                source = await self._resolve(call, source_text, "source_dir")
                if not dest_text:
                    dest_text = f"organized/{source.name or 'files'}"
                dest = await self._resolve(call, dest_text, "dest_dir")
                state = self._load_state(call)
                state, plan = core.plan_files(
                    state,
                    source_dir=source,
                    dest_dir=dest,
                    layout=layout,
                    rules=rules,
                )
                await call.storage.awrite_json(STATE_FILE, state)
            call.logger.info(
                "Inbox Tidy plan created",
                fields={
                    "plan_id": plan["plan_id"],
                    "workspace_id": call.workspace_id,
                    "move": plan["summary"]["move"],
                    "skip_duplicate": plan["summary"]["skip_duplicate"],
                    "ignored": plan["summary"]["ignored"],
                },
            )
            return ToolResult.text(core.format_plan(plan))
        except core.TidyError as exc:
            return ToolResult.text(str(exc), is_error=True)
        except SDKError as exc:
            return ToolResult.text(f"工作区访问被拒绝：{exc}", is_error=True)
        except OSError as exc:
            return ToolResult.text(f"读取文件失败：{exc}", is_error=True)

    async def apply(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            plan_id = _string_arg(arguments, "plan_id", required=True)
            async with self._serialized(call):
                state = self._load_state(call)
                state, outcome = core.apply_plan(
                    state,
                    plan_id,
                    persist=self._persister(call),
                )
            call.logger.info(
                "Inbox Tidy plan applied",
                fields={
                    "plan_id": plan_id,
                    "batch_id": outcome.get("batch_id"),
                    "workspace_id": call.workspace_id,
                    "moved": outcome.get("moved"),
                    "already_applied": outcome.get("already_applied"),
                },
            )
            return ToolResult.text(outcome["message"])
        except core.TidyError as exc:
            return ToolResult.text(str(exc), is_error=True)
        except SDKError as exc:
            return ToolResult.text(f"工作区访问被拒绝：{exc}", is_error=True)
        except OSError as exc:
            return ToolResult.text(f"文件操作失败：{exc}", is_error=True)

    async def undo(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            batch_id = _string_arg(arguments, "batch_id") or None
            async with self._serialized(call):
                state = self._load_state(call)
                state, outcome = core.undo_batch(
                    state,
                    batch_id,
                    persist=self._persister(call),
                )
            call.logger.info(
                "Inbox Tidy batch undone",
                fields={
                    "batch_id": outcome.get("batch_id"),
                    "plan_id": outcome.get("plan_id"),
                    "workspace_id": call.workspace_id,
                    "restored": outcome.get("restored"),
                },
            )
            return ToolResult.text(outcome["message"])
        except core.TidyError as exc:
            return ToolResult.text(str(exc), is_error=True)
        except SDKError as exc:
            return ToolResult.text(f"工作区访问被拒绝：{exc}", is_error=True)
        except OSError as exc:
            return ToolResult.text(f"文件操作失败：{exc}", is_error=True)

    async def history(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            limit = arguments.get("limit", 10)
            if limit is None:
                limit = 10
            if isinstance(limit, bool) or not isinstance(limit, int):
                raise core.TidyError("参数 limit 必须是 1 到 50 之间的整数")
            async with self._serialized(call):
                state = self._load_state(call)
                report = core.list_history(state, limit)
            return ToolResult.text(core.format_history(report))
        except core.TidyError as exc:
            return ToolResult.text(str(exc), is_error=True)
        except SDKError as exc:
            return ToolResult.text(f"工作区访问被拒绝：{exc}", is_error=True)
        except OSError as exc:
            return ToolResult.text(f"读取记录失败：{exc}", is_error=True)

    def register(self, context: PluginContext) -> None:
        context.register_tool(
            ToolSpec(
                name="inbox_tidy_plan",
                description=(
                    "扫描当前 QwenPaw 工作区内某个文件夹的顶层文件，生成整理计划（只读，不移动任何文件）。"
                    "按扩展名/文件头分类到 documents、images、spreadsheets、presentations、archives、"
                    "installers、audio、video、code、ebooks、others；SHA-256 相同的重复文件跳过并留在原位；"
                    "目标重名自动改名（如 合同 (2).pdf）。"
                    "先调用它生成计划并把计划展示给用户，用户明确确认后再调用 inbox_tidy_apply。"
                ),
                handler=self.plan,
                input_schema={
                    "type": "object",
                    "properties": {
                        "source_dir": {
                            "type": "string",
                            "description": "要整理的文件夹（相对工作区，如 downloads；仅扫描顶层文件，不递归子文件夹）",
                        },
                        "dest_dir": {
                            "type": "string",
                            "description": "整理到的目标文件夹（相对工作区）；不填默认为 organized/<源文件夹名>",
                        },
                        "layout": {
                            "type": "string",
                            "enum": ["category", "month"],
                            "description": "category=按类别分目录（默认）；month=类别/YYYY-MM（按文件修改时间）",
                        },
                        "rules": {
                            "type": "object",
                            "description": "自定义规则：{类别名: ['.扩展名', ...]}，会扩展或覆盖默认分类",
                            "additionalProperties": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                    },
                    "required": ["source_dir"],
                    "additionalProperties": False,
                },
                enabled=True,
                tool_type="file",
                timeout=120,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="inbox_tidy_apply",
                description=(
                    "执行 inbox_tidy_plan 生成的整理计划（按 plan_id）并移动文件。"
                    "执行前会校验每个源文件的大小、修改时间、SHA-256 以及目标位置，任何一项冲突都会整体拒绝并提示重新生成计划。"
                    "同一 plan_id 重复调用是幂等的，不会重复移动；已撤回的计划不能再次执行，需要重新 plan。"
                    "仅在用户明确确认计划后调用。"
                ),
                handler=self.apply,
                input_schema={
                    "type": "object",
                    "properties": {
                        "plan_id": {
                            "type": "string",
                            "description": "inbox_tidy_plan 返回的计划编号，例如 p-0001",
                        },
                    },
                    "required": ["plan_id"],
                    "additionalProperties": False,
                },
                enabled=True,
                tool_type="file",
                timeout=120,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="inbox_tidy_undo",
                description=(
                    "撤回一次整理批次（默认最近一次未撤回的批次），把已移动的文件恢复原位并清理执行时新建的空目录。"
                    "若目标文件被修改、丢失或原位置被占用，会整体拒绝且不改动任何文件。"
                ),
                handler=self.undo,
                input_schema={
                    "type": "object",
                    "properties": {
                        "batch_id": {
                            "type": "string",
                            "description": "要撤回的批次编号（如 b-0001）；不填则撤回最近一次批次",
                        },
                    },
                    "additionalProperties": False,
                },
                enabled=True,
                tool_type="file",
                timeout=120,
            ),
        )
        context.register_tool(
            ToolSpec(
                name="inbox_tidy_history",
                description="查看当前工作区最近的整理计划与执行批次（只读），用于核对 plan_id、batch_id 与状态。",
                handler=self.history,
                input_schema={
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 50,
                            "description": "最多返回多少条记录，默认 10",
                        },
                    },
                    "additionalProperties": False,
                },
                enabled=True,
                tool_type="file",
                timeout=30,
            ),
        )


plugin = Plugin()
