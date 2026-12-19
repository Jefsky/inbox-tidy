# 可复现案例（比赛提交格式）

三个案例均位于 `cases/`，每个目录含：

- `task.md` — 任务、输入、步骤与预期（自然语言说明）
- `steps.json` — 结构化步骤（工具名 + 参数），由 `scripts/verify_cases.py` 逐条执行
- `inputs/` — 初始工作区快照（文件与目录）；部分案例另有 `mtimes.json` 固定修改时间
- `expected.json` — 期望的逐步结果与最终文件树
- `actual.json` — 复现脚本生成的实测结果（含 `pass` 与 `mismatches`）

**统一复现命令（在仓库根目录执行，纯标准库，无需安装 QwenPaw）：**

```bash
PYTHONUTF8=1 python scripts/verify_cases.py
# 期望输出：
# [1/3] PASS 01-downloads-triage (3 steps)
# [2/3] PASS 02-month-rules-conflict (3 steps)
# [3/3] PASS 03-undo-guards (18 steps)
# 3/3 PASS
```

（Windows 上把 `python3` 换成 `python`；`PYTHONUTF8=1` 避免 GBK 终端输出中文乱码。）

校验内容：脚本把 `inputs/` 复制到全新临时工作区，按案例的 `mtimes.json` 设定修改时间，再用与插件相同的 `core.py` 引擎逐步执行 `steps.json`，把每一步结果与最终文件树同 `expected.json` 逐项比对（字典按子集比对，`message_contains` 检查提示文本包含的关键词），最后写出 `actual.json`。临时目录每次运行后删除，结果确定、可重复。

宿主封装层（参数校验、工作区路径解析、`is_error` 返回、工作区隔离、工具注册）由 `tests/test_plugin_host.py` 用 QwenPaw 官方 `PluginTestHost` 单独覆盖（5 个测试）；真实宿主对话见 [`deploy-checklist.md`](deploy-checklist.md) C 节。

环境要求：Python 3.9+（仅标准库，无第三方依赖、无网络、无模型调用）。`case 1` 的重复文件判定按文件名排序（`casefold`）取第一个为保留规范项，其余标记 `duplicate_of`。

---

## 案例 1：下载文件夹分类整理（含重复文件与未知类型）

### 任务

QwenPaw 工作区里的 `downloads/` 文件夹堆满了下载文件，整理成按类别归档：普通文件按类型移动到 `organized/downloads/<类别>/`，内容相同的重复文件留在原位，系统/临时文件忽略，子文件夹不递归。

### 输入

`cases/01-downloads-triage/inputs/downloads/`，共 10 个文件 + 1 个子文件夹（顶层 9 个普通文件，子文件夹内 1 个）：

| 文件 | 内容特征 | 预期 |
|---|---|---|
| `发票_2026Q4.pdf` | `%PDF-1.7 invoice 2026 Q4` | 移动到 `documents/` |
| `旧发票.pdf` | 与 `发票_2026Q4.pdf` 字节完全相同 | SHA-256 重复，跳过并留在原位 |
| `旅行照片.png` | PNG 文件头 + 数据 | 移动到 `images/` |
| `预算表.xlsx` | `PK\x03\x04` 开头 | 移动到 `spreadsheets/` |
| `mystery.bin` | 扩展名未知，但文件头是 PNG | 按文件头识别为 `images/` |
| `notes.xyz` | 扩展名未知，纯文本 | 归入 `others/` |
| `.DS_Store`、`Thumbs.db` | 系统文件 | 忽略，留在原位 |
| `big.zip.part` | 下载临时文件（`.part` 后缀） | 忽略，留在原位 |
| `nested/inner.pdf` | 子文件夹内 | 不扫描、不移动 |

### 步骤

1. `inbox_tidy_plan(source_dir="downloads")` → 生成计划 `p-0001`，不移动任何文件
2. `inbox_tidy_apply(plan_id="p-0001")` → 执行计划，批次 `b-0001`
3. `inbox_tidy_history(limit=5)` → 核对计划与批次状态

