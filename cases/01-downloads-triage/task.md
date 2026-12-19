# 案例 1：下载文件夹分类整理（含重复文件与未知类型）

## 任务

QwenPaw 工作区里的 `downloads/` 文件夹堆满了下载文件，请整理成按类别归档：
把普通文件按类型移动到 `organized/downloads/<类别>/`，内容相同的重复文件留在原位，
系统/临时文件忽略，子文件夹不递归。

## 输入

`inputs/downloads/` 共 10 个文件 + 1 个子文件夹（其中顶层 9 个普通文件，子文件夹内 1 个）：

| 文件 | 内容特征 | 预期 |
| --- | --- | --- |
| `发票_2026Q4.pdf` | `%PDF-` 开头 | 移动到 `documents/` |
| `旧发票.pdf` | 与 `发票_2026Q4.pdf` 字节完全相同 | 重复，跳过并留在原位 |
| `旅行照片.png` | PNG 文件头 | 移动到 `images/` |
| `预算表.xlsx` | `PK` 开头 | 移动到 `spreadsheets/` |
| `mystery.bin` | 扩展名未知，但文件头是 PNG | 按文件头识别为 `images/` |
| `notes.xyz` | 扩展名未知，纯文本 | 归入 `others/` |
| `.DS_Store`、`Thumbs.db` | 系统文件 | 忽略，留在原位 |
| `big.zip.part` | 下载临时文件（`.part`） | 忽略，留在原位 |
| `nested/inner.pdf` | 子文件夹内 | 不扫描、不移动 |

## 步骤

1. `inbox_tidy_plan(source_dir="downloads")` → 生成计划 `p-0001`，不移动任何文件
2. `inbox_tidy_apply(plan_id="p-0001")` → 执行计划，批次 `b-0001`
3. `inbox_tidy_history(limit=5)` → 核对计划与批次状态

## 预期结果

- 计划：顶层计入 9 个普通文件，其中计划移动 5、重复跳过 1、忽略 3（`.DS_Store`、`Thumbs.db`、`big.zip.part`）；
- 移动结果：`documents/发票_2026Q4.pdf`、`images/旅行照片.png`、`images/mystery.bin`、
  `spreadsheets/预算表.xlsx`、`others/notes.xyz`；
- `旧发票.pdf`、`.DS_Store`、`Thumbs.db`、`big.zip.part`、`nested/inner.pdf` 均留在原位；
- 历史记录：计划 `p-0001` 为 `applied`，批次 `b-0001` 为 `applied`、已移动 5/5。
