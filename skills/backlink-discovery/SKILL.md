---
name: backlink-discovery
description: 为独立站发现并筛选高质量外链机会（免费导航目录、博客评论、客座博客），结合 DR 与流量评分去重，管理浏览器提交流程并按 CSV 状态跟踪与汇报外链进展。
---

# 外链发现与提交流程

把关键词变成可提交的外链机会，判断质量后，用浏览器提交免费目录，并按要求发布博客评论。发现脚本只负责搜索、过滤和评分，不提交表单，也不发评论。

分享或复用时只使用占位符，不要写入真实站点名、网址、邮箱或 API 密钥。使用前把占位符换成实际值：

- `[PRODUCT_KEYWORD]`：产品关键词。多个关键词分别搜索，结果合并后再去重。
- `[NICHE]`：行业词，用于目录和客座博客的搜索。按产品调整，不要默认成不相关的行业。
- `[SITE_URL]`：要推广的站点。
- `[SITE_NAME]`：站点名称。
- `[CONTACT_EMAIL]`：目录提交用的联系邮箱。
- `[COMMENT_EMAIL]`：博客评论用的邮箱。没有单独指定时，用 `[CONTACT_EMAIL]`。
- `[CONTACT_NAME]`：表单姓名。
- `[CONTACT_TITLE]`：职位。没有就留空。
- `[COUNTRY]`：国家。表单必填时才填。
- `[DAILY_TARGET]`：当天要达到的成功条数（建议单站每天控制在 10 条以内，避免外链增长异常触发搜索引擎惩罚）。

## 1. 准备

- 工作目录：按用户指定目录或当前工作区下的外链目录（例如 `./backlink-automation/`；在云端容器沙箱中可用 `/workspace/backlink-automation/`）。
- 发现脚本：`scripts/discover_backlinks_combined.py`（手动上传到同一工作目录时为 `discover_backlinks_combined.py`）。发现、评分和额度记录都在这一个文件里，不再需要单独的额度记录脚本。
- 搜索：RapidAPI 的 Universal SERP API。支持 `site:`、`inurl:`、`intitle:`、`filetype:` 和引号短语。
- DR：RapidAPI 的 Best Ahrefs Scraper，`GET /domains/authority?target=`，取 `domain_rating`。
- 流量：先看 Best Ahrefs Scraper 的 `GET /domains/overview?target=`。这个接口主要覆盖访问量很高的站点。没有流量时，改用 Similarweb Data 的 `GET /v2/website-analytics/?domain=`，取访问量。不要用 `/domains/traffic`，它经常返回空。
- 同一个 RapidAPI 账号可以共用一把密钥。请求头是 `X-RapidAPI-Key` 和 `X-RapidAPI-Host`。
- 密钥从环境变量（`RAPIDAPI_KEY`）或本机密钥文件读取。不要写进脚本，不要放进交付文件，不要在回复里重复密钥。
- 缺少某个接口时，能跑的部分照常跑。空着的指标不要编造。
- 平台子域名（例如托管博客平台）查到的往往是平台本身的 DR，记录时注明，不要当成该博客自己的权重。

建议阈值，可调整：DR ≥ 20，预估月访问 ≥ 500。两项都有数据时要同时满足；只有一项有数据时按该项判断。

目录和客座博客的搜索词往往只取决于 `[NICHE]`。多个关键词一起跑时，这类查询只跑一次，避免重复消耗指标额度。试跑时每个查询先取 1 页。

## 2. 生成搜索语法

博客评论：

- `inurl:blog "leave a reply" [PRODUCT_KEYWORD]`
- `inurl:blog "post a comment" [PRODUCT_KEYWORD]`

目录或资源页：

- `[NICHE] tools inurl:resources`
- `[NICHE] tools inurl:links "submit"`
- `"[PRODUCT_KEYWORD]" "submit a tool"`

客座博客：

- `[NICHE] "write for us"`
- `[NICHE] "guest post guidelines"`
- `[NICHE] "become a contributor"`

## 3. 搜索、过滤、去重

```bash
python3 scripts/discover_backlinks_combined.py --keyword "[PRODUCT_KEYWORD]" --niche "[NICHE]" --site-url "[SITE_URL]" --pages 1 --output opportunities_[日期].csv --quota-log quota_log.jsonl
```

> 若手动将脚本上传到当前工作目录，直接执行 `python3 discover_backlinks_combined.py ...`。

- `--quota-log` 会把 RapidAPI 响应里的额度头追加写入该文件，不记录密钥。不需要额度记录时可以去掉这个参数。
- 搜索接口即使带了 `inurl:blog`，结果里仍可能有网址不含 blog 的页面。查询含 `inurl:blog` 时，丢掉网址里没有 `blog` 的结果。
- 按注册域名去重，每个域名只留一条。多个关键词的结果合并后再去重。
- 排除 `[SITE_URL]` 自己，以及搜索引擎、视频站、社交平台、论坛聚合、百科等噪音站。
- 用普通请求打开页面时可能返回 403，但换浏览器标识或直接打开仍能读到。不要仅因 403 就记成页面失效。

## 4. 打开页面再分类

搜索语法只是先验，以页面实际内容为准。类型分为博客评论、目录或资源页、客座博客。

