# 发布与验收清单（真实环境门禁）

按顺序逐项打勾。离线自检全部通过后才进入打包与发布步骤。

## A. 离线门禁（上传前）

- [x] `cd inbox-tidy && PYTHONUTF8=1 python -m unittest discover -s tests -v` → 纯标准库环境 22 个核心测试通过、5 个宿主测试自动跳过（`Ran 27 tests OK (skipped=5)`，2026-12-19 实测）
- [x] `PYTHONUTF8=1 PYTHONIOENCODING=utf-8 D:/Tools/qwenpaw-venv/Scripts/python.exe -m unittest tests.test_plugin_host -v` → 5 个 `PluginTestHost` 集成测试通过（`Ran 5 tests OK`，2026-12-19 实测）
- [x] 官方检查 `python -m qwenpaw.plugins.check <inbox-tidy 绝对路径> --runtime`（在插件目录之外执行）→ `ok=true`、`runtime_checked=true`、`compatibility=compatible`、`findings=[]`、`lifecycle_checks=[load:passed, activation:passed, cleanup:passed]`（2026-12-19 实测）
- [x] `PYTHONUTF8=1 python scripts/verify_cases.py` → `3/3 PASS`（连续运行结果一致，2026-12-19 实测）
- [x] 目录无临时产物：`scripts/_gen_cases.py` 已删除；无 `__pycache__` 进入发布包（`.gitignore` 排除）

## B. 打包门禁

- [x] `PYTHONUTF8=1 python scripts/build_zip.py` → `dist/inbox-tidy-1.0.0.zip`（只含 `plugin.json`、`main.py`、`core.py`、`README.md`、`LICENSE` 5 个文件）
- [x] `PYTHONUTF8=1 PYTHONIOENCODING=utf-8 D:/Tools/qwenpaw-venv/Scripts/python.exe scripts/verify_dist.py` → 解压发布 zip → 官方检查 `ok=True runtime_checked=True compatibility=compatible findings=[]` → `host smoke: PASS (4 tools, plan -> apply -> undo, escape rejected)`（2026-12-19 实测）

## C. 真实 QwenPaw 2.3.1 端到端门禁——2026-12-19 实测

环境：Windows 11 + QwenPaw 2.3.1 独立 venv（`D:\Tools\qwenpaw-venv`，Python 3.13.5）+ `D:\Tools\qwenpaw-home` + SDK 1.2.0 + 模型 `modelscope/Qwen/Qwen3.8-Flash-Next`。`qwenpaw app` 监听 `127.0.0.1:8088`，通过 `/api/console/chat`（SSE，`X-Agent-Id: privacy-review`，`approval_level: AUTO`）用自然语言真实对话。

### C.0 安装

- [x] `qwenpaw plugin install <inbox-tidy 源码目录>` → `Copied plugin 'inbox-tidy' to D:\Tools\qwenpaw-home\plugins\inbox-tidy`、`Plugin 'Inbox Tidy · 收件箱整理' installed successfully!`；`qwenpaw plugin list` / `plugin info inbox-tidy` 可查到（v1.0.0、author Jefsky、backend entry main.py）
- [x] 启动 `qwenpaw app` 后日志显示 4 个工具写入各 Agent 配置：`inbox_tidy_plan`、`inbox_tidy_apply`、`inbox_tidy_undo`、`inbox_tidy_history`（`Wrote tool 'inbox_tidy_*' into agent 'privacy-review' config` 等）
- [x] 插件状态按工作区隔离落盘：`D:\Tools\qwenpaw-home\plugin-data\inbox-tidy\workspaces\<workspace 哈希>\state.json`

### C.1 测试夹具

在 `privacy-review` 工作区新建 `e2e-inbox/`（10 个文件 + 1 个子目录）：

| 文件 | 内容 | 预期 |
| --- | --- | --- |
| `发票_2026Q4.pdf` | `%PDF-1.7 invoice 2026 Q4` | 移动 → `documents/` |
| `旧发票.pdf` | 与 `发票_2026Q4.pdf` 字节相同 | SHA-256 重复，跳过留原位 |
| `旅行照片.png` | PNG 文件头 | 移动 → `images/` |
| `mystery.bin` | 扩展名 `.bin`，但文件头是 PNG | 按文件头移动 → `images/` |
| `预算表.xlsx` | `PK` 开头 | 移动 → `spreadsheets/` |
| `.DS_Store`、`Thumbs.db`、`big.zip.part` | 系统 / 临时文件 | 忽略留原位 |
| `nested/inner.pdf` | 子目录内文件 | 不扫描、不移动 |

### C.2 四轮自然语言对话实测

原始 SSE 在 `D:\Tools\e2e\plugin_turn1.sse` ~ `plugin_turn4.sse`。

