#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""白名单自动入库：只放行权威域名的一手原文，无人值守写进台账（灰级）。

设计取舍：
 1. 域名白名单＝监管与官方协会/基础设施，媒体、解读号、聚合站一律不放行；
 2. 必须能抓到原文页并抽到实质文字，抓不到就跳过（宁缺不编）；
 3. 自动入库只给「灰」级——影响与动作涉及本行决策，留给人判；灰只入台账，不占晨报版面；
 4. 文号与关键数字按正则抽取，写入「事实」字段，可回溯。

用法： python3 scripts/auto_ingest.py [--limit 8] [--date 2026-12-22]
输入： data/candidates.csv（fetch_daily.py 产出）
输出： 追加 data/ledger.csv，写 out/自动入库日志.txt
"""
import argparse, csv, hashlib, json, os, re, ssl, sys, time, urllib.request
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D, OUT = os.path.join(ROOT, "data"), os.path.join(ROOT, "out")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE

# 权威域名白名单（一手发布主体）
WHITELIST = {
    "gov.cn": "中国政府网", "pbc.gov.cn": "中国人民银行", "nfra.gov.cn": "金融监管总局",
    "mof.gov.cn": "财政部", "ndrc.gov.cn": "国家发展改革委", "stats.gov.cn": "国家统计局",
    "pcac.org.cn": "中国支付清算协会", "china-cba.net": "中国银行业协会",
    "chinabond.com.cn": "中国债券信息网", "yindeng.com.cn": "银登中心",
    "sse.com.cn": "上交所", "szse.cn": "深交所", "nifa.org.cn": "中国互联网金融协会",
}
RED = ["施行", "停止", "不得超过", "纳入名单", "下调至", "废止", "禁止"]
ORANGE = ["征求意见", "试点", "调整", "上线", "优化", "发布", "印发", "通知"]
DOCNO = re.compile(r"[（(]?(?:[\u4e00-\u9fa5]{2,8})?〔\d{4}〕\d{1,4}号[)）]?")
NUM = re.compile(r"\d[\d,.]*\s*(?:万亿元|亿元|万元|元|亿张|万张|亿户|万户|%|个百分点|BP|倍)")
REL = ["消费金融", "消费贷", "消费信贷", "信用卡", "分期", "助贷", "个人贷款", "零售信贷",
       "收单", "支付", "商户", "征信", "不良", "贴息", "小额贷款", "商业银行", "发卡"]
MODS = [("政策法规", ["办法", "规定", "通知", "细则", "规范", "征求意见", "条例", "决定"]),
        ("信用卡", ["信用卡", "分期", "发卡", "透支", "免息", "账单"]),
        ("消费信贷", ["消费贷", "消费金融", "助贷", "联合贷", "个人贷款", "不良"]),
        ("支付收单", ["收单", "受理", "清算", "商户", "条码支付", "手续费"]),
        ("宏观经济", ["社零", "社会消费品零售", "货币政策", "金融运行", "统计数据"]),
        ("AI赋能", ["人工智能", "大模型", "算法", "智能风控"])]


TRACKS = [("宏观经济与消费信贷环境", ["社零", "社会消费品零售", "住户贷款", "住户", "短期消费贷款", "社融", "LPR", "降息", "降准", "CPI", "财政贴息", "以旧换新", "提振消费", "扩大内需"]),
          ("行业政策与监管", ["办法", "规定", "通知", "细则", "规范", "征求意见", "明示", "综合融资成本", "不得超过", "施行", "助贷", "催收", "处罚"]),
          ("同业公司动态", ["年报", "半年报", "季报", "信用卡中心", "消费金融公司", "不良率", "发卡", "交易额", "贷款余额", "增资", "大模型"]),
          ("产品与定价", ["年化利率", "分期费率", "手续费", "期数", "额度", "定价", "息费", "违约金", "提前还款", "现金分期", "账单分期"]),
          ("营销活动", ["立减", "满减", "返现", "积分", "分期红包", "免息券", "权益", "联名卡", "首绑", "开卡礼", "限时"])]


def track_of(text, given=""):
    if given: return given
    for name, kws in TRACKS:
        if any(k in text for k in kws): return name
    return ""


def bjdate():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def host_ok(url):
    for d, name in WHITELIST.items():
        if re.search(r"(^|\.)" + re.escape(d) + r"($|/)", url):
            return d, name
    return None, None


def fetch(url):
    for _ in range(2):
        try:
            raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25, context=CTX).read()
            for enc in ("utf-8", "gb18030"):
                try: return raw.decode(enc)
                except UnicodeDecodeError: continue
        except Exception:
            time.sleep(1.2)
    return ""


def text_of(html):
    t = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t); t = re.sub(r"&nbsp;?", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def pick_fact(txt, title):
    body = txt.replace(title, " ")
    cands = [s.strip() for s in re.split(r"[。！？；]", body) if 40 <= len(s.strip()) <= 220]
    withnum = [s for s in cands if NUM.search(s)]
    pick = (withnum or cands or [""])[0]
    return pick[:200]


def module_of(text):
    for mod, kws in MODS:
        if any(k in text for k in kws): return mod
    return "政策法规"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--date", default=bjdate())
    a = ap.parse_args()
    cand_path = os.path.join(D, "candidates.csv")
    log, added = [], 0
    if not os.path.exists(cand_path):
        print("无候选文件，跳过"); return 0

    # 既有去重键：台账链接 + 事实基座链接/标题
    ledger_path = os.path.join(D, "ledger.csv")
    seen_u, seen_t = set(), set()
    with open(ledger_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r.get("链接"): seen_u.add(r["链接"].strip())
        if r.get("标题"): seen_t.add(r["标题"].strip())
    base = json.load(open(os.path.join(D, "base_facts.json"), encoding="utf-8"))
    for x in base:
        if x.get("u"): seen_u.add(x["u"].strip())
        if x.get("t"): seen_t.add(x["t"].strip())

    with open(cand_path, encoding="utf-8-sig", newline="") as f:
        cands = list(csv.DictReader(f))
    for c in cands:
        if added >= a.limit: break
        u, t = (c.get("链接") or "").strip(), (c.get("标题") or "").strip()
        if not u or not t or u in seen_u or t in seen_t: continue
        if not any(k in t for k in REL): continue   # 相关性闸门：题不对口的政策不入库
        dom, name = host_ok(u)
        if not dom: continue
        html = fetch(u)
        if not html: log.append(f"[SKIP] {name} 原文抓取失败 {t[:26]}"); continue
        txt = text_of(html)
        fact = pick_fact(txt, t)
        if len(fact) < 30: log.append(f"[SKIP] {name} 正文过短（可能为列表页） {t[:26]}"); continue
        doc = DOCNO.search(txt)
        level = "灰"
        if doc and any(k in t for k in RED): level = "橙"   # 有文号且动作为硬约束才升橙，影响与动作仍留人判
        rows.append({
            "事件ID": "AUTO-" + hashlib.md5(u.encode()).hexdigest()[:8].upper(),
            "日期": a.date, "模块": module_of(t + " " + fact), "级别": level,
            "标题": t, "事实": (f"{name}：{fact}").replace("\n", " "),
            "影响": "", "动作": "", "来源": f"{name}（{dom}）", "来源类型": "官网",
            "链接": u, "留存": "", "生效日": "", "截止日": "",
            "标签": "自动入库" + ("｜主线:" + track_of(t + " " + fact, c.get("主线") or "") if track_of(t + " " + fact, c.get("主线") or "") else ""),
        })
        seen_u.add(u); seen_t.add(t); added += 1
        log.append(f"[IN] {name} {level} {t[:34]}")

    if added:
        cols = ["事件ID", "日期", "模块", "级别", "标题", "事实", "影响", "动作",
                "来源", "来源类型", "链接", "留存", "生效日", "截止日", "标签"]
        with open(ledger_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols); w.writeheader()
            for r in rows: w.writerow({k: r.get(k, "") for k in cols})
    os.makedirs(OUT, exist_ok=True)
    head = [f"执行日 {a.date}", f"自动入库 {added} 条（灰级，影响/动作待人判）", ""]
    open(os.path.join(OUT, "自动入库日志.txt"), "w", encoding="utf-8").write("\n".join(head + log) + "\n")
    print("\n".join(head + log))
    return 0


if __name__ == "__main__":
    sys.exit(main())