### 预期结果与实际（`expected.json` / `actual.json`）

- 计划：`plan_id = p-0001`，`status = planned`，`layout = category`，目标 `organized/downloads`；扫描 9、计划移动 5、重复跳过 1、忽略 3；`by_category = {images: 2, others: 1, documents: 1, spreadsheets: 1}`；无重名改名；提示含「尚未移动任何文件」与 `p-0001`。
- 重复项：`旧发票.pdf` 的 `duplicate_of = 发票_2026Q4.pdf`，不移动。
- 执行：`p-0001 → b-0001`，`moved = 5`、`skipped_duplicates = 1`、`already_applied = false`，计划状态 `applied`。
- 最终文件树：

```text
downloads/.DS_Store
downloads/Thumbs.db
downloads/big.zip.part
downloads/nested/inner.pdf
downloads/旧发票.pdf
organized/downloads/documents/发票_2026Q4.pdf
organized/downloads/images/mystery.bin
organized/downloads/images/旅行照片.png
organized/downloads/others/notes.xyz
organized/downloads/spreadsheets/预算表.xlsx
```

- 历史：计划 `p-0001 [applied]`（移动 5、重复 1、忽略 3），批次 `b-0001 [applied]`（已移动 5/5、重复跳过 1）。

---

## 案例 2：按「类别/月份」归档 + 自定义规则 + 目标重名

### 任务

把 `inbox/` 里的文件按「类别/修改月份」整理到 `organized/inbox/`：`.log` 归入自定义类别 `logs`，`.psd` 归入自定义类别 `design`，其余按默认分类；目标目录里已有一份同名旧合同，不能覆盖它。

### 输入

`cases/02-month-rules-conflict/inputs/`（修改时间见 `mtimes.json`）：

| 文件 | 修改时间（UTC） | 预期 |
|---|---|---|
| `inbox/合同.pdf` | 2026-10-20 | `documents/2026-10/合同 (2).pdf`（重名自动改名） |
| `inbox/server.log` | 2026-10-15 | `logs/2026-10/server.log`（自定义规则） |
| `inbox/design.psd` | 2026-10-15 | `design/2026-10/design.psd`（自定义规则） |
| `inbox/nov.pdf` | 2026-11-05 | `documents/2026-11/nov.pdf` |
| `organized/inbox/documents/2026-10/合同.pdf`（已有） | 2026-09-01 | 旧文件，保持字节不变 |

### 步骤

1. `inbox_tidy_plan(source_dir="inbox", layout="month", rules={"Logs": [".log"], "design": [".psd"]})` → 计划 `p-0001`；规则归一化为 `{"logs": [".log"], "design": [".psd"]}`（大写 `Logs` 规范为小写 `logs`）
2. `inbox_tidy_apply(plan_id="p-0001")`
3. `inbox_tidy_history(limit=5)`

### 预期结果与实际

- 计划：扫描 4、移动 4、重复 0、忽略 0；`by_category = {design: 1, documents: 2, logs: 1}`；`conflicts_renamed = [{name: "合同.pdf", dest: "organized/inbox/documents/2026-10/合同 (2).pdf"}]`。
- 各文件目标：`design.psd → design/2026-10/design.psd`；`nov.pdf → documents/2026-11/nov.pdf`；`server.log → logs/2026-10/server.log`；`合同.pdf → documents/2026-10/合同 (2).pdf`。
- 执行：`p-0001 → b-0001`，`moved = 4`、`skipped_duplicates = 0`，计划状态 `applied`。
- 最终文件树：

```text
organized/inbox/design/2026-10/design.psd
organized/inbox/documents/2026-10/合同 (2).pdf
organized/inbox/documents/2026-10/合同.pdf        ← 原有旧合同，字节未变
organized/inbox/documents/2026-11/nov.pdf
organized/inbox/logs/2026-10/server.log
```

