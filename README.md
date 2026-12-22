# Inbox Tidy · 收件箱整理

> 给 QwenPaw 用的安全文件整理插件：先出计划，确认后再动手，每一步都能撤回。

QwenPaw 工作区里的 `downloads/`、`inbox/` 这类文件夹，过几天就堆满下载件：PDF、截图、表格、压缩包、安装包、重复下载的副本、不知道扩展名的文件。Inbox Tidy 帮你把它们按类型归到子目录里，**但不是一上来就移动**——它先生成一份只读的整理计划给你看，你确认后才执行；执行完还能一键撤回，文件原样回到原位。

## 功能特点

- **先计划、后执行、可撤回**：`plan`（只读）→ `apply`（按 `plan_id` 执行）→ `undo`（按批次恢复）→ `history`（核对记录）。
- **按扩展名 + 文件头双识别**：常见 11 类（文档 / 图片 / 表格 / 演示 / 压缩包 / 安装包 / 音频 / 视频 / 代码 / 电子书 / 其他）；扩展名未知时嗅探文件头（`%PDF-`、PNG / JPEG / GIF、`PK`、`ID3` 等）。
- **重复文件只跳过、不删除**：SHA-256 完全相同的文件，按文件名排序保留第一个移动，其余留在原位并在计划里注明与谁重复。
- **重名自动改名，绝不覆盖**：目标位置已有同名文件（或计划内多个文件撞名）时，改为 `合同 (2).pdf`、`合同 (3).pdf`……已有文件一个字节都不动；真正移动时也用不覆盖的原子操作（同盘 `rename` / `link`，跨盘 `O_EXCL` 独占创建），即使校验后有人抢先写入目标也不会被覆盖。
- **两种布局**：`category`（`类别/文件名`）或 `month`（`类别/YYYY-MM/文件名`，按修改时间分月）。
- **自定义规则**：`rules={"Logs": [".log"], "design": [".psd"]}` 可扩展或覆盖默认分类。
- **过期保护**：执行前逐个校验源文件的大小、修改时间、SHA-256 和目标位置；只要有一项对不上（计划后文件被改过、挪走了、目标被占了），整批拒绝、一个文件都不移动。
- **撤回全量校验**：撤回前逐项校验已移动文件的内容哈希和原位置是否空着；目标文件被改过或原位置被占用就整批拒绝，绝不半途丢文件。
- **同一工作区的操作串行执行**：`plan / apply / undo / history` 通过插件存储里的 `state.lock` 加操作系统文件锁（进程内再加 `asyncio.Lock`），跨进程并发调用排队等待，进程退出或崩溃时锁由操作系统自动释放。锁只约束本插件自己的调用；外部程序直接写入带来的变化，仍由逐项校验和不覆盖移动兜底。
- **出错有账本**：每个文件移动后立即落盘批次记录；中途遇到权限/磁盘错误会停在安全位置并报告已移动数量和批次号，仍可撤回已完成部分。
- **路径不越界**：所有路径通过 QwenPaw 工作区 `resolve_path` 解析，执行/撤回时二次校验：规范化父目录后确认仍在工作区内（工作区本身挂在符号链接或目录联接路径上也能正常工作），叶子节点按字面判断且绝不跟随符号链接，解析失败直接拒绝；每个文件移动或恢复前还会重新校验一次。
- **零第三方依赖**：只用 Python 标准库；不联网、不删文件、不覆盖文件；非递归，只整理指定文件夹的顶层文件。

## 工具

| 工具 | 作用 | 参数 |
| --- | --- | --- |
| `inbox_tidy_plan` | 扫描源文件夹并生成整理计划（只读，不移动文件） | `source_dir`（必填，相对工作区）、`dest_dir`（默认 `organized/<源文件夹名>`）、`layout`（`category` 默认 / `month`）、`rules`（自定义分类） |
| `inbox_tidy_apply` | 执行指定计划并移动文件（幂等） | `plan_id`（必填，如 `p-0001`） |
| `inbox_tidy_undo` | 撤回批次，恢复原位并清理新建空目录 | `batch_id`（可选，默认最近一次未撤回批次） |
| `inbox_tidy_history` | 查看计划与批次记录（只读） | `limit`（1–50，默认 10） |

