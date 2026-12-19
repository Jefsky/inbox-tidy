# 案例 3：撤回保护、过期计划拒绝与越界拦截

## 任务

验证「整理 → 撤回」全链路的安全闸门：撤回遇到目标被改/原位置被占要整体拒绝；
撤回成功后文件原样恢复、新建目录清理；过期的计划执行被拒绝；源目录不能越出工作区。

## 输入

`inputs/inbox/`：`a.pdf`（`%PDF-1.7 alpha`）、`b.png`（`png-bytes`）、`c.xlsx`（`xlsx-bytes`）。

## 步骤与预期结果

1. `plan(source_dir="inbox")` → `p-0001`（移动 3）
2. `apply(plan_id="p-0001")` → `b-0001`，文件移动到 `organized/inbox/<类别>/`
3. 模拟用户改动已移动的 `organized/inbox/documents/a.pdf`
4. `undo(batch_id="b-0001")` → **拒绝**，报错含「修改」，任何文件不动
5. 把 `a.pdf` 的内容改回原样
6. 在 `inbox/a.pdf` 原位置放一个新文件（占用）
7. `undo(batch_id="b-0001")` → **拒绝**，报错含「原位置」，任何文件不动
8. 删除占位文件 `inbox/a.pdf`
9. `undo(batch_id="b-0001")` → **成功**，恢复 3 个文件；`organized/` 下执行时新建的目录被清理
10. `history(limit=5)` → `p-0001` 与 `b-0001` 均为 `undone`
11. 再次 `undo(batch_id="b-0001")` → **拒绝**（已经撤回过了）
12. 再次 `apply(plan_id="p-0001")` → **拒绝**（已撤回的计划不能重复执行）
13. 重新 `plan(source_dir="inbox")` → `p-0002`
14. 模拟用户在生成计划后修改 `inbox/a.pdf`
15. `apply(plan_id="p-0002")` → **拒绝**，报错含「已过期」，不移动任何文件、不创建目标目录
16. `history(limit=5)` → `p-0002` 仍为 `planned`，批次只有 `b-0001 [undone]`
17. `plan(source_dir="../outside")` → **拒绝**，报错含「工作区」（路径越界）
18. `plan(source_dir=".")` → **拒绝**，报错含「目标目录不能位于源目录内部」（默认目标 `organized/files` 位于源目录内）
