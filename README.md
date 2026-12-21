# Indie Skills

面向独立开发者的 Codex Skills，来自微信公众号「[一指望月](https://mp.weixin.qq.com/s/0pgQNC4ezaLQZxgKJle3mg)」的建站实践。

## 网站分析接入

[site-analytics](skills/site-analytics/SKILL.md) 用于接入和排查 Google Analytics 4、Google Tag Manager、Google Search Console 和 Microsoft Clarity。它会区分代码配置、浏览器请求与平台确认，帮助排查漏报和重复计数。

## 安装

在仓库根目录执行以下命令。若已安装同名 Skill，请先比较本地修改。

```sh
mkdir -p ~/.codex/skills
cp -Rn skills/site-analytics ~/.codex/skills/
```

## 使用示例

在目标网站的工程中向 Codex 发送以下请求。

> 使用 $site-analytics 只读检查当前网站，列出已接入的工具、重复统计风险和还不能确认的项目。

> 使用 $site-analytics 为当前项目补齐 GA4 和 Clarity，复用现有 GTM 容器，在本地验证，先不发布。

平台端验证需要相应账号权限。只有公开网址时，可以检查页面加载情况，无法据此确认后台已收到数据。