所有工具都是 `file` 类型，受 QwenPaw 的插件启用状态与工具策略管理。状态（计划数、批次账本）保存在插件按工作区隔离的 `storage` 中（`state.json`），并发锁是同一目录下的 `state.lock`，不同工作区互不影响。

### 布局与分类

`layout="category"`（默认）：

```text
organized/downloads/
├── documents/      发票.pdf
├── images/         截图.png
├── spreadsheets/   预算表.xlsx
└── others/         notes.xyz
```

`layout="month"`（按修改时间分月）：

```text
organized/inbox/
└── documents/
    ├── 2026-10/合同.pdf
    └── 2026-11/nov.pdf
```

默认分类：

| 类别 | 扩展名（大小写不敏感） |
| --- | --- |
| `documents` | `.pdf .doc .docx .txt .md .rtf .odt .pages` |
| `images` | `.jpg .jpeg .png .gif .bmp .webp .tif .tiff .svg .heic` |
| `spreadsheets` | `.xls .xlsx .xlsm .csv .tsv .ods` |
| `presentations` | `.ppt .pptx .key .odp` |
| `archives` | `.zip .rar .7z .tar .gz .tgz .bz2 .xz` |
| `installers` | `.exe .msi .dmg .pkg .deb .rpm .apk` |
| `audio` | `.mp3 .wav .flac .aac .m4a .ogg` |
| `video` | `.mp4 .mov .avi .mkv .webm .wmv` |
| `code` | `.py .js .ts .tsx .jsx .json .html .css .sql .sh .bat .ps1 .yaml .yml .xml .ipynb` |
| `ebooks` | `.epub .mobi .azw3` |
| `others` | 以上都不匹配、文件头也认不出来的文件（含无扩展名） |

自定义 `rules` 的类别名会被规范化为小写（仅允许 `a-z`、`0-9`、`_`、`-`，最长 32 位）；扩展名写 `.log` 即可（全大写简写如 `LOG` 会自动补点并转小写）。自定义规则优先于默认规则，所以同名扩展名会按你的规则归类，也能把某扩展名改回 `documents` 等内置类别。

### 会被忽略的条目（留在原位，不动）

- 隐藏文件：以 `.` 开头（`.DS_Store` 等）
- Office 临时文件：以 `~$` 开头
- 系统文件：`Thumbs.db`、`desktop.ini`
- 未下载完/临时文件：`.tmp`、`.temp`、`.part`、`.partial`、`.crdownload`、`.download`
- 符号链接和其他非普通文件（不跟随链接，直接留在原位）
- 子文件夹（不递归扫描；子文件夹里的文件保持原样）

### 安全闸门

| 阶段 | 检查 | 失败时 |
| --- | --- | --- |
| 全部工具 | 同一工作区的调用先获取 `state.lock` 跨进程文件锁（进程内另有 `asyncio.Lock`），等待上限 30 秒 | 超时报「另一个整理操作正在进行」，不改任何状态 |
| `plan` | 源目录存在；源/目标不相等、不互相嵌套；规则合法；有可移动文件 | 报错，不写状态、不动文件 |
| `apply` | `plan_id` 存在且为 `planned`；每个源文件仍在、是普通文件、大小/修改时间/SHA-256 与计划一致；目标位置不存在；路径仍在工作区内（父目录规范化校验，叶子不跟随符号链接） | 整批拒绝并列出冲突项；不改动任何文件，不创建目标目录 |
| `apply` 执行中 | 每个文件移动前重新校验源/目标父目录仍在工作区内、源是普通文件；用不覆盖的原子操作移动（同盘 `rename` / `link` + `unlink`，跨盘 `O_EXCL` 复制）；逐个移动并即时写账本；目标父目录不可用/移动失败 | 停止，批次标记 `partial`（或 `failed`），返回批次号与已移动数量；`partial` 可用 `undo` 完整恢复 |
| `undo` | 批次未撤回；每个已移动文件仍在且 SHA-256 未被修改；原位置空闲；路径仍在工作区内（父目录规范化校验，叶子不跟随符号链接） | 整批拒绝并列出冲突项；不改动任何文件 |
| `undo` 执行中 | 每个文件恢复前重新校验源/目标父目录仍在工作区内、目标文件是普通文件；同样用不覆盖的原子操作恢复 | 立即停止并报错；已恢复的文件留在原位置，账本状态不变，可用 `history` 核对 |
| `history` | `limit` 为 1–50 整数 | 报错 |

