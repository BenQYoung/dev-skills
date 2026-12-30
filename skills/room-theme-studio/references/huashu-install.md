# 花叔设计安装引导

依赖名称为 `huashu-design`，用户也可能称为 huashu-skill。上游仓库地址取自已安装 skill 的元数据：[alchaincyf/huashu-design](https://github.com/alchaincyf/huashu-design)。实际安装前核对仓库当前说明和目录结构，不猜测下载文件或安装子目录。

## 缺失时主动提示

建议提示：

> 小屋的布局和编辑器视觉会使用花叔设计（huashu-design）。当前环境还没有安装，请先安装它：[上游仓库](https://github.com/alchaincyf/huashu-design)。你可以让我帮你安装，或自行安装后告诉我继续。

说明这是 room-theme-studio 的设计依赖要求，链接本 SKILL.md 的相应规则；不声称平台强制要求。用户若已授权安装，直接执行，不重复索取同一授权。未授权时不自动下载或改动其他 skill。

## 安装方式

- 有 `skill-installer` 时，读取其 SKILL.md，按用户授权从上述仓库安装；先确认仓库中实际的 SKILL.md 位置。
- 手动安装：从上游仓库取得完整技能目录（包括 references、scripts 等支持文件），放入 Codex 的 skills 目录，确保 `~/.codex/skills/huashu-design/SKILL.md` 存在。Windows 默认根目录是 `%USERPROFILE%\.codex\skills`；设置了 CODEX_HOME 时使用其下的 skills。不要只复制 SKILL.md。
- 已有同名目录时先检查，不覆盖用户修改；版本更新与本次缺失依赖安装分开处理。
- 安装后重新打开 Codex 或开启新会话，确认技能可发现且 SKILL.md 可读，再继续设计。只下载成功不等于已可用。

网络不可用或来源无法确认时说明原因，等待用户提供可信安装包或完成安装；用户明确跳过时使用内置设计规则。安装 huashu-design 不代表图片生成服务或额度也已就绪。
