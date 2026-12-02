# 更新记录

## 未发布

## 0.2.2 - 2026-12-02

- 17 个完整 Skill 的来源与核验基线升级到正式 `bohr 2.9.68`，同步中文、英文及 DSH 分发；Job、Node、Image、Project 使用当前连字符参数。
- 同步论文检索显式关键词、网页搜索新入口及当前命令参考；保留已验证的分页限制、计费授权、Wenyon 实例挂载与失败恢复规则。
- 修正 README 核验版本及云端 `bohr skills` 入口，DSH CLI 适配包固定到 2.9.68。
- 校验三份完整内容及当前正式版全部示例，新增实际 Node、Job、Project 文档的离线请求预览回归，避免仅按旧版 CLI 验证。

## 0.2.1 - 2026-12-02

- 本地 Skill 安装说明统一改用 `bohr skills local install`，适配 Bohrium CLI `2.9.68` 移除旧 `bohr skill install` 入口；参数和输出不变。同步更新中英文 README、安装指南和 DSH 指南。

- 新增只提供 CLI 的公开 Git 适配包 `dsh/bohr-cli`：依赖六个已发布的平台分包并锁同一精确版本，默认安装不需要构建批准；索引同时给出该包的固定 commit 条目。

- 移除外部 DSH 插件与公开索引的 DSH 版本门槛，实测版本仅作为验证记录。

- 新增 DSH 原生插件：复用完整 Skills 和 setup skill，支持独立安装、启用和移除。
- 新增固定 Git commit 的 DSH 插件索引生成、手动 GitHub Pages 发布流程及接入说明。
- 增加打包资源、真实 DSH registry 生命周期及索引格式检查。

## 0.2.0

### 重要变更

- 17 个 Bohrium Skill 改为通过 `bohr` 执行业务，使用前需要安装并登录 Bohrium CLI。旧版附带的 Python API 客户端、示例请求文件和 API 冒烟脚本已移除；直接调用这些脚本的自动化需要迁移到对应的 `bohr` 命令。
- 整套安装器将官方 Skill 同步到 `~/.agents/skills` 和 `~/.claude/skills`，并在备份后退役旧的 `.codex/skills` 同名副本。详细迁移规则见[安装与包结构](docs/cli.md)。

### 新增与优化

- 新增 Gemini CLI 扩展入口及 `bohrium-setup`，支持引导安装和登录 `bohr`。
- 17 个 Skill 提供完整任务流程及本地参考文件，覆盖计算任务、数据集、论文、沙箱等场景。
- 改进整套安装器的版本核对、备份和失败恢复，备份原有 Skill 目录及其中的用户文件。

上一个已发布版本为 `0.1.1`。