补充说明：

- `state.lock` 是操作系统级文件锁（Windows `msvcrt.locking`，Linux/macOS `fcntl.flock`），由内核在进程退出或崩溃时自动释放，不会留下死锁。
- 锁只约束走本插件的调用（`plan / apply / undo / history`）；外部程序不守这把锁，它们直接改文件造成的变化会在 `apply` / `undo` 的逐项校验里被发现并整批拒绝，校验之后、移动之前的写入则由不覆盖的原子移动挡住。
- 同一个 `plan_id` 重复 `apply` 是幂等的，返回“已经执行过”，不会重复移动。
- 已撤回（`undone`）的计划不能再次 `apply`，需要重新 `plan`。
- 撤回后只清理**执行该批次时新建的**空目录；原本就存在或现在非空的目录保留不动。
- `source_dir` 传 `.`（工作区根目录）时默认目标 `organized/<工作区名>` 位于源目录内部，会被拒绝；请把要整理的文件夹放在工作区的子目录里（如 `inbox`、`downloads`）。

## 安装

### 方式一：QwenPaw CLI 本地安装（推荐用于复现）

```bash
# 需要 QwenPaw 2.x（本插件在 QwenPaw 2.3.1 实测）
qwenpaw plugin install ./inbox-tidy
```

目录内已包含 `plugin.json`、`main.py`、`core.py`、`README.md`、`LICENSE`。

### 方式二：AgentScope 插件市场

在 AgentScope 插件市场（Plugin Marketplace）搜索 **Inbox Tidy · 收件箱整理**，下载 `inbox-tidy-1.0.1.zip` 或直接安装；发布包内容与 GitHub 仓库根目录一致。

安装后在 QwenPaw 控制台的插件/工具页确认 4 个工具已启用：`inbox_tidy_plan`、`inbox_tidy_apply`、`inbox_tidy_undo`、`inbox_tidy_history`。

## 使用

直接用自然语言告诉 QwenPaw 即可，例如：

> 帮我把工作区里的 `downloads` 整理一下，按类别放到 `organized/downloads`。

正常流程：

1. Agent 调用 `inbox_tidy_plan(source_dir="downloads")`，把计划（每个文件的新位置、重复跳过项、重名改名项）展示给你；
2. 你确认后，Agent 调用 `inbox_tidy_apply(plan_id="p-0001")`；
3. 想反悔就调用 `inbox_tidy_undo(batch_id="b-0001")`（不填 `batch_id` 则撤回最近一次）。

需要按月份归档或加自定义规则时：

> 把 `inbox` 按「类别/月份」整理，`.log` 归到 `logs`，`.psd` 归到 `design`。

Agent 会调用 `inbox_tidy_plan(source_dir="inbox", layout="month", rules={"Logs": [".log"], "design": [".psd"]})`。

## 三个可复现案例

