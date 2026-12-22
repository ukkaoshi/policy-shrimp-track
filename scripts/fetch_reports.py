#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""研报源采集：中国债券信息网（中债研报·研究报告 / 专题报告）→ 消费金融相关条目入研报池。

用法： python3 scripts/fetch_reports.py [--max-page 25]
输出： data/reports_pool.csv（供 build_feed.py 合并进页面研报库）、out/研报采集日志.txt
纪律：只收录标题或专辑目录命中消费金融关键词的条目；摘要取详情页真实目录，不编写。
"""
import argparse, csv, json, os, re, ssl, sys, time, urllib.request
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D, OUT = os.path.join(ROOT, "data"), os.path.join(ROOT, "out")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
COLS = [("研究报告", "https://www.chinabond.com.cn/yjfx/yjfx_zzyb/zzyb_yjbg/"),
        ("专题报告", "https://www.chinabond.com.cn/yjfx/yjfx_zzyb/zzyb_ztbg_ath/")]
KW = ["消费金融", "消费贷", "消费信贷", "信用卡", "普惠金融", "小额贷款", "个人贷款", "零售信贷",
      "分期", "助贷", "汽车金融", "资产证券化", "ABS"]


def get(url, tries=2):
    for _ in range(tries):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25, context=CTX).read()
            for enc in ("utf-8", "gb18030"):
                try: return raw.decode(enc)
                except UnicodeDecodeError: continue
        except Exception:
            time.sleep(1)
    return ""


def parse_list(html):
    out = []
    for b in re.split(r'class="rightListContent"', html)[1:]:
        m = re.search(r"<a href='(https?://[^']+)'.*?title='([^']+)'", b, re.S)
        d = re.search(r'rightListTime[^>]*>\s*([\d/]{8,10})', b)
        if m: out.append({"u": m.group(1), "t": re.sub(r"\s+", " ", m.group(2)).strip(),
                          "d": d.group(1).replace("/", "-") if d else ""})
    return out


def parse_toc(html, title=""):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", "", html, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t); t = re.sub(r"&nbsp;?", " ", t); t = re.sub(r"\s+", " ", t)
    seg = t.split("发布时间")[0]
    if "当前位置" in seg: seg = seg.split("当前位置")[-1]
    if title: seg = seg.replace(title, "")
    seg = seg.strip(" :：>-—")
    parts = [p.strip(" .;，。") for p in re.split(r"(?<!\d)\d{1,2}\.\s*", seg) if len(p.strip()) > 8]
    parts = [p for p in parts if "。" not in p[:4]]
    if len(parts) >= 2: return parts[:6]
    return [seg[:170]] if len(seg) > 12 else []


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--max-page", type=int, default=25); a = ap.parse_args()
    log, seen, rows = [], set(), []
    for col, base in COLS:
        total, hit = 0, 0
        for p in range(0, a.max_page):
            url = base + ("index.html" if p == 0 else f"index_{p}.html")
            html = get(url)
            items = parse_list(html) if html else []
            if not items:
                if p: log.append(f"[END] {col} 第{p}页终止"); break
                log.append(f"[SKIP] {col} 首页不可读"); break
            new = [x for x in items if x["u"] not in seen]
            for it in new: seen.add(it["u"])
            total += len(new)
            for it in new:
                if not any(k in it["t"] for k in KW): continue
                hit += 1
                toc = parse_toc(get(it["u"]), it["t"])
                if len(toc) >= 2: abstract = "专辑收录：" + "；".join(toc) + "。"
                elif toc: abstract = toc[0]
                else: abstract = f"{col}原文，发布日 {it['d']}，链接为官方页。"
                rows.append({"机构": "中国债券信息网·中债研报", "标题": it["t"], "类型": col,
                             "日期": it["d"], "摘要": abstract[:220], "链接": it["u"]})
            if not new: log.append(f"[END] {col} 无新增，止于第{p}页"); break
            time.sleep(0.4)
        log.append(f"[OK] {col} 抓取 {total} 条，命中消费金融关键词 {hit} 条")
    # 合并历史池，按链接去重
    pool = {}
    path = os.path.join(D, "reports_pool.csv")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f): pool[r["链接"]] = r
    add = 0
    for r in rows:
        if r["链接"] not in pool: pool[r["链接"]] = r; add += 1
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["机构", "标题", "类型", "日期", "摘要", "链接"]); w.writeheader()
        for r in sorted(pool.values(), key=lambda x: x["日期"], reverse=True): w.writerow(r)
    os.makedirs(OUT, exist_ok=True)
    head = [f"采集日 {date.today().isoformat()}", f"研报池 {len(pool)} 篇（本轮新增 {add}）", ""]
    open(os.path.join(OUT, "研报采集日志.txt"), "w", encoding="utf-8").write("\n".join(head + log) + "\n")
    print("\n".join(head + log))
    return 0


if __name__ == "__main__":
    sys.exit(main())