- 历史：`p-0001` / `b-0001` 均为 `applied`，已移动 4/4。

---

## 案例 3：撤回保护、过期计划拒绝与越界拦截

### 任务

验证「整理 → 撤回」全链路的安全闸门：撤回遇到目标被改 / 原位置被占要整体拒绝；撤回成功后文件原样恢复、新建目录清理；过期的计划执行被拒绝；源目录不能越出工作区。

### 输入

`cases/03-undo-guards/inputs/inbox/`：

| 文件 | 内容 |
|---|---|
| `a.pdf` | `%PDF-1.7 alpha\n`（25 字节） |
| `b.png` | `png-bytes\n`（10 字节） |
| `c.xlsx` | `xlsx-bytes\n`（11 字节） |

### 步骤与预期结果（`steps.json` 共 18 步，`actual.json` 逐步对照）

| 步 | 动作 | 实测结果 |
|---|---|---|
| 1 | `plan(source_dir="inbox")` | `p-0001`，扫描 3、移动 3：`a.pdf → organized/inbox/documents/a.pdf`、`b.png → organized/inbox/images/b.png`、`c.xlsx → organized/inbox/spreadsheets/c.xlsx` |
| 2 | `apply(plan_id="p-0001")` | 批次 `b-0001`，移动 3，计划 `applied` |
| 3 | 模拟用户改动已移动的 `organized/inbox/documents/a.pdf` | 写入新内容（`write_file`） |
| 4 | `undo(batch_id="b-0001")` | **拒绝**：`无法撤回，未改动任何文件：- a.pdf：目标文件已被修改或在整理后被替换`；`b.png`、`c.xlsx` 仍留在目标位置 |
| 5–6 | 把 `a.pdf` 目标文件内容改回原样；在 `inbox/a.pdf` 原位置放一个新文件（占用） | 两次 `write_file` |
| 7 | `undo(batch_id="b-0001")` | **拒绝**：`无法撤回，未改动任何文件：- a.pdf：原位置已被占用（<workspace>/inbox/a.pdf）`（脚本把临时工作区路径归一化为 `<workspace>`） |
| 8 | 删除占位文件 `inbox/a.pdf` | `remove_file` |
| 9 | `undo(batch_id="b-0001")` | **成功**：「已撤回批次 b-0001：恢复 3 个文件到原位置，执行时新建的空目录已清理。」`restored = 3`；`organized/inbox` 下新建目录全部清理 |
| 10 | `history(limit=5)` | 计划 `p-0001 [undone]`，批次 `b-0001 [undone]`（已移动 3/3） |
| 11 | 再次 `undo(batch_id="b-0001")` | **拒绝**：`批次 b-0001 已经撤回过了。` |
| 12 | 再次 `apply(plan_id="p-0001")` | **拒绝**：已撤回的计划不能再次执行（报错含「已撤回」） |
| 13 | 重新 `plan(source_dir="inbox")` | `p-0002`（移动 3） |
| 14 | 模拟用户在生成计划后修改 `inbox/a.pdf` | `write_file` |
| 15 | `apply(plan_id="p-0002")` | **拒绝**：报错含「已过期」，不移动任何文件、不创建目标目录 |
| 16 | `history(limit=5)` | `p-0002` 仍为 `planned`；批次只有 `b-0001 [undone]` |
| 17 | `plan(source_dir="../outside")` | **拒绝**：`source_dir 必须位于当前工作区内：../outside`（路径越界） |
| 18 | `plan(source_dir=".")` | **拒绝**：目标目录不能位于源目录内部（默认目标 `organized/files` 落在工作区根内） |

最终文件树（`actual.json`）：

```text
inbox/a.pdf
inbox/b.png
inbox/c.xlsx
```

全部文件回到原位、字节与初始一致，`organized/` 目录不存在，工作区外未创建任何文件。
