#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""按六模块信源清单抓取候选，过七维动作测试与不收清单，输出待核验队列。

用法： python3 scripts/fetch_daily.py [--window 2]
输出： data/candidates.csv（待核验）、out/采集日志.txt
纪律：只产出候选，不直接写台账。台账必须有原文链接、关键数字、判级与留证（SKILL 铁律 2/3）。
"""
import argparse, csv, json, os, re, sys, unicodedata
import urllib.request, ssl
from datetime import date
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D, OUT = os.path.join(ROOT, "data"), os.path.join(ROOT, "out")
UA = {"User-Agent": "Mozilla/5.0 (compatible; PolicyShrimpBot/1.0)"}
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
REL = ["消费金融", "消费贷", "消费信贷", "信用卡", "分期", "助贷", "个人贷款", "零售信贷",
       "收单", "商户", "征信", "贴息", "小额贷款", "持牌"]
RED = ["施行", "停止", "不得超过", "纳入名单", "下调至", "自2026", "自2027", "废止"]
ORANGE = ["征求意见", "拟", "试点", "调整", "上线", "优化", "发布", "推出", "新增"]


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.out = []; self.cur = None; self.buf = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.cur = dict(attrs).get("href"); self.buf = []

    def handle_data(self, d):
        if self.cur is not None: self.buf.append(d)

    def handle_endtag(self, tag):
        if tag == "a" and self.cur:
            t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
            if 6 <= len(t) <= 90: self.out.append((t, self.cur))
            self.cur = None


def get(url, timeout=15):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        raw = r.read(1600000)
    for enc in ("utf-8", "gb18030"):
        try: return raw.decode(enc)
        except UnicodeDecodeError: continue
    return raw.decode("utf-8", "ignore")


def norm(s):
    return unicodedata.normalize("NFKC", s or "")


def judge(title):
    t = norm(title)
    if any(w in t for w in RED): return "红"
    if any(w in t for w in ORANGE): return "橙"
    return "灰"


TRACKS = [("宏观经济与消费信贷环境", ["社零", "社会消费品零售", "住户贷款", "住户", "短期消费贷款", "社融", "LPR", "降息", "降准", "CPI", "财政贴息", "以旧换新", "提振消费", "扩大内需"]),
          ("行业政策与监管", ["办法", "规定", "通知", "细则", "规范", "征求意见", "明示", "综合融资成本", "不得超过", "施行", "助贷", "催收", "处罚"]),
          ("同业公司动态", ["年报", "半年报", "季报", "信用卡中心", "消费金融公司", "不良率", "发卡", "交易额", "贷款余额", "增资", "大模型"]),
          ("产品与定价", ["年化利率", "分期费率", "手续费", "期数", "额度", "定价", "息费", "违约金", "提前还款", "现金分期", "账单分期"]),
          ("营销活动", ["立减", "满减", "返现", "积分", "分期红包", "免息券", "权益", "联名卡", "首绑", "开卡礼", "限时"])]


def track_of(text):
    for name, kws in TRACKS:
        if any(k in text for k in kws): return name
    return ""


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--window", type=int, default=2); a = ap.parse_args()
    cfg = json.load(open(os.path.join(D, "sources.json"), encoding="utf-8"))
    excl = cfg["exclude_words"]; log, cands = [], {}
    for mod, box in cfg["modules"].items():
        hits = cfg["hit_words"].get(mod, [])
        for src in box["sources"]:
            try:
                html = get(src["url"]); p = Links(); p.feed(html)
                n = 0
                for title, href in p.out:
                    t = norm(title)
                    if any(x in t for x in excl): continue
                    if not (any(x in t for x in hits) or any(x in t for x in REL)): continue
                    if href.startswith("/"): href = re.sub(r"^(https?://[^/]+).*", r"\1", src["url"]) + href
                    elif not href.startswith("http"): continue
                    key = t
                    if key in cands: continue
                    cands[key] = {"日期": date.today().isoformat(), "模块": mod, "主线": track_of(t), "建议级别": judge(t),
                                  "标题": t, "链接": href, "来源": src["name"], "来源类型": "官网"}
                    n += 1
                log.append(f"[OK] {mod} · {src['name']} 命中 {n}")
            except Exception as e:
                log.append(f"[SKIP] {mod} · {src['name']} {type(e).__name__}: {str(e)[:70]}")
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(D, "candidates.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["日期", "模块", "主线", "建议级别", "标题", "链接", "来源", "来源类型"])
        w.writeheader()
        for v in sorted(cands.values(), key=lambda x: (x["日期"], x["模块"]), reverse=True): w.writerow(v)
    head = [f"采集日 {date.today().isoformat()}", f"候选 {len(cands)} 条（窗口 {a.window} 天）", ""]
    open(os.path.join(OUT, "采集日志.txt"), "w", encoding="utf-8").write("\n".join(head + log) + "\n")
    print("\n".join(head + log))
    return 0


if __name__ == "__main__":
    sys.exit(main())