| # | 发送给 Agent 的话 | Agent 调用的工具 | 实测结果 | 磁盘核对 |
|---|---|---|---|---|
| 1 | 「请帮我整理工作区里的 e2e-inbox 文件夹（按类别放到 e2e-organized/e2e-inbox）。先只生成整理计划给我看，不要执行移动。」 | `inbox_tidy_plan(source_dir="e2e-inbox", dest_dir="e2e-organized/e2e-inbox")`（另用只读 `ls`、`xxd` 检查目录和 `mystery.bin` 文件头） | 返回「已生成整理计划 p-0001（尚未移动任何文件）」：扫描 8、计划移动 4、重复跳过 1、忽略 3；按类别 images 2 / documents 1 / spreadsheets 1；`mystery.bin → images/mystery.bin`；`旧发票.pdf` 与 `发票_2026Q4.pdf` 内容相同保留原位。回答里列出计划表并等待确认 | `e2e-organized/` 不存在，`e2e-inbox/` 10 个文件 + `nested/` 全部原样未动 |
| 2 | 「确认，请执行刚才生成的计划 p-0001。」 | `inbox_tidy_apply(plan_id="p-0001")`（另用只读 `find` 核对） | 返回「已按计划 p-0001 完成整理（批次 b-0001）：移动 4 个文件，重复跳过 1 个」 | `e2e-organized/e2e-inbox/documents/发票_2026Q4.pdf`（25 B）、`images/mystery.bin`（36 B）、`images/旅行照片.png`（48 B）、`spreadsheets/预算表.xlsx`（40 B）；`e2e-inbox/` 剩 `旧发票.pdf`、`.DS_Store`、`Thumbs.db`、`big.zip.part`、`nested/inner.pdf` |
| 3 | 「我想反悔了，请撤回刚才的整理批次，让文件回到原位。」 | `inbox_tidy_undo(batch_id="b-0001")`（另用只读 `find` 核对） | 返回「已撤回批次 b-0001：恢复 4 个文件到原位置，执行时新建的空目录已清理。」 | 4 个文件回到 `e2e-inbox/` 原位、字节一致；`e2e-organized/` 整个目录已不存在 |
| 4 | 「请查看一下整理记录（历史）。」 | `inbox_tidy_history(limit=10)` | 计划 `p-0001 [undone]`（移动 4，重复 1，忽略 3）；批次 `b-0001 [undone]`（对应 p-0001，已移动 4/4，重复跳过 1） | 与 `state.json` 一致；与磁盘现状（所有文件在原位）一致 |

### C.3 发现与注意事项

1. **安装即用**：`qwenpaw plugin install <本地目录>` 会把插件复制到 `qwenpaw-home/plugins/inbox-tidy`；应用启动时自动把 4 个工具写入各 Agent 配置，无需在 WebUI 再手动启用。
2. **Agent 会额外用只读 shell 命令做交叉核对**：第 1 轮用 `ls`/`xxd` 复核目录与 PNG 魔数，第 2、3 轮用 `find` 复核结果树；均为只读操作，结论与插件返回一致，没有手工移动/删除/覆盖任何文件。
3. **Agent 回答里有一处口头偏差**：第 3 轮回答末尾说「旧 plan_id 也可复用，只要源文件没有变化」——引擎实际行为是已撤回（`undone`）的计划不能再 `apply`，必须重新 `plan`（见案例 3 第 12 步与 README 安全闸门说明）。已把「已撤回的计划不能再次执行，需要重新 plan」补进 `inbox_tidy_apply` 的工具描述，核心逻辑未改；补完后重跑了 A、B 全部门禁并 `--force` 重装到本机 QwenPaw。
4. **非递归与忽略项符合设计**：`nested/inner.pdf`、系统文件、`.part` 临时文件都留在原位；Agent 在回答中主动说明了 `nested/` 不在本次范围内。
5. **日志无错误**：整轮 E2E 期间 `app_plugin.log` 中 `Traceback` / `ERROR` 计数为 0。
6. **测试夹具已清理**：E2E 结束后删除了 `privacy-review` 工作区里我创建的 `e2e-inbox/` 与 `plugin-data/inbox-tidy` 下的测试状态；SSE 原始记录保留在 `D:\Tools\e2e\` 供复核（临时产物，可删）。

## D. 发布与提交门禁——2026-12-19 完成

- [x] GitHub 仓库 `https://github.com/Jefsky/inbox-tidy` 创建并推送（公开；提交 `da6f603` 为发布时 tip）
- [x] AgentScope 插件市场发布 `dist/inbox-tidy-1.0.0.zip`（23198 字节，sha256 `2abf229cad064ac07e0dd6a94919797a310e422574f4601336ed065d893f6e67`）并通过安全扫描：公开详情页 `https://platform.agentscope.io/plugins/inbox-tidy`，页面显示 `Passed platform security check`、`Scanned files 5`、`V1.0.0`、`Compatible with QwenPaw 2.0`、`Safe`；市场列表 `/plugins` 已收录
- [x] AgentScope 社区（Plugin 标签）发布介绍帖：`https://platform.agentscope.io/community/articles/e58a22bcb360ff51c18a8cba91c74613`（类型 `Development Sharing`，标签 `Plugin`，关联插件 Inbox Tidy，GitHub 字段 `https://github.com/Jefsky/inbox-tidy`；`?tag=plugin&sort=latest` 列表可检索到）
- [x] 比赛提交表单选择 Plugin Track 并提交：标题 `Inbox Tidy · 收件箱整理`，方向 `Tool integration and workflow automation`，作品链接 `https://platform.agentscope.io/plugins/inbox-tidy`，社区帖链接见上，附件 `reproducible-cases.md`（9KB）；提示 `Entry submitted`，刷新后 `All (4)`、`Plugin Track (1)`、`Agent Card Track (3)`
- [x] 提交时间 2026-12-19，早于 2027-01-12 23:59（UTC+8）
- 备注：市场首次校验因 `qwenpaw_version.max = 3.0.0` 被拒（`max 主版本须为 1 或 2`），改 `2.99.0` 后重跑 A/B 门禁并重新上传成功；社区正文因富文本编辑器限制，案例表格改为等价的要点列表，`verify_cases.py` 期望输出代码块去掉了 `#` 注释行，其余与 `docs/community-post.md` 一致
