#!/usr/bin/env python3
"""外链机会发现 + 质量评分（只做“发现”，不做任何提交/发帖）。

流程：
  1. 按产品关键词生成三类 Google 高级语法（博客评论 / 导航站·资源页 / 客座博客）
  2. 调用 SerpApi 取 Google 搜索结果
  3. 按注册域名去重，去掉自家站点与已知噪音站点
  4. 抓取页面，判断类型、是否还开放提交/评论、dofollow/nofollow、免费/付费
  5. Ahrefs 免费 DR 接口取 Domain Rating（可选）
  6. DataForSEO Bulk Traffic Estimation 取预估自然流量（可选，按量计费）
  7. 打分、过滤，写出 CSV

环境变量（不要写进代码，不要在聊天里粘贴）：
  RAPIDAPI_KEY           RapidAPI 账号 key。用于 Best Ahrefs Scraper 的 DR / 流量，以及 Similarweb Data 的访问量和来源结构
  SERPAPI_API_KEY        旧的 SerpApi key（可选）。搜索接口尚未订阅 RapidAPI 时才会用到
  AHREFS_API_KEY         旧的 Ahrefs 免费 DR key（可选；没有 RAPIDAPI_KEY 时才用）
  DATAFORSEO_LOGIN       旧的 DataForSEO login（可选）
  DATAFORSEO_PASSWORD    旧的 DataForSEO password（可选）

RapidAPI key 也可以放在文件里，脚本按这个顺序找：环境变量 RAPIDAPI_KEY，然后 /home/box/.secrets/rapidapi_key，然后 /home/box/.secrets/rapidapi_ahrefs_key。

用法：
  python3 discover_backlinks_combined.py --keyword "[PRODUCT_KEYWORD]" --site-url "[SITE_URL]"
  python3 discover_backlinks_combined.py --keyword "ai image generator" --mock   # 用模拟数据离线跑通逻辑

输出：opportunities_<日期>.csv，列：
  query,url,domain,type,DR,traffic,dofollow/nofollow,paid/free,status,notes

额度记录已合并进本文件。加上 --quota-log 后，会把 RapidAPI 响应里的额度头写入该文件，不记录密钥。
  python3 discover_backlinks_combined.py --keyword "[PRODUCT_KEYWORD]" --niche "[NICHE]" --site-url "[SITE_URL]" --quota-log quota_log.jsonl
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

try:
    import requests
except ImportError:  # pragma: no cover
    print("需要 requests：pip install requests", file=sys.stderr)
    raise

UA = "Mozilla/5.0 (compatible; backlink-research/1.0)"
CSV_COLUMNS = ["query", "url", "domain", "type", "DR", "traffic",
               "dofollow/nofollow", "paid/free", "status", "notes"]

# 常见二级公共后缀，用来取“注册域名”
SECOND_LEVEL = {"co.uk", "org.uk", "com.au", "net.au", "co.jp", "com.cn", "com.br",
                "co.in", "com.sg", "co.nz", "com.hk", "co.za"}

# 搜索结果里常见、但不属于外链机会的大站
NOISE_DOMAINS = {
    "google.com", "youtube.com", "facebook.com", "twitter.com", "x.com",
    "linkedin.com", "instagram.com", "pinterest.com", "reddit.com",
    "wikipedia.org", "amazon.com", "apple.com", "quora.com", "tiktok.com",
    "news.ycombinator.com", "producthunt.com",  # 默认不做 Reddit/HN 群发，Product Hunt 另议
}


# ---------------------------------------------------------------- 查询生成
def build_queries(keyword: str, niche: str = "ai") -> list[tuple[str, str]]:
    """返回 [(query, 预期类型)]。类型只是先验，最终以页面内容判定为准。"""
    kw = keyword.strip()
    return [
        (f'inurl:blog "leave a reply" {kw}', "blog_comment"),
        (f'inurl:blog "post a comment" {kw}', "blog_comment"),
        (f'{niche} tools inurl:resources', "directory_resource"),
        (f'{niche} tools inurl:links "submit"', "directory_resource"),
        (f'"{kw}" "submit a tool"', "directory_resource"),
        (f'{niche} "write for us"', "guest_post"),
        (f'{niche} "guest post guidelines"', "guest_post"),
        (f'{niche} "become a contributor"', "guest_post"),
    ]


# ---------------------------------------------------------------- 域名工具
def registered_domain(url_or_host: str) -> str:
    host = (url_or_host or "").strip()
    if host.startswith("[") and "]" in host:  # 占位符，例如 [SITE_URL]blog/
        return host.lower()
    if "://" in host:
        host = urlparse(host).hostname or ""
    host = host.lower().strip(".")
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) >= 3 and ".".join(parts[-2:]) in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


# ---------------------------------------------------------------- SERP
def serpapi_search(query: str, api_key: str, pages: int, gl: str, hl: str) -> list[dict]:
    out: list[dict] = []
    for page in range(pages):
        params = {"engine": "google", "q": query, "api_key": api_key,
                  "gl": gl, "hl": hl, "num": 10, "start": page * 10}
        r = requests.get("https://serpapi.com/search.json", params=params, timeout=60)
        if r.status_code != 200:
            print(f"[warn] SerpApi {r.status_code} for {query!r}: {r.text[:200]}", file=sys.stderr)
            break
        data = r.json()
        if data.get("error"):
            print(f"[warn] SerpApi error for {query!r}: {data['error']}", file=sys.stderr)
            break
        results = data.get("organic_results") or []
        for item in results:
            link = item.get("link")
            if link:
                out.append({"query": query, "url": link, "title": item.get("title", ""),
                            "snippet": item.get("snippet", "")})
        if len(results) < 10:
            break
    return out


# ---------------------------------------------------------------- 指标
def ahrefs_dr(domains: list[str], api_key: str) -> dict[str, float]:
    """Ahrefs 免费 DR 接口（POST，最多 1000 个目标）。使用时需按许可署名 Domain Rating by Ahrefs。"""
    out: dict[str, float] = {}
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json",
               "Content-Type": "application/json"}
    for i in range(0, len(domains), 1000):
        chunk = domains[i:i + 1000]
        r = requests.post("https://api.ahrefs.com/v3/public/domain-rating-free",
                          headers=headers, json={"targets": chunk}, timeout=60)
        if r.status_code != 200:
            print(f"[warn] Ahrefs {r.status_code}: {r.text[:200]}", file=sys.stderr)
            continue
        data = r.json()
        rows = data.get("domain_ratings") or data.get("targets") or []
        if isinstance(rows, dict):
            rows = [rows]
        for idx, row in enumerate(rows):
            if not isinstance(row, dict):
                continue
            tgt = registered_domain(row.get("target") or (chunk[idx] if idx < len(chunk) else ""))
            dr = row.get("domain_rating")
            if isinstance(dr, dict):
                dr = dr.get("domain_rating")
            if tgt and dr is not None:
                out[tgt] = float(dr)
        time.sleep(1.1)  # Ahrefs 默认 60 次/分钟
    return out


def dataforseo_traffic(domains: list[str], login: str, password: str,
                       location_code: int = 2840, language_code: str = "en") -> dict[str, float]:
    """DataForSEO Labs Bulk Traffic Estimation：一次最多 1000 个域名，返回预估月自然流量 etv。"""
    out: dict[str, float] = {}
    token = base64.b64encode(f"{login}:{password}".encode()).decode()
    headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}
    for i in range(0, len(domains), 1000):
        chunk = domains[i:i + 1000]
        body = [{"targets": chunk, "location_code": location_code,
                 "language_code": language_code, "item_types": ["organic"]}]
        r = requests.post("https://api.dataforseo.com/v3/dataforseo_labs/google/bulk_traffic_estimation/live",
                          headers=headers, json=body, timeout=120)
        if r.status_code != 200:
            print(f"[warn] DataForSEO {r.status_code}: {r.text[:200]}", file=sys.stderr)
            continue
        data = r.json()
        for task in data.get("tasks") or []:
            if task.get("status_code") not in (20000, None):
                print(f"[warn] DataForSEO task: {task.get('status_message')}", file=sys.stderr)
            for res in task.get("result") or []:
                for item in res.get("items") or []:
                    tgt = registered_domain(item.get("target", ""))
                    etv = ((item.get("metrics") or {}).get("organic") or {}).get("etv")
                    if tgt:
                        out[tgt] = float(etv or 0)
    return out



RAPIDAPI_AHREFS_HOST = "best-ahrefs-scraper-free-200-calls.p.rapidapi.com"
RAPIDAPI_SIMILARWEB_HOST = "similarweb-data1.p.rapidapi.com"
RAPIDAPI_SERP_HOST = "universal-serp-api.p.rapidapi.com"


def load_rapidapi_key() -> str:
    key = os.environ.get("RAPIDAPI_KEY", "").strip()
    if key:
        return key
    for path in ("/home/box/.secrets/rapidapi_key", "/home/box/.secrets/rapidapi_ahrefs_key"):
        try:
            text = open(path, encoding="utf-8").read().strip()
        except OSError:
            continue
        if text:
            return text
    return ""


def rapid_headers(key: str, host: str) -> dict[str, str]:
    return {"X-RapidAPI-Key": key, "X-RapidAPI-Host": host, "Accept": "application/json"}


def rapid_ahrefs_dr(domains: list[str], key: str) -> dict[str, float]:
    """Best Ahrefs Scraper /domains/authority。任意网站都能查 DR。一次一个域名。"""
    out: dict[str, float] = {}
    for d in domains:
        r = requests.get(
            f"https://{RAPIDAPI_AHREFS_HOST}/domains/authority",
            headers=rapid_headers(key, RAPIDAPI_AHREFS_HOST),
            params={"target": d},
            timeout=60,
        )
        if r.status_code != 200:
            print(f"[warn] RapidAPI DR {r.status_code} for {d}: {r.text[:200]}", file=sys.stderr)
            continue
        data = r.json()
        dr = data.get("domain_rating")
        if dr is not None:
            out[d] = float(dr)
        time.sleep(0.4)
    return out


def rapid_ahrefs_overview(domains: list[str], key: str) -> tuple[dict[str, float], dict[str, str]]:
    """Best Ahrefs Scraper /domains/overview。流量和国家分布只覆盖大约前 20 万个网站。
    /domains/traffic 目前对大站也返回空的 monthly_organic_traffic，所以不用它。
    """
    traffic: dict[str, float] = {}
    countries: dict[str, str] = {}
    for d in domains:
        r = requests.get(
            f"https://{RAPIDAPI_AHREFS_HOST}/domains/overview",
            headers=rapid_headers(key, RAPIDAPI_AHREFS_HOST),
            params={"target": d},
            timeout=60,
        )
        if r.status_code != 200:
            print(f"[warn] RapidAPI overview {r.status_code} for {d}: {r.text[:200]}", file=sys.stderr)
            continue
        data = r.json()
        if data.get("error") or data.get("status") == "error":
            print(f"[info] overview 没有 {d} 的流量页", file=sys.stderr)
            continue
        st = data.get("search_traffic") or {}
        if isinstance(st, dict) and st.get("traffic") is not None:
            traffic[d] = float(st["traffic"])
        bits = []
        for row in data.get("traffic_by_country") or []:
            if not isinstance(row, dict):
                continue
            c = row.get("country")
            share = row.get("share_percent")
            if c is not None and share is not None:
                bits.append(f"{c}:{share}%")
        if bits:
            countries[d] = ",".join(bits)
        time.sleep(0.4)
    return traffic, countries


def rapid_similarweb(domains: list[str], key: str) -> tuple[dict[str, float], dict[str, str]]:
    """Similarweb Data /v2/website-analytics/。返回访问量和来源结构。
    免费档里部分来源只有排名、percentage 为 null，这时只记下有数字的来源和排名。
    """
    visits: dict[str, float] = {}
    sources: dict[str, str] = {}
    for d in domains:
        r = requests.get(
            f"https://{RAPIDAPI_SIMILARWEB_HOST}/v2/website-analytics/",
            headers=rapid_headers(key, RAPIDAPI_SIMILARWEB_HOST),
            params={"domain": d},
            timeout=60,
        )
        if r.status_code != 200:
            print(f"[warn] Similarweb {r.status_code} for {d}: {r.text[:200]}", file=sys.stderr)
            continue
        data = r.json()
        traffic = data.get("traffic") or {}
        if isinstance(traffic, dict) and traffic.get("visitsTotalCount") is not None:
            visits[d] = float(traffic["visitsTotalCount"])
        bits = []
        for row in data.get("trafficSources") or []:
            if not isinstance(row, dict):
                continue
            name = row.get("source")
            pct = row.get("percentage")
            rank = row.get("rank")
            if name is None:
                continue
            if pct is not None:
                bits.append(f"{name}:{round(float(pct) * 100, 1)}%")
            elif rank not in (None, -1):
                bits.append(f"{name}:rank{rank}")
        geo = ((data.get("geography") or {}).get("topCountriesTraffics") or [])
        geo_bits = []
        for row in geo:
            if isinstance(row, dict) and row.get("countryAlpha2Code") and row.get("visitsShare") is not None:
                geo_bits.append(f"{row['countryAlpha2Code']}:{round(float(row['visitsShare']) * 100, 1)}%")
        note = []
        if bits:
            note.append("sources " + ",".join(bits))
        if geo_bits:
            note.append("countries " + ",".join(geo_bits))
        if note:
            sources[d] = "; ".join(note)
        time.sleep(0.4)
    return visits, sources


def rapid_serp_search(query: str, key: str, pages: int = 1) -> list[dict]:
    """Universal SERP API。分页用 start，第二页是 start=10。"""
    out: list[dict] = []
    for page in range(pages):
        r = requests.get(
            f"https://{RAPIDAPI_SERP_HOST}/search",
            headers=rapid_headers(key, RAPIDAPI_SERP_HOST),
            params={"q": query, "start": page * 10},
            timeout=60,
        )
        if r.status_code != 200:
            print(f"[warn] Universal SERP {r.status_code} for {query!r}: {r.text[:200]}", file=sys.stderr)
            break
        data = r.json()
        results = data.get("organic_results") or data.get("results") or data.get("organic") or []
        if isinstance(results, dict):
            results = results.get("results") or []
        for item in results:
            if not isinstance(item, dict):
                continue
            link = item.get("link") or item.get("url")
            if link:
                out.append({"query": query, "url": link, "title": item.get("title", ""),
                            "snippet": item.get("snippet") or item.get("description") or ""})
        if len(results) < 10:
            break
    return out

# ---------------------------------------------------------------- 页面检查
@dataclass
class PageCheck:
    fetched: bool = False
    http_status: int | None = None
    detected_type: str = ""
    accepting: str = "unknown"       # yes / no / unknown
    link_rel: str = "unknown"        # dofollow / nofollow / unknown
    paid: str = "unknown"            # free / paid / unknown
    needs_login: bool = False
    needs_phone: bool = False
    needs_address: bool = False
    has_captcha: bool = False
    notes: list[str] = field(default_factory=list)


COMMENT_OPEN = ["leave a reply", "post a comment", "leave a comment", "add comment",
                'id="commentform"', "id='commentform'", 'name="comment"', "wp-comments-post.php"]
COMMENT_CLOSED = ["comments are closed", "commenting is closed", "comments closed"]
SUBMIT_WORDS = ["submit", "add your", "suggest a", "list your", "add a tool", "submit a tool",
                "submit your", "get listed", "add listing"]
PAID_WORDS = ["paid listing", "featured listing", "listing fee", "submission fee", "pay to submit",
              "sponsored post fee", "paid guest post", "price per post", "we charge", "$", "€", "£"]
FREE_WORDS = ["free listing", "free submission", "submit for free", "free to submit", "no fee",
              "we do not charge", "free of charge"]
GUEST_WORDS = ["write for us", "guest post", "guest author", "contributor guidelines",
               "become a contributor", "submit an article", "guest post guidelines"]


def check_page(url: str, expected_type: str, timeout: int = 20) -> PageCheck:
    pc = PageCheck()
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
    except requests.RequestException as e:
        pc.notes.append(f"页面抓取失败: {type(e).__name__}")
        return pc
    pc.fetched = True
    pc.http_status = r.status_code
    if r.status_code >= 400:
        pc.accepting = "no"
        pc.notes.append(f"HTTP {r.status_code}")
        return pc
    html = r.text
    low = html.lower()
    text = re.sub(r"<script.*?<\/script>|<style.*?</style>", " ", low, flags=re.S)

    has_comment_form = any(w in low for w in COMMENT_OPEN)
    comments_closed = any(w in low for w in COMMENT_CLOSED)
    has_guest = any(w in text for w in GUEST_WORDS)
    has_submit = any(w in text for w in SUBMIT_WORDS) and bool(
        re.search(r"<form|submit|typeform|google\.com/forms|forms\.gle|airtable", low))

    # 类型判定：页面内容优先
    if expected_type == "guest_post" or (has_guest and not has_comment_form):
        pc.detected_type = "guest_post"
    elif expected_type == "directory_resource" or (has_submit and not has_comment_form):
        pc.detected_type = "directory_resource"
    elif has_comment_form or expected_type == "blog_comment":
        pc.detected_type = "blog_comment"
    else:
        pc.detected_type = expected_type or "unknown"

    if pc.detected_type == "blog_comment":
        if comments_closed:
            pc.accepting = "no"
            pc.notes.append("评论已关闭")
        elif has_comment_form:
            pc.accepting = "yes"
        else:
            pc.accepting = "unknown"
            pc.notes.append("未发现评论框（可能需 JS 加载或需登录）")
    elif pc.detected_type == "directory_resource":
        pc.accepting = "yes" if has_submit else "unknown"
    elif pc.detected_type == "guest_post":
        if re.search(r"no longer accept|not accepting (guest|submissions)|closed for submissions", text):
            pc.accepting = "no"
            pc.notes.append("不再接受投稿")
        else:
            pc.accepting = "yes" if has_guest else "unknown"

    # 评论里的链接通常是 nofollow/ugc；目录站要看具体条款，页面上看不出就 unknown
    if pc.detected_type == "blog_comment" and has_comment_form:
        pc.link_rel = "nofollow"  # WordPress 等默认给评论链接加 nofollow/ugc，仅作提示
        pc.notes.append("评论链接一般为 nofollow/ugc")
    rels = re.findall(r'rel=["\']([^"\']+)["\']', low)
    if pc.detected_type != "blog_comment" and rels:
        if any("nofollow" in x for x in rels) and "dofollow" in text:
            pc.notes.append("页面同时提到 dofollow 且存在 nofollow 链接，需人工看条款")

    # 博客正文里的产品价格不算付费。只有评论本身收费才记 paid。
    # 目录站/客座：只有提交、收录或投稿本身收费，才记 paid，之后只记录、不提交。
    if pc.detected_type == "blog_comment":
        if re.search(r"paid comments?|comments? (?:are|is) paid|pay to comment|comment fee", text):
            pc.paid = "paid"
            pc.notes.append("评论需要付费，只记录不发布")
        elif any(w in text for w in FREE_WORDS):
            pc.paid = "free"
    else:
        if any(w in text for w in FREE_WORDS):
            pc.paid = "free"
        listing_paid = [
            "paid listing", "featured listing", "listing fee", "submission fee",
            "pay to submit", "sponsored post fee", "paid guest post", "price per post",
            "paid submission", "submission costs", "listing costs",
        ]
        fee_near_submit = re.search(
            r"(listing|submission|submit|inclusion|guest post)[^.]{0,50}(fee|paid|price|cost)|"
            r"(fee|price|cost)[^.]{0,30}(listing|submission|submit|guest post)",
            text,
        )
        if any(w in text for w in listing_paid) or fee_near_submit:
            pc.paid = "paid"
            pc.notes.append("提交或投稿需要付费，只记录不提交")

    pc.needs_login = bool(re.search(r"log ?in to (post|comment|submit)|you must be logged in|sign in to comment", text))
    pc.needs_phone = bool(re.search(r'name=["\']?(phone|tel)|type=["\']tel', low))
    pc.needs_address = bool(re.search(r'name=["\']?(address|street)', low))
    pc.has_captcha = bool(re.search(r"recaptcha|hcaptcha|turnstile|captcha", low))
    if pc.needs_login:
        pc.notes.append("需要登录")
    if pc.needs_phone:
        pc.notes.append("表单含电话字段")
    if pc.needs_address:
        pc.notes.append("表单含地址字段")
    if pc.has_captcha:
        pc.notes.append("有验证码")
    return pc


# ---------------------------------------------------------------- 评分
def score_row(dr: float | None, traffic: float | None, pc: PageCheck, th: dict) -> tuple[int, list[str]]:
    """0-100 分。DR 权重 45，流量权重 35，页面状态 20。阈值均为建议值。"""
    reasons: list[str] = []
    s = 0.0
    if dr is not None:
        s += 45 * min(dr, 100) / 100
    if traffic is not None:
        s += 35 * min(math.log10(traffic + 1) / 5, 1.0)  # 10 万月访问约满分
    if pc.accepting == "yes":
        s += 15
    elif pc.accepting == "unknown":
        s += 7
    if pc.paid == "free":
        s += 5
    if pc.paid == "paid":
        reasons.append("付费")
    return int(round(s)), reasons


def decide_status(dr, traffic, pc: PageCheck, th: dict) -> str:
    if pc.http_status and pc.http_status >= 400:
        return "skipped_dead_page"
    if pc.accepting == "no":
        return "skipped_closed"
    if pc.paid == "paid":
        return "skipped_paid"
    if dr is not None and dr < th["min_dr"]:
        return "skipped_low_dr"
    if traffic is not None and traffic < th["min_traffic"]:
        return "skipped_low_traffic"
    if pc.detected_type == "directory_resource" and (pc.needs_phone or pc.needs_address) and not th["allow_phone_address"]:
        return "skipped_phone_or_address"
    if pc.detected_type == "directory_resource":
        return "qualified_auto_fill"      # 可自动填免费提交表单
    if pc.detected_type in ("blog_comment", "guest_post"):
        return "qualified_draft"          # 只起草，发送前需用户确认
    return "review"


# ---------------------------------------------------------------- 主流程
def lookup_metrics(domains: list[str]) -> None:
    key = load_rapidapi_key()
    if not key:
        sys.exit("缺少 RAPIDAPI_KEY")
    dr_map = rapid_ahrefs_dr(domains, key)
    traffic, countries = rapid_ahrefs_overview(domains, key)
    visits, sources = rapid_similarweb(domains, key)
    for d in domains:
        print(json.dumps({
            "domain": d,
            "DR": dr_map.get(d),
            "ahrefs_organic_traffic": traffic.get(d),
            "ahrefs_countries": countries.get(d),
            "similarweb_visits": visits.get(d),
            "similarweb_sources": sources.get(d),
        }, ensure_ascii=False))


def run(args) -> str:
    if args.lookup:
        lookup_metrics([x.strip() for x in args.lookup.split(",") if x.strip()])
        return ""
    th = {"min_dr": args.min_dr, "min_traffic": args.min_traffic,
          "allow_phone_address": args.allow_phone_address}
    own = registered_domain(args.site_url) if args.site_url else ""
    queries = build_queries(args.keyword, args.niche)
    if args.types:
        keep = set(args.types.split(","))
        queries = [q for q in queries if q[1] in keep]

    serp_key = os.environ.get("SERPAPI_API_KEY", "")
    mock = None
    if args.mock:
        with open(args.mock_file, encoding="utf-8") as f:
            mock = json.load(f)

    hits: list[dict] = []
    for q, expected in queries:
        if mock is not None:
            res = [dict(x, query=q) for x in mock["serp"].get(q, [])]
        else:
            rapid_key_for_serp = load_rapidapi_key()
            if rapid_key_for_serp and not serp_key:
                res = rapid_serp_search(q, rapid_key_for_serp, args.pages)
            elif serp_key:
                res = serpapi_search(q, serp_key, args.pages, args.gl, args.hl)
            else:
                sys.exit("缺少搜索接口的 key（或使用 --mock 离线测试）")
        kept = []
        dropped = 0
        for x in res:
            x["expected"] = expected
            if "inurl:blog" in q.lower() and "blog" not in (x.get("url") or "").lower():
                dropped += 1
                continue
            kept.append(x)
        hits.extend(kept)
        extra = f"，其中网址不含 blog 的丢掉 {dropped} 条" if dropped else ""
        print(f"[serp] {q!r}: {len(kept)} 条{extra}", file=sys.stderr)

    # 去重：同一注册域名只保留第一条
    seen: dict[str, dict] = {}
    for h in hits:
        d = registered_domain(h["url"])
        if not d or d in NOISE_DOMAINS or (own and d == own) or h["url"].startswith("[SITE_URL]"):
            continue
        if d not in seen:
            h["domain"] = d
            seen[d] = h
    rows = list(seen.values())
    if args.max_domains:
        rows = rows[: args.max_domains]
    domains = [r["domain"] for r in rows]
    print(f"[dedupe] {len(hits)} 条结果 -> {len(domains)} 个域名", file=sys.stderr)

    dr_map: dict[str, float] = {}
    tr_map: dict[str, float] = {}
    extra_notes: dict[str, str] = {}
    rapid_key = load_rapidapi_key()
    if mock is not None:
        dr_map = mock.get("dr", {})
        tr_map = mock.get("traffic", {})
    else:
        if rapid_key and domains:
            dr_map = rapid_ahrefs_dr(domains, rapid_key)
            tr_map, countries = rapid_ahrefs_overview(domains, rapid_key)
            for d, note in countries.items():
                extra_notes[d] = "ahrefs_countries " + note
            visits, sources = rapid_similarweb(domains, rapid_key)
            for d, v in visits.items():
                if d not in tr_map:
                    tr_map[d] = v
                extra_notes[d] = "; ".join(x for x in [extra_notes.get(d, ""), f"similarweb_visits={int(round(v))}", sources.get(d, "")] if x)
            for d, note in sources.items():
                if d not in visits:
                    extra_notes[d] = "; ".join(x for x in [extra_notes.get(d, ""), note] if x)
        else:
            if os.environ.get("AHREFS_API_KEY") and domains:
                dr_map = ahrefs_dr(domains, os.environ["AHREFS_API_KEY"])
            if os.environ.get("DATAFORSEO_LOGIN") and os.environ.get("DATAFORSEO_PASSWORD") and domains:
                tr_map = dataforseo_traffic(domains, os.environ["DATAFORSEO_LOGIN"],
                                            os.environ["DATAFORSEO_PASSWORD"])

    out_rows = []
    for r in rows:
        d = r["domain"]
        if mock is not None:
            pcdata = mock.get("pages", {}).get(r["url"])
            pc = PageCheck(**pcdata) if pcdata else PageCheck(fetched=False)
        elif args.no_page_check:
            pc = PageCheck(detected_type=r["expected"])
        else:
            pc = check_page(r["url"], r["expected"])
            time.sleep(args.delay)
        dr = dr_map.get(d)
        tr = tr_map.get(d)
        score, reasons = score_row(dr, tr, pc, th)
        status = decide_status(dr, tr, pc, th)
        notes = [f"score={score}", f"title={r.get('title','')[:80]}"] + pc.notes + reasons
        if extra_notes.get(d):
            notes.append(extra_notes[d])
        out_rows.append({
            "query": r["query"], "url": r["url"], "domain": d,
            "type": pc.detected_type or r["expected"],
            "DR": "" if dr is None else round(dr, 1),
            "traffic": "" if tr is None else int(round(tr)),
            "dofollow/nofollow": pc.link_rel, "paid/free": pc.paid,
            "status": status, "notes": "; ".join(n for n in notes if n),
            "_score": score,
        })

    out_rows.sort(key=lambda x: (-x["_score"], x["domain"]))
    out = args.output or f"opportunities_{dt.date.today().isoformat()}.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out_rows)
    print(f"[done] {len(out_rows)} 行 -> {out}", file=sys.stderr)
    return out



def install_quota_log(path: str) -> None:
    """把 RapidAPI 的额度响应头追加写入 path。不记录密钥。"""
    original_get = requests.get

    def logged_get(url, *args, **kwargs):
        response = original_get(url, *args, **kwargs)
        host = (kwargs.get("headers") or {}).get("X-RapidAPI-Host")
        if host:
            quota = {
                key.lower(): value
                for key, value in response.headers.items()
                if key.lower().startswith("x-ratelimit")
            }
            params = kwargs.get("params") or {}
            record = {
                "host": host,
                "status": response.status_code,
                "q": params.get("q") or params.get("target") or params.get("domain"),
                "start": params.get("start"),
                "quota": quota,
            }
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return response

    requests.get = logged_get


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--keyword", default="", help="产品关键词，例如 [PRODUCT_KEYWORD]")
    p.add_argument("--lookup", default="", help="只查这些域名的 DR、流量和来源，逗号分隔，不搜索")
    p.add_argument("--niche", default="ai", help="行业词，用于导航站/客座博客语法，默认 ai")
    p.add_argument("--site-url", default="", help="自家站点 [SITE_URL]，用于排除自己")
    p.add_argument("--pages", type=int, default=3, help="每个查询取几页（每页 10 条），默认 3")
    p.add_argument("--gl", default="us")
    p.add_argument("--hl", default="en")
    p.add_argument("--types", default="", help="只跑部分类型，逗号分隔：blog_comment,directory_resource,guest_post")
    p.add_argument("--min-dr", type=float, default=20, help="建议阈值：DR 低于此值跳过")
    p.add_argument("--min-traffic", type=float, default=500, help="建议阈值：预估月自然流量低于此值跳过")
    p.add_argument("--allow-phone-address", action="store_true", help="允许电话/地址必填的表单（默认跳过）")
    p.add_argument("--max-domains", type=int, default=0)
    p.add_argument("--no-page-check", action="store_true")
    p.add_argument("--delay", type=float, default=1.0, help="抓页面间隔秒数")
    p.add_argument("--output", default="")
    p.add_argument("--mock", action="store_true", help="用模拟数据离线运行")
    p.add_argument("--quota-log", default="", help="把 RapidAPI 额度响应头追加写入这个文件，不记录密钥")
    p.add_argument("--mock-file", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "mock_responses.json"))
    args = p.parse_args()
    if args.quota_log:
        install_quota_log(args.quota_log)
    if not args.lookup and not args.keyword:
        p.error("需要 --keyword，或用 --lookup 只查指标")
    run(args)


if __name__ == "__main__":
    main()