| 案例 | 覆盖场景 | 关键预期 | 输入 / 预期文件 |
| --- | --- | --- | --- |
| 01-downloads-triage | 下载文件夹分类、SHA-256 重复跳过、文件头识别、忽略系统/临时文件、不递归 | 扫描 9、移动 5、重复跳过 1、忽略 3；`mystery.bin` 按 PNG 文件头进 `images/` | [task.md](https://github.com/Jefsky/inbox-tidy/blob/main/cases/01-downloads-triage/task.md) · [expected.json](https://github.com/Jefsky/inbox-tidy/blob/main/cases/01-downloads-triage/expected.json) |
| 02-month-rules-conflict | 月份布局、自定义规则（`logs` / `design`）、目标重名自动改名为 `合同 (2).pdf`、不覆盖已有旧文件 | 移动 4；`合同.pdf → documents/2026-10/合同 (2).pdf`；旧合同字节不变 | [task.md](https://github.com/Jefsky/inbox-tidy/blob/main/cases/02-month-rules-conflict/task.md) · [expected.json](https://github.com/Jefsky/inbox-tidy/blob/main/cases/02-month-rules-conflict/expected.json) |
| 03-undo-guards | 撤回失败保护（目标被改 / 原位置被占）、撤回成功并清理新建目录、过期计划拒绝、路径越界与嵌套来源拒绝 | 被改/被占时整批拒绝；撤回恢复 3 个文件；过期计划报「已过期」；`../outside` 报「工作区」 | [task.md](https://github.com/Jefsky/inbox-tidy/blob/main/cases/03-undo-guards/task.md) · [expected.json](https://github.com/Jefsky/inbox-tidy/blob/main/cases/03-undo-guards/expected.json) |

复现命令（仓库根目录，纯标准库，无需安装 QwenPaw）：

```bash
PYTHONUTF8=1 python scripts/verify_cases.py     # 期望 3/3 PASS，并写出各案例 actual.json
```

每个案例目录包含 `task.md`（任务/输入/步骤/预期）、`steps.json`、`inputs/`、`expected.json` 与本脚本生成的 `actual.json`。`steps.json` 里的 `plan / apply / undo / history` 步骤调用的是插件同一个 `core.py` 引擎；宿主封装（参数校验、工作区路径解析、`is_error` 返回、工作区隔离）由 `tests/test_plugin_host.py` 用 QwenPaw 官方 `PluginTestHost` 单独覆盖。

## 测试与验证

在仓库根目录执行（Windows 下用 `python`，Linux/macOS 用 `python3`）：

```bash
# 1) 纯核心逻辑测试（标准库；无 QwenPaw 环境时宿主测试自动跳过）
PYTHONUTF8=1 python -m unittest discover -s tests -v
#    期望：38 个 core 测试通过；有 QwenPaw 运行时则 44 个全部运行通过

# 2) 官方插件检查（需要安装 qwenpaw；在插件目录的上一级执行）
python -m qwenpaw.plugins.check ./inbox-tidy --runtime
#    期望：ok=true、compatibility=compatible、runtime_checked=true、lifecycle_checks=[load:passed, activation:passed, cleanup:passed]、无 findings

# 3) 真实宿主集成测试（PluginTestHost，需 QwenPaw 环境）
python -m unittest tests.test_plugin_host -v
#    期望：6 tests OK

# 4) 打包并验证发布 zip
python scripts/build_zip.py
python scripts/verify_dist.py
#    期望：checker ok + host smoke PASS
```

本仓库已实测（2026-12-22 复测核心 / 宿主 / 官方检查 / 案例 / 发布包；Windows 11，Python 3.13.5，QwenPaw 2.3.1，SDK 1.2.0）：

| 检查 | 结果 |
| --- | --- |
| 核心单元测试（`tests/test_core.py`） | 38 tests OK（含跨进程锁排他/进程退出释放、符号链接与目录联接挂载的工作区、移动中途父目录被换成链接、目标抢先出现时不覆盖等新用例） |
| 宿主集成测试（`tests/test_plugin_host.py`，`PluginTestHost`） | 6 tests OK（工具注册、plan→apply→undo 全链路、默认目标、月份布局 + 自定义规则、工作区隔离、过期计划拒绝、越界拒绝、失败调用后锁正常释放） |
| 官方检查 `python -m qwenpaw.plugins.check ./inbox-tidy --runtime` | `ok=true`，`compatibility=compatible`，`runtime_checked=true`，生命周期 `load / activation / cleanup` 全部 passed，无 findings |
| 可复现案例 `scripts/verify_cases.py` | 3/3 PASS（两次连续运行结果一致） |
| 真实宿主端到端（2026-12-19，`qwenpaw plugin install` + `qwenpaw app` 对话，模型 `Qwen/Qwen3.8-Flash-Next`） | 4 轮自然语言对话通过：生成计划 `p-0001`（扫描 8、移动 4、重复 1、忽略 3，未移动文件）→ 确认后执行 `b-0001`（移动 4、磁盘核对一致）→ 撤回恢复 4 个并清理新建目录 → 历史显示 `p-0001` / `b-0001` 均为 `undone` |
| 发布包 `dist/inbox-tidy-1.0.1.zip` | `build_zip.py` + `verify_dist.py`（解压 → 官方检查 → `PluginTestHost` 冒烟：4 工具、plan→apply→undo、越界拒绝）通过 |

> `python -m unittest discover -s tests` 在 QwenPaw 虚拟环境里会同时运行 core（38）与宿主（6）共 44 个测试；在只有标准库的 Python 里宿主测试自动跳过，显示 `OK (skipped=6)`。

## 目录结构

```text
inbox-tidy/
├── plugin.json              # 插件清单：id=inbox-tidy, type=tool, SDK 1.2.0, capabilities=[tools, storage, logging]
├── main.py                  # QwenPaw 公共 SDK 入口：注册 4 个工具、工作区路径解析、按工作区串行（asyncio.Lock + state.lock 文件锁）与状态持久化
├── core.py                  # 纯标准库核心引擎：分类、计划、执行账本、撤回、历史、跨进程锁、不覆盖移动
├── tests/
│   ├── test_core.py         # 38 个核心逻辑单元测试（分类/计划/冲突/过期/撤回/部分失败/篡改/历史/跨进程锁/符号链接与路径边界）
│   └── test_plugin_host.py  # 6 个真实宿主集成测试（PluginTestHost）
├── cases/                   # 3 个可复现案例（task.md / steps.json / inputs / expected.json / actual.json）
├── scripts/
│   ├── verify_cases.py      # 案例复现与校验（纯标准库）
│   ├── build_zip.py         # 生成 dist/inbox-tidy-1.0.1.zip
│   └── verify_dist.py       # 解压发布包 → 官方检查 → PluginTestHost 冒烟
├── docs/                    # 提交材料与部署核对记录（不进入发布 zip）
├── README.md
└── LICENSE                  # Apache License 2.0
```

发布 zip `dist/inbox-tidy-1.0.1.zip` 只包含插件运行时需要的 5 个文件：`plugin.json`、`main.py`、`core.py`、`README.md`、`LICENSE`。

## 兼容性与限制

- **QwenPaw**：`plugin.json` 声明 `qwenpaw_version: min 2.0.0, max 2.99.0`（即兼容整个 2.x；插件市场校验要求 max 主版本为 1 或 2），公共 SDK `1.2.0`，capabilities：`tools`、`storage`、`logging`；在本机 **QwenPaw 2.3.1** 上通过官方 `plugins.check --runtime` 与 `PluginTestHost` 测试。
- **Python**：核心逻辑仅用标准库，Python 3.9+（`Path.is_relative_to`）；本机以 Python 3.13.5 验证。
- **设计边界**（有意为之，避免“整理工具变成删文件工具”）：
  - 只整理指定文件夹的**顶层文件**，不递归子文件夹；
  - 不删除任何文件，重复文件留在原位；
  - 不覆盖任何已存在文件，重名只会改名；真正移动用不覆盖的原子操作（同盘 `rename` / `link`，跨盘 `O_EXCL` 复制）；
  - 不跟随符号链接（工作区本身挂在符号链接或目录联接路径上时仍能正常工作）；
  - 同盘移动是即时的；跨盘（源和目标在不同挂载点）时退化为独占创建（`O_EXCL`）复制 + `fsync` + 删除源文件，速度取决于文件大小；
  - 状态按工作区保存在插件存储里，同一工作区的调用靠 `state.lock` 文件锁串行；如果手动改坏了存储文件，最坏情况是丢失历史记录，不会影响磁盘上的文件。
- **隐私**：完全本地运行，不发起任何网络请求，不上传文件名或内容。

## License

Apache License 2.0，见 [LICENSE](https://github.com/Jefsky/inbox-tidy/blob/main/LICENSE)。
