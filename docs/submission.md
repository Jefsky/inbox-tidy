# 提交清单与操作步骤

> 比赛：QwenPaw 开发大赛 · Plugin 赛道 · 方向 03 工具集成 / 工作流自动化
> 截止：2027-01-12 23:59（UTC+8）
> 活动页：https://platform.agentscope.io/qwenpaw-contest

本插件不依赖 AgentHub，发布路径为：GitHub 公开仓库 → AgentScope 插件市场（上传 `dist/inbox-tidy-1.0.0.zip`）→ 社区 Plugin 标签介绍帖 → 比赛表单 Plugin Track。

## 0. 本地最终验收

```bash
cd inbox-tidy
PYTHONUTF8=1 python -m unittest discover -s tests -v
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 D:/Tools/qwenpaw-venv/Scripts/python.exe -m unittest tests.test_plugin_host -v
PYTHONUTF8=1 python scripts/verify_cases.py
PYTHONUTF8=1 python scripts/build_zip.py
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 D:/Tools/qwenpaw-venv/Scripts/python.exe scripts/verify_dist.py
# 官方检查（在插件目录之外执行）：
D:/Tools/qwenpaw-venv/Scripts/python.exe -m qwenpaw.plugins.check <inbox-tidy 绝对路径> --runtime
```

实测结果见 [`deploy-checklist.md`](deploy-checklist.md) A / B / C 节。

## 1. 创建公开 GitHub 仓库

```bash
cd inbox-tidy
git init -b main
git add -A
git commit -m "..."          # 提交信息按实际填写
gh repo create Jefsky/inbox-tidy --public --source=. --remote=origin --push
```

- [x] 仓库链接：`https://github.com/Jefsky/inbox-tidy`（2026-12-19 创建并推送，公开仓库，默认分支 `main`）

## 2. 发布到 AgentScope 插件市场

1. 打开 https://platform.agentscope.io/plugins/publish
2. 上传 `dist/inbox-tidy-1.0.0.zip`（仅 5 个运行时文件：`plugin.json`、`main.py`、`core.py`、`README.md`、`LICENSE`）
3. 核对自动解析字段（名称、版本 1.0.0、类型 Tool、入口 `main.py`、SDK 1.2.0、QwenPaw min 2.0.0 / max 2.99.0）
4. 填写：
   - Plugin type：Tool（如有细化类型选最接近项）
   - Description：收件箱整理，plan / apply / undo / history，先计划后执行可撤回，不删除不覆盖，仅顶层文件
   - Repository URL：`https://github.com/Jefsky/inbox-tidy`
   - Changelog：Initial release 1.0.0
   - 勾选 Apache 2.0 权属确认
5. 提交送审，等待安全扫描完成、页面对外可见

- [x] 插件市场详情页：`https://platform.agentscope.io/plugins/inbox-tidy`（2026-12-19 发布；安全扫描 `Passed platform security check`、`Scanned files 5`；页面上传包 sha256 `2abf229cad064ac07e0dd6a94919797a310e422574f4601336ed065d893f6e67`，23198 字节；插件市场列表已收录，显示 `V1.0.0 / Compatible with QwenPaw 2.0 / Tool / Scanned / Community`）
- 备注：首次上传时 `qwenpaw_version.max = 3.0.0` 被市场校验拒绝（`plugin.json.qwenpaw_version.max 主版本须为 1 或 2`），改为 `2.99.0` 后重跑 A/B 门禁、重新提交 `--force` 安装并上传成功

## 3. 发布社区介绍帖（AgentScope 社区 · Plugin 标签）

草稿见 [`community-post.md`](community-post.md)。

- [x] 社区帖链接：`https://platform.agentscope.io/community/articles/e58a22bcb360ff51c18a8cba91c74613`（2026-12-19 发布；文章类型 `Development Sharing`，标签 `Plugin`，关联插件 `Inbox Tidy · 收件箱整理`，`From GitHub` → `https://github.com/Jefsky/inbox-tidy`；社区 Plugin 标签列表 `?tag=plugin&sort=latest` 可检索到）

## 4. 填写比赛提交表单（Plugin Track）

提交入口：https://platform.agentscope.io/qwenpaw-contest

- 赛道：Plugin Track
- 作品标题：`Inbox Tidy · 收件箱整理`
- 方向：`Tool integration and workflow automation`（对应方向 03 工具集成 / 工作流自动化）
- 作品链接（Entry link）：`https://platform.agentscope.io/plugins/inbox-tidy`
- 社区介绍帖链接（Community post link）：`https://platform.agentscope.io/community/articles/e58a22bcb360ff51c18a8cba91c74613`
- 附件：`reproducible-cases.md`（9KB，内容即 [`reproducible-cases.md`](reproducible-cases.md)）
- 提交后确认页面出现 `Entry submitted`，刷新后仍在：`All (4)`、`Plugin Track (1)`、`Agent Card Track (3)`（2026-12-19 提交并刷新核对）

## 提交前自查

- [x] 3 个可复现案例 `scripts/verify_cases.py` 全部 PASS
- [x] 核心单元测试 22 个 + 宿主集成测试 5 个全部通过
- [x] 官方检查 `--runtime` ok，生命周期 load / activation / cleanup 全部 passed，无 findings
- [x] 发布 zip 通过解压 → 官方检查 → `PluginTestHost` 冒烟
- [x] 真实 QwenPaw 2.3.1 自然语言对话走通 plan → apply → undo → history
- [x] GitHub 仓库公开可见（`gh repo view Jefsky/inbox-tidy`：PUBLIC）
- [x] 插件市场详情页公开可见且 README 渲染正常
- [x] 社区帖已发布且链接可访问
- [x] 比赛表单已提交、刷新后条目仍在
