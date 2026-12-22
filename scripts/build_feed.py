#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""台账 + 事实基座 + 研报种子 → 页面数据源（facts.json / reports.json / ps-data.js）。

流水线：采集（fetch_daily.py）→ 台账 data/ledger.csv（判级、归并、留证）→ 本脚本 → 页面
用法： python3 scripts/build_feed.py [--date 2026-12-22]
输出： data/facts.json  data/reports.json  data/ps-data.js  out/数据校验.txt
规则：
 1. 台账事件按链接/标题去重，已在基座中的不重复入库；
 2. 新事件续编 F 编号（从基座最大编号 +1 起）；
 3. 页码字段映射：s=来源 u=链接 dt=日期 lv=来源类型；th=[模块,首标签]；
 4. 关键数值从「事实」中抽取首个数字串，抽不到回落级别；
 5. 页面数据源始终可被页面 script 直读（同源，无需跨域）。
"""
import argparse, csv, json, os, re, sys
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data")
MODULES = ["宏观经济", "政策法规", "消费信贷", "信用卡", "支付收单", "AI赋能"]
NUM = re.compile(r"\d[\d.,]*(?:\s*[—\-~至]\s*\d[\d.,]*)?\s*(?:万亿元|亿元|万元|元|亿张|万张|张|亿户|万户|个百分点|BP|%|倍|条|家)?")


def load_json(name):
    p = os.path.join(D, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []


def pick_num(text):
    m = NUM.search(text or "")
    return m.group(0).strip() if m else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now(timezone(timedelta(hours=8))).date().isoformat())
    a = ap.parse_args()

    facts = load_json("base_facts.json")
    reports = load_json("reports_seed.json")

    # 研报池（各研报源采集结果）合并进研报库，按链接去重，按发布日倒序
    pool_path = os.path.join(D, "reports_pool.csv")
    if os.path.exists(pool_path):
        su = {(x.get("u") or "").strip() for x in reports}
        st = {(x.get("t") or "").strip() for x in reports}
        with open(pool_path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                u, t = (r.get("链接") or "").strip(), (r.get("标题") or "").strip()
                if not t or u in su or t in st:
                    continue
                reports.append({"o": r.get("机构", ""), "t": t, "ty": (r.get("类型") or "") + "·中债",
                                "d": r.get("日期", ""), "pdf": False, "p": r.get("摘要", ""), "u": u})
                su.add(u); st.add(t)
    seen_r, uniq = set(), []
    for x in reports:
        k = (x.get("t") or "").strip() or (x.get("u") or "").strip()
        if k in seen_r: continue
        seen_r.add(k); uniq.append(x)
    reports = uniq
    reports.sort(key=lambda x: str(x.get("d", "")), reverse=True)
    rows, warn = [], []
    with open(os.path.join(D, "ledger.csv"), encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 2):
            if r.get("模块") not in MODULES:
                warn.append(f"第{i}行 模块「{r.get('模块')}」不在六模块内")
            if r.get("级别") == "红" and not (r.get("留存") or "").strip():
                warn.append(f"第{i}行 红级缺留存")
            if r.get("来源类型") in ("媒体", "解读号") and r.get("级别") == "红":
                warn.append(f"第{i}行 二手源判红，已降为橙")
                r["级别"] = "橙"
            rows.append(r)

    seen_u = {(x.get("u") or "").strip() for x in facts}
    seen_t = {(x.get("t") or "").strip() for x in facts}
    nid = max([int(str(x["id"]).lstrip("F")) for x in facts if str(x.get("id", "")).startswith("F")] or [0])
    added = 0
    for r in rows:
        u, t = (r.get("链接") or "").strip(), (r.get("标题") or "").strip()
        if (u and u in seen_u) or t in seen_t:
            continue
        nid += 1
        tags = [x for x in (r.get("标签") or "").split(",") if x.strip()][:1]
        facts.append({
            "id": f"F{nid}", "th": [r["模块"]] + tags, "v": pick_num(r.get("事实", "")) or r.get("级别", ""),
            "t": t, "d": (r.get("事实") or "").strip(), "s": r.get("来源", ""), "u": u,
            "dt": r.get("日期", ""), "lv": r.get("来源类型", ""),
        })
        seen_u.add(u); seen_t.add(t); added += 1

    facts.sort(key=lambda x: str(x.get("dt", "")))
    payload = {"at": a.date + " 08:30", "newCount": added, "facts": facts, "reports": reports}
    json.dump(facts, open(os.path.join(D, "facts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(reports, open(os.path.join(D, "reports.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(payload, open(os.path.join(D, "ps-data.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    js = "window.__PS_DATA__=" + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n"
    open(os.path.join(D, "ps-data.js"), "w", encoding="utf-8").write(js)
    open(os.path.join(os.path.dirname(ROOT), "ps-data.js"), "w", encoding="utf-8").write(js)  # 发布用同源副本

    os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)
    lines = [f"生成时间 {a.date}", f"事实库 {len(facts)} 条（本轮新增 {added}）", f"研报库 {len(reports)} 篇",
             f"台账事件 {len(rows)} 条"]
    lv = {}
    for r in rows: lv[r.get("级别", "")] = lv.get(r.get("级别", ""), 0) + 1
    lines.append("台账级别分布 " + " / ".join(f"{k}{v}" for k, v in sorted(lv.items())))
    lines.append("警告 " + (f"{len(warn)} 条" if warn else "无"))
    lines += ["  " + w for w in warn]
    open(os.path.join(ROOT, "out", "数据校验.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
