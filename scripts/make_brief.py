#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从行业动态台账 CSV 生成晨报、红卡与校验报告。

用法：
    python3 make_brief.py --ledger 台账.csv --date 2026-12-21 --outdir ./out

台账字段（缺列会报错，空值按级别校验）：
    事件ID 日期 模块 级别 标题 事实 影响 动作 来源 来源类型 链接 留存 生效日 截止日 标签

校验规则：
    1. 事件ID、日期、模块、级别、标题、事实、来源、来源类型、链接 必填
    2. 级别为红或橙时，影响与动作必填
    3. 级别为红时，留存必填
    4. 来源类型为解读号或媒体时，级别不得为红
    5. 模块必须属于六模块之一
    6. 同一事件ID保留日期最新的一条，其余按重复计入警告
    7. 生效日/截止日能解析为 YYYY-MM-DD（可空）

产物：
    晨报_<日期>.md   三条要闻 + 关键数据 + 近两周日历
    红卡_<日期>.md   近 N 天红级事件，一事件一卡
    校验报告.txt     错误、警告与统计
"""

import argparse
import csv
import os
import sys
from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta

MODULES = ["宏观经济", "政策法规", "消费信贷", "信用卡", "支付收单", "AI赋能"]
LEVELS = {"红": 3, "橙": 2, "灰": 1}
SECOND_HAND = {"解读号", "媒体"}
REQUIRED = ["事件ID", "日期", "模块", "级别", "标题", "事实", "来源", "来源类型", "链接"]
COLUMNS = REQUIRED + ["影响", "动作", "留存", "生效日", "截止日", "标签"]
DEFAULT_WINDOW = 3


def parse_date(text, field, row_no, errors):
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    errors.append(f"第 {row_no} 行：{field} 无法解析为日期（{text}）")
    return None


def read_ledger(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        rows = [dict(r) for r in reader]
    return rows, missing


def validate(rows):
    errors, warnings = [], []
    clean = []
    for idx, raw in enumerate(rows, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in raw.items() if k}
        if not any(row.values()):
            continue
        for field in REQUIRED:
            if not row.get(field):
                errors.append(f"第 {idx} 行：缺少必填字段「{field}」")

        level = row.get("级别", "")
        if level and level not in LEVELS:
            errors.append(f"第 {idx} 行：级别「{level}」不在 红/橙/灰 之内")

        module = row.get("模块", "")
        if module and module not in MODULES:
            errors.append(f"第 {idx} 行：模块「{module}」不在六模块之内")

        if level in ("红", "橙"):
            for field in ("影响", "动作"):
                if not row.get(field):
                    errors.append(f"第 {idx} 行：{level}级条目缺少「{field}」")

        if level == "红" and not row.get("留存"):
            errors.append(f"第 {idx} 行：红级条目缺少「留存」（截屏或存档位置）")

        src_type = row.get("来源类型", "")
        if level == "红" and src_type in SECOND_HAND:
            errors.append(f"第 {idx} 行：来源类型为「{src_type}」，不得判红；请回溯一手原文或降为橙")

        row["_日期"] = parse_date(row.get("日期"), "日期", idx, errors)
        row["_生效日"] = parse_date(row.get("生效日"), "生效日", idx, errors)
        row["_截止日"] = parse_date(row.get("截止日"), "截止日", idx, errors)
        clean.append(row)

    # 去重：同一事件ID 保留日期最新的一条
    kept = OrderedDict()
    for row in clean:
        eid = row.get("事件ID")
        if not eid:
            continue
        prev = kept.get(eid)
        if prev is None:
            kept[eid] = row
            continue
        prev_date = prev.get("_日期") or date.min
        cur_date = row.get("_日期") or date.min
        if cur_date >= prev_date:
            kept[eid] = row
        warnings.append(f"事件ID {eid} 重复出现，已保留日期最新的一条")

    return list(kept.values()), errors, warnings


def fact_line(row):
    return f"{row.get('标题','')}｜{row.get('事实','')}（{row.get('来源','')}）"


def build_brief(rows, day, days, window):
    start = day - timedelta(days=window)
    news = [r for r in rows
            if r.get("级别") in ("红", "橙")
            and r.get("_日期") and start <= r["_日期"] <= day]
    news.sort(key=lambda r: (-LEVELS.get(r.get("级别"), 0), -(r.get("_日期") or date.min).toordinal()))
    top = news[:3]

    metrics = [r for r in rows
               if r.get("_日期") and r["_日期"] <= day
               and ("数据" in r.get("标签", "") or (r.get("模块") == "宏观经济" and r.get("来源类型") in ("财报", "统计")))]
    metrics.sort(key=lambda r: -(r.get("_日期") or date.min).toordinal())
    metric_line = "｜".join(fact_line(r) for r in metrics[:5]) or "（本日无更新数据）"

    end = day + timedelta(days=days)
    cal = []
    for r in rows:
        for key, label in (("_生效日", "生效"), ("_截止日", "截止")):
            d = r.get(key)
            if d and day <= d <= end:
                cal.append((d, label, r.get("标题", ""), r.get("模块", "")))
    cal.sort()

    out = [f"【政策虾·晨报】{day.isoformat()} {['周一','周二','周三','周四','周五','周六','周日'][day.weekday()]}", ""]
    out.append("一、三条要闻")
    if not top:
        out.append(f"（近 {window} 日无红橙级事件，按灰级入库处理）")
    for i, r in enumerate(top, 1):
        out.append(f"{i}) {r.get('标题','')}（{r.get('级别','')}·{r.get('模块','')}）")
        out.append(f"   事实：{r.get('事实','')}")
        out.append(f"   影响：{r.get('影响','')}")
        out.append(f"   动作：{r.get('动作','')}")
        out.append("")
    out.append("二、关键数据")
    out.append(metric_line)
    out.append("")
    out.append(f"三、日历（近 {days} 天）")
    if not cal:
        out.append("（无生效与到期事项）")
    for d, label, title, module in cal:
        out.append(f"{d.strftime('%m-%d')} ｜ {title}（{module}·{label}）")
    return "\n".join(out).rstrip() + "\n"


def build_cards(rows, day, window):
    start = day - timedelta(days=window)
    reds = [r for r in rows
            if r.get("级别") == "红" and r.get("_日期") and start <= r["_日期"] <= day]
    reds.sort(key=lambda r: -(r.get("_日期") or date.min).toordinal())
    if not reds:
        return f"（近 {window} 日无红级事件）\n"
    blocks = []
    for r in reds:
        blocks.append("\n".join([
            f"【红卡】{r.get('标题','')}",
            f"级别：红 ｜ 模块：{r.get('模块','')} ｜ 采集日：{r.get('日期','')}",
            f"结论：{r.get('事实','')}",
            f"影响：{r.get('影响','')}",
            f"动作：{r.get('动作','')}",
            f"依据：{r.get('来源','')}（{r.get('链接','')}；留存 {r.get('留存','')}）",
            "转派：□ 定价组  □ 产品组  □ 计财",
        ]))
    return "\n\n".join(blocks) + "\n"


def main():
    ap = argparse.ArgumentParser(description="从行业动态台账生成晨报、红卡与校验报告")
    ap.add_argument("--ledger", required=True, help="台账 CSV 路径")
    ap.add_argument("--date", default=date.today().isoformat(), help="出报日期 YYYY-MM-DD，默认今天")
    ap.add_argument("--outdir", default="./out", help="产物目录，默认 ./out")
    ap.add_argument("--days", type=int, default=14, help="日历窗口天数，默认 14")
    ap.add_argument("--window", type=int, default=DEFAULT_WINDOW, help="要闻与红卡回溯天数，默认 3")
    args = ap.parse_args()

    try:
        day = datetime.strptime(args.date, "%Y-%m-%d").date()
    except ValueError:
        sys.exit("--date 需为 YYYY-MM-DD")

    if not os.path.exists(args.ledger):
        sys.exit(f"台账不存在：{args.ledger}")

    rows, missing = read_ledger(args.ledger)
    if missing:
        sys.exit("台账缺少必需列：" + "、".join(missing) + "\n当前列：" + "、".join(COLUMNS))

    kept, errors, warnings = validate(rows)
    os.makedirs(args.outdir, exist_ok=True)

    brief_path = os.path.join(args.outdir, f"晨报_{day.isoformat()}.md")
    card_path = os.path.join(args.outdir, f"红卡_{day.isoformat()}.md")
    report_path = os.path.join(args.outdir, "校验报告.txt")

    with open(brief_path, "w", encoding="utf-8") as f:
        f.write(build_brief(kept, day, args.days, args.window))
    with open(card_path, "w", encoding="utf-8") as f:
        f.write(build_cards(kept, day, args.window))

    counts = Counter(r.get("模块", "") for r in kept)
    levels = Counter(r.get("级别", "") for r in kept)
    lines = [
        f"台账：{args.ledger}",
        f"出报日期：{day.isoformat()}",
        f"有效条目：{len(kept)} 条（原始 {len(rows)} 行）",
        "级别分布：" + "，".join(f"{k} {v}" for k, v in levels.items()),
        "模块分布：" + "，".join(f"{k} {v}" for k, v in counts.items()),
        "",
        f"错误 {len(errors)} 项：",
    ]
    lines += [f"  - {e}" for e in errors] or ["  （无）"]
    lines += ["", f"警告 {len(warnings)} 项："]
    lines += [f"  - {w}" for w in warnings] or ["  （无）"]
    lines += ["", f"产物：{brief_path}、{card_path}"]
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("\n".join(lines))
    if errors:
        print("\n校验未通过：先修台账，不要手改产物。")
        sys.exit(1)


if __name__ == "__main__":
    main()