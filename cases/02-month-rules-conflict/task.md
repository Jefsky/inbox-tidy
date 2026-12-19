# 案例 2：按「类别/月份」归档 + 自定义规则 + 目标重名

## 任务

把 `inbox/` 里的文件按「类别/修改月份」整理到 `organized/inbox/`：
`.log` 归入自定义类别 `logs`，`.psd` 归入自定义类别 `design`，其余按默认分类；
目标目录里已有一份同名旧合同，不能覆盖它。

## 输入

`inputs/inbox/`（修改时间见 `mtimes.json`）与已有归档：

| 文件 | 修改时间 | 预期 |
| --- | --- | --- |
| `inbox/合同.pdf` | 2026-10-20 | `documents/2026-10/合同 (2).pdf`（重名自动改名） |
| `inbox/server.log` | 2026-10-15 | `logs/2026-10/server.log`（自定义规则） |
| `inbox/design.psd` | 2026-10-15 | `design/2026-10/design.psd`（自定义规则） |
| `inbox/nov.pdf` | 2026-11-05 | `documents/2026-11/nov.pdf` |
| `organized/inbox/documents/2026-10/合同.pdf` | — | 已有旧文件，保持内容不变 |

## 步骤

1. `inbox_tidy_plan(source_dir="inbox", layout="month", rules={"Logs": [".log"], "design": [".psd"]})`
   → 计划 `p-0001`；规则归一化为 `{"logs": [".log"], "design": [".psd"]}`
2. `inbox_tidy_apply(plan_id="p-0001")`
3. `inbox_tidy_history(limit=5)`

## 预期结果

- 计划：扫描 4、移动 4、重复 0、忽略 0；`by_category` 为 `design 1、documents 2、logs 1`；
- 冲突改名 1 项：`合同.pdf` → `organized/inbox/documents/2026-10/合同 (2).pdf`；
- 原有 `organized/inbox/documents/2026-10/合同.pdf` 字节不变（仍是旧合同）；
- 移动后按月份分目录：10 月 3 个文件、11 月 1 个文件；
- 历史记录：`p-0001` / `b-0001` 均为 `applied`，已移动 4/4。
