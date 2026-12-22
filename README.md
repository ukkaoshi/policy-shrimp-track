# 政策虾·同业跟踪数据仓

给「政策虾·同业智能调研」门户供数的数据仓 + 日更流水线。台账是底座，晨报/红卡/页面事实库都由台账生成。

## 目录

```
data/ledger.csv        事件台账（唯一事实来源，人/AI 核验后写入）
data/sources.json      六模块信源清单（入口/命中词/排除词/节奏）
data/candidates.csv    采集脚本产出的候选（待核验，不进页面）
data/reports_pool.csv  研报源采集池（中债研报等，按链接去重）
data/base_facts.json   历史事实基座（页面已入库的存量）
data/reports_seed.json 研报库种子
data/facts.json        页面事实库（构建产物）
data/reports.json      页面研报库（构建产物）
data/ps-data.js        页面直读的同源数据包（构建产物）
scripts/fetch_daily.py 采集：抓信源→过不收清单→七维动作测试→候选
scripts/fetch_reports.py 研报采集：中债研报·研究报告/专题报告→消费金融命中门→研报池
scripts/auto_ingest.py  白名单自动入库：权威域名一手原文→相关性闸门→台账（灰级）
scripts/build_feed.py  构建：台账+基座→facts.json / ps-data.js，并做校验
scripts/make_brief.py  产出晨报与红卡（来自 industry-track 技能）
out/                   晨报、红卡、采集日志、校验报告
```

## 每日链路

1. `fetch_daily.py` 按六模块信源抓标题，命中词取自 `sources.json`，培训班/招标/任免等噪声按不收清单排除，动词判级（施行/不得超过→红，征求意见/上线→橙）。
2. 候选进 `data/candidates.csv`。**核验是闸门**：补原文链接、文号、关键数字、留证，才写进 `ledger.csv`（同事件合并，二手源不得判红）。
3. `fetch_reports.py` 每周随日更跑一次：抓中债研报两个栏目全量分页，标题或专辑目录命中消费金融关键词才收，摘要取详情页真实目录（不编写），落 `reports_pool.csv`。
4. `build_feed.py` 把台账新增事件续编 F 编号并合并进事实库，同时把研报池按标题去重合并进研报库、按发布日倒序，产出 `ps-data.js`；页面 `data-act` 加载即生效，不再需要改 HTML。
5. `make_brief.py` 出当日晨报与红卡。

## 接 GitHub（三步）

```bash
cd 同业跟踪数据仓 && git init && git add . && git commit -m "init: 同业跟踪数据仓"
git remote add origin git@github.com:<你的账号>/policy-shrimp-track.git && git push -u origin main
```

推上去后 Actions 自动按北京时间 08:30 跑（`.github/workflows/daily.yml`），也可在页面手动触发 `repository_dispatch`。

## 让页面读线上数据

页面已内置数据挂载点，两种接法任选：

- **同源（默认，已经生效）**：`<script src="./data/ps-data.js">` 与 HTML 一起发布，页面打开即读到最新事实库与研报库，无需跨域。
- **远端**：把 `DATA_URL` 改成 `https://raw.githubusercontent.com/<账号>/<仓库>/main/data/facts.json`。raw 链接带 `Access-Control-Allow-Origin: *`，是少数能在浏览器里直接跨域读取的通道。

两者都读不到时自动回落页面内置库，不会白屏。

## 白名单自动入库（无人值守）

`fetch_daily.py` 产候选 → `auto_ingest.py` 过三道闸门直接写台账 → `build_feed.py` 续编 F 编号进页面事实库，全程无需人工。

| 闸门 | 规则 |
|---|---|
| 域名 | 仅 `gov.cn / pbc.gov.cn / nfra.gov.cn / mof.gov.cn / ndrc.gov.cn / stats.gov.cn / pcac.org.cn / china-cba.net / chinabond.com.cn / yindeng.com.cn / sse.com.cn / szse.cn / nifa.org.cn`，媒体与聚合站一律不放 |
| 相关性 | 标题必须命中消费金融主题词（消费贷、信用卡、分期、助贷、个人贷款、收单、征信、贴息、小额贷款、商业银行、发卡…），出题的货币政策/人工智能类会被挡掉 |
| 可核验 | 必须能抓到原文页并抽到 30 字以上实质正文；抓不到直接跳过，不写空壳 |

判级：自动入库**一律灰级**，只进台账不占晨报版面；仅当抓到文号（如〔2026〕71号）且标题含「施行/不得超过/停止」等硬约束动词时升橙。**红级与影响、动作两栏留给人判**——这两栏写的是本行该做什么，机器代笔就是编。

## 研报源边界（截至 2026-12-22 实测）

中债研报两个栏目共 290 条（研究报告 59、专题报告 231），标题命中消费金融相邻主题的仅 7 条，其中真正落在消费金融的有三类：信贷 ABS／资产证券化的专辑（含《债券》5 月刊「我国消费金融结构性演进的成果与挑战」）、普惠金融专辑（2024-04、2026-10 两期）、资产证券化专题汇编。研究报告栏目以利率债、信用债、绿色债为主，无消费金融专项。

结论：这个源是**结构化补充源**，不是主力。命中门已按消费金融词表固定，后续中债若出消费金融/零售信贷专辑会自动入池；不为了凑量把纯利率债研究塞进研报库。

## 纪律（照 industry-track 技能）

- 事件是单位，文章不是；同政策十家转载仍一条。
- 一手源定事实，二手源只做发现；引用数字必须回溯原文。
- 价格与活动必须留证（截图文件名或链接存档），无留存不判红。
- 判级看动词不看情绪；灰只入库、橙进晨报、红当天单独送达。
- 七维动作测试：产品/营销/定价/准入/业绩/催收/合规，七项全否直接丢弃。