- 博客评论：页面上有可见的评论框，且没有 “comments are closed”，才算开放。评论框写在页面代码里、但被样式隐藏的，不算开放，也不要绕过隐藏表单直接提交。
- 目录：必须有 Submit、Add your site、Suggest 这类提交入口或表单。只有 “best tools” 或 resources 清单、没有提交入口的，不算可提交目录。
- 客座博客：有投稿说明，且没有停止收稿的说明。

付费判断：

- 目录或资源站：只有收录、提交或 listing 本身要付费，才记为 `skipped_paid`，不提交，只记录。
- 博客文章里提到的产品价格，不算付费收录，不要因此跳过。
- 不要把 “comments feed” 里的 feed 误判成收费的 fee。
- 客座投稿明确收费的，跳过并记录。
- 免费和付费、普通和推荐同时存在时，只选免费的普通收录。推荐、精选、互换链接如果要付费或要回链，不要选。

另外记下是否要登录、电话、街道地址、验证码。博客评论链接一般是 nofollow 或 ugc。

关键词搜到的结果如果没有带提交表单的免费目录，不要硬把清单页当成目录。可以改用以前已经验证过、且这个产品还没成功提交过的免费目录，继续凑当天目标。

## 5. 提交

脚本到发现和评分为止。提交和发评论由助手用浏览器做，一次处理一个站点。

### 免费目录

- 只提交免费收录。收录本身要付费的，不提交，记 `skipped_paid`。
- 需要登录也可以提交，前提是收录本身免费。用户允许时，可以用 Google 登录。
- 必填电话、必填街道地址、只能用邮件提交的，跳过，除非用户另外允许。
- 不编造个人信息、电话或地址。缺必填信息就跳过，并写明缺什么。
- 遇到验证码（CAPTCHA / 人机校验）时不尝试自动破解或绕过，直接跳过该站并记 `skipped_captcha`，继续下一个。
- 同一产品已经成功提交过的站点不重复提交。
- 只用官方介绍，不编造功能或价格。不要声称永久免费，除非官网这样写。
- 成功：已上线、已接受、等待审核，或需要邮件确认。已经收录过、被拒绝、超时，都不算新的成功。
- 提交后看页面上的确认文字。确认提示如果在页面里是隐藏的，不能据此算成功。

### 博客评论

- 用户要求实际发评论时，对仍开放且可见的评论框提交，不要只停在草稿。
- 评论要针对该文章，有具体内容，不堆关键词。有 Website 字段时，把 `[SITE_URL]` 填在那里。没有网址字段时，不要为了放链接去改隐藏字段。
- 姓名用 `[CONTACT_NAME]`，邮箱用 `[COMMENT_EMAIL]`。
- 有的评论表单会随机更换可见输入框的名称，并放蜜罐字段。只填看得见的字段。
- 需要登录时，用户允许就可以用 Google 登录。登录页打不开、要密码、或遇到验证码，直接跳过并记录。
- 评论关闭、评论框被隐藏、页面打不开、反垃圾拦截，或文章和产品明显无关的，跳过。不要绕过隐藏表单。
- 同一篇文章不要重复留言，也不要给多个产品留言。
- 成功：评论已显示，或页面明确写着等待审核。地址里出现待审核评论编号，也可以作为等待审核的证据。只是表单被清空、没有可见确认的，先不算成功。

### 客座博客

- 只起草投稿内容，包括 2 到 3 个选题。
- 用户确认后再发送。对方要求付费的，跳过。

## 6. 当天计数

- 按用户指定的 `[DAILY_TARGET]` 计数。
- 只统计当天新成功的提交，不把以前已经成功的记录算进当天。
- 目录提交和博客评论都可以计入，但必须符合上面的成功定义。
- 达到目标后停止，不要为了多交而提交付费或不合格的站点。

## 7. 记录和汇报

结果写入 CSV，列：

`query, url, domain, type, DR, traffic, dofollow/nofollow, paid/free, status, notes`

状态：

- 发现阶段：`qualified_auto_fill`、`qualified_draft`、`review`、`skipped_low_dr`、`skipped_low_traffic`、`skipped_paid`、`skipped_closed`、`skipped_dead_page`、`skipped_phone_or_address`
- 提交阶段：`submitted_live`、`submitted_pending_review`、`submitted_email_confirmation`、`comment_posted`、`comment_pending_moderation`、`drafted_awaiting_confirmation`、`sent_after_confirmation`、`skipped_captcha`、`skipped_login_failed`、`skipped_missing_info`、`skipped_no_submit_form`、`skipped_hidden_form`、`failed`

每次汇报：

- 找到多少域名，合格多少。
- 当天成功多少，目标多少。
- 每条成功对应的页面地址、是已显示还是等待审核。
- 跳过了哪些，原因是什么。
- 接口剩余额度。展示 DR 时注明数据来自 Ahrefs。

用户要看已提交地址时，把每条成功的页面地址列出来，并说明是已上线、已提交还是等待审核。

## 8. 不要做的事

- 不付费，不买链接，不选需要付费的推荐收录。
- 不在聊天、脚本或分享文本里写入 API 密钥。
- 不伪造身份信息。
- 不绕过隐藏的评论框，不破解或绕过验证码与反爬人机校验。
- 不把用户指定范围以外的站点当成已授权目标。
- 分享这份流程时，不写入真实站点名、产品网址或邮箱。

## 参考

完整思路与实战背景参考 Global Indie Hub 文章：[A Skill for Automating Backlink Submissions](https://www.globalindiehub.com/skills/backlinks/)。
