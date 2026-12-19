# 社区介绍帖

> 状态：已发布（2026-12-19）。
> - 实际标题（备选 1 的缩短版）：`做了个收件箱整理插件 Inbox Tidy：先给计划，你点头才移动，反悔一键撤回`
> - 链接：https://platform.agentscope.io/community/articles/e58a22bcb360ff51c18a8cba91c74613
> - 表单设置：文章类型 `Development Sharing`；标签 `Plugin`；关联插件 `Inbox Tidy · 收件箱整理`；GitHub 仓库字段填 `https://github.com/Jefsky/inbox-tidy`
> - 正文与下方草稿的差异（受社区富文本编辑器限制）：案例表格改为等价的三条要点列表；`verify_cases.py` 期望输出代码块去掉了 `#` 注释行；验证结果里新增一条"AgentScope 插件市场安全校验通过（Scanned files 5）"；文末链接改为 插件市场 / GitHub / 授权 三条。
> - 原始备选标题：

---

**正文：**

大家好，我参加了 QwenPaw 开发大赛 Plugin 赛道（方向：工具集成 / 工作流自动化），作品是 **Inbox Tidy · 收件箱整理**。

## 它解决什么问题

工作区里的 `downloads/`、`inbox/` 过几天就堆满：PDF、截图、表格、压缩包、重复下载的副本、不知道扩展名的文件。让 Agent 直接"把这些整理一下"，很容易出三种事故：

- 计划外多移了一个文件；
- 同名文件被覆盖，旧版本没了；
- 移完发现分错类，想反悔却没有回头路。

Inbox Tidy 把整理拆成四步，每一步都由人确认：

```text
inbox_tidy_plan    只读扫描，生成整理计划（不移动任何文件）
inbox_tidy_apply   按 plan_id 执行，逐文件落账本
inbox_tidy_undo    按批次撤回，文件原样回原位并清掉新建空目录
inbox_tidy_history 查看计划与批次记录
```

对话里直接说「帮我把 downloads 整理一下」即可：Agent 先调 `inbox_tidy_plan` 把每个文件的新位置、重复跳过项、重名改名项列出来，你确认后才调 `inbox_tidy_apply`。

## 动手之前先想清楚的几个安全闸门

- **执行前逐个校验**：源文件还在不在、大小 / 修改时间 / SHA-256 是否和计划时一致、目标位置是否已被占用、路径是否还在工作区内。任何一项对不上，整批拒绝，一个文件都不移动，也不创建目标目录。
- **重复文件只跳过、不删除**：SHA-256 完全相同的文件，按文件名排序保留第一个移动，其余留在原位，计划里注明与谁重复。
- **重名自动改名，绝不覆盖**：`合同.pdf` → `合同 (2).pdf`、`合同 (3).pdf`……目标位置已有文件一个字节都不动。
- **撤回前也全量校验**：目标文件被改过 / 丢了、原位置被占了，整批拒绝并列出冲突项，绝不半途丢文件；撤回只清理「执行该批次时新建的」空目录。
- **出错有账本**：每个文件移动后立即把批次记录落盘；中途遇到权限或磁盘错误会停在安全位置，返回批次号和已移动数量，已完成部分仍可撤回。
- **路径不越界**：所有路径通过 QwenPaw 工作区 `resolve_path` 解析并二次校验，拒绝 `../` 逃逸和工作区外绝对路径。
- **设计边界**：只整理指定文件夹的顶层文件，不递归子文件夹；不删除、不覆盖、不跟随符号链接；不联网、不上传文件名或内容。

## 分类和布局

- **11 类默认分类**：documents、images、spreadsheets、presentations、archives、installers、audio、video、code、ebooks、others；扩展名未知时嗅探文件头（`%PDF-`、PNG / JPEG / GIF、`PK`、`ID3` 等）。
- **两种布局**：`category`（`类别/文件名`）或 `month`（`类别/YYYY-MM/文件名`，按修改时间分月）。
- **自定义规则**：`rules={"Logs": [".log"], "design": [".psd"]}` 会归一化类别名并优先于默认规则。
- **忽略项**：`.` 开头的隐藏文件、`~$` Office 临时文件、`Thumbs.db` / `desktop.ini`、`.tmp/.part/.crdownload` 等未下载完文件、符号链接、子文件夹。

