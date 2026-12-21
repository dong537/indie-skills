# Indie Skills

面向独立开发者的通用 AI 技能库，沉淀自微信公众号「[一指望月](https://mp.weixin.qq.com/s/0pgQNC4ezaLQZxgKJle3mg)」的出海与独立建站实践。

仓库中的每个技能都以标准化的 `SKILL.md` 为核心载体，不绑定单一厂商或客户端，可在 **Claude**、**Codex**、**Grok** 以及其他支持 Markdown 上下文的 AI 工具中使用。

## 已收录技能

| 技能 | 说明 |
| --- | --- |
| [site-analytics](skills/site-analytics/SKILL.md) | 为独立站与 SaaS 接入、检查或排查 Google Analytics 4、Google Tag Manager、Google Search Console 和 Microsoft Clarity；严格区分代码配置、浏览器请求与平台后台确认，排查漏报和重复计数。 |

> 目录说明：`skills/<skill-name>/SKILL.md` 是跨 AI 通用的完整工作流与验收规范；`agents/openai.yaml` 仅是 Codex 界面的可选展示元数据，不影响 Claude、Grok 或其他模型使用。

## 两种使用方式

根据你使用的 AI 工具形态，可以通过以下两种方式接入本仓库的技能：

1. **原生加载**：把技能目录放入工具约定的本地 `skills/` 目录（或在客户端设置中导入技能包）。工具会先读取 `SKILL.md` 顶部的 `name` 与 `description`，在匹配任务或收到显式指令时自动按需加载完整规范。适用于 **Claude Code**、**Codex** 等原生支持 Agent Skills 规范的工具。
2. **手动提供 `SKILL.md`**：直接将目标技能的 `SKILL.md` 作为附件上传、粘贴到对话开头，或放入项目知识库 / System Prompt 中，再附上具体任务。适用于 **Grok** 等不直接扫描本地技能目录的对话工具、各类网页端临时会话以及 API 调用。

## 各平台用法

### Claude

- **原生加载（Claude Code）**
  将技能复制到全局目录 `~/.claude/skills/`（或当前项目的 `.claude/skills/`）。若本地已有同名技能，请先比对修改：
  ```sh
  mkdir -p ~/.claude/skills
  cp -Rn skills/site-analytics ~/.claude/skills/
  ```
  在目标网站工程中启动 Claude Code 后，可通过 `/site-analytics` 显式调用，或直接描述分析接入/排查需求由 Claude 自动触发。若使用开启了 Skills 功能的 Claude 桌面端或网页端，也可将 `skills/site-analytics` 打包为 `.zip` 在设置中上传启用。

- **手动提供 `SKILL.md`（Claude 网页会话 / Projects）**
  在不便配置本地目录时，可将 `skills/site-analytics/SKILL.md` 添加到 Claude Project 的项目知识库（Project Knowledge）以长期复用，或在单次对话中直接上传该文件后再输入任务。

### Codex

- **原生加载（Codex CLI / Codex 应用）**
  将技能复制到全局目录 `~/.codex/skills/`（或当前项目的 `.agents/skills/`）。若本地已有同名技能，请先比对修改：
  ```sh
  mkdir -p ~/.codex/skills
  cp -Rn skills/site-analytics ~/.codex/skills/
  ```
  在目标网站工程中，可使用 `$site-analytics` 显式调用，或直接用自然语言描述任务触发。

- **手动提供 `SKILL.md`（网页临时会话）**
  在未挂载本地技能目录的对话环境中，直接上传或粘贴 `skills/site-analytics/SKILL.md`，再提供相关代码文件或公开网址即可按同一套标准执行。

### Grok

- **手动提供 `SKILL.md`（Grok 网页 / App / Workspaces / xAI API）**
  Grok 不直接读取本机 `~/.claude/skills` 或 `~/.codex/skills` 目录，推荐通过手动提供 `SKILL.md` 使用：
  1. **单次对话**：在会话中上传 `skills/site-analytics/SKILL.md` 附件（或复制全文粘贴到首条消息），随后补充目标网址、相关源码片段与你的具体要求。
  2. **长期复用**：将 `skills/site-analytics/SKILL.md` 上传至 Grok Workspace / Project 的参考文件或自定义指令中，或在 xAI API 调用里放入 `system` 消息，后续直接发送具体网站任务即可。

## 使用示例

**原生加载时（Claude Code 用 `/site-analytics`，Codex 用 `$site-analytics`，也可直接自然语言描述）：**

> 使用 site-analytics 只读检查当前网站，列出已接入的工具、重复统计风险和还不能确认的项目。

> 使用 site-analytics 为当前项目补齐 GA4 和 Clarity，复用现有 GTM 容器，在本地验证，先不发布。

**手动提供 `SKILL.md` 时（如 Grok 或网页对话）：**

> 请严格按照我上传的 `SKILL.md` 规范，只读检查 `https://example.com`（及附上的布局代码），列出已检出的分析工具、潜在重复计数风险，以及没有后台权限无法核实的项目。

注：平台端验证需要相应账号权限。仅提供公开网址时，AI 可以检查前端配置与页面实际发出的请求，但不会在未验证后台的情况下声称平台已成功接收数据。

## 许可证

本项目采用 [MIT License](LICENSE) 开源。