## 工程细节

- QwenPaw 公共 SDK 1.2.0，`type=tool` 插件，capabilities：`tools`、`storage`、`logging`；零第三方依赖，只用 Python 标准库，纯本地。
- 状态（计划数、批次账本）保存在插件按工作区隔离的 `storage`（`state.json`），不同工作区互不影响；存储坏掉最坏只丢历史记录，不影响磁盘文件。
- `apply` 对同一 `plan_id` 幂等；已撤回的计划不能再次执行，需要重新 `plan`。
- 核心逻辑（分类、计划、冲突、过期、撤回、部分失败、历史）与宿主封装分离，纯核心 22 个单元测试，真实宿主 `PluginTestHost` 5 个集成测试。

## 3 个可复现案例

| 案例 | 覆盖场景 | 关键预期 | 实测 |
|---|---|---|---|
| 01-downloads-triage | 下载文件夹分类、SHA-256 重复跳过、文件头识别、忽略系统/临时文件、不递归 | 扫描 9、移动 5、重复跳过 1、忽略 3；`mystery.bin` 按 PNG 文件头进 `images/` | PASS（3 步） |
| 02-month-rules-conflict | 月份布局、自定义规则（`logs` / `design`）、目标重名自动改名、不覆盖已有旧文件 | 移动 4；`合同.pdf → documents/2026-10/合同 (2).pdf`；旧合同字节不变 | PASS（3 步） |
| 03-undo-guards | 撤回失败保护（目标被改 / 原位置被占）、撤回成功并清理新建目录、过期计划拒绝、越界与嵌套来源拒绝 | 被改/被占时整批拒绝；撤回恢复 3 个文件；过期计划报「已过期」；`../outside` 报「工作区」 | PASS（18 步） |

一键复现（仓库根目录，纯标准库，无需安装 QwenPaw）：

```bash
PYTHONUTF8=1 python scripts/verify_cases.py
# [1/3] PASS 01-downloads-triage (3 steps)
# [2/3] PASS 02-month-rules-conflict (3 steps)
# [3/3] PASS 03-undo-guards (18 steps)
# 3/3 PASS
```

## 验证结果（本机实测）

- 核心单元测试 22 个通过；`PluginTestHost` 集成测试 5 个通过（工具注册、plan→apply→undo 全链路、月份布局 + 自定义规则、工作区隔离、过期计划拒绝、越界拒绝）。
- 官方检查 `python -m qwenpaw.plugins.check ./inbox-tidy --runtime`：`ok=true`、`compatibility=compatible`、`runtime_checked=true`，生命周期 `load / activation / cleanup` 全部 passed，无 findings。
- 真实 QwenPaw 2.3.1 + `Qwen/Qwen3.8-Flash-Next` 对话：`qwenpaw plugin install` 安装后四轮自然语言走通「生成计划 → 确认执行 → 撤回 → 查历史」，计划 `p-0001` 扫描 8、移动 4、重复 1、忽略 3，执行批次 `b-0001`，撤回恢复 4 个文件并清理新建目录，历史显示 `p-0001` / `b-0001` 均为 `undone`。

## 怎么用

```bash
# 本地安装（需要 QwenPaw 2.x，本插件在 2.3.1 实测）
qwenpaw plugin install ./inbox-tidy
```

或在 AgentScope 插件市场搜索 **Inbox Tidy · 收件箱整理** 安装。

- GitHub：https://github.com/Jefsky/inbox-tidy
- 插件市场：https://platform.agentscope.io/plugins/inbox-tidy
- 授权：Apache License 2.0

## 适合谁

工作区里下载件越堆越多、又不想让 Agent 不经确认就动文件的 QwenPaw 用户。它不会帮你删文件，也不会替你覆盖旧版本——它只做一件事：把"整理"变成一份你看得懂的计划、一个可以撤回的批次。
