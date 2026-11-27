# SPX / VIX Bottom Monitor

English and Chinese documentation for the **SPX Bottom Detection & Risk Monitoring System** prompt (SPX + VIX + VIX3M + VVIX + DXY).

Current prompt version: **November 27, 2026**

## What this repository contains

This repository contains one reusable English prompt:

- [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md)

📄 **Backtest guide (Chinese PDF, 2007–2026, 4,998 trading days):** [docs/spx-bottom-system-guide.pdf](./docs/spx-bottom-system-guide.pdf) — how the four-layer filter works, the return range after a signal, win rates, and what goes wrong without the VVIX filter.

The prompt instructs an evidence-driven monitoring agent to review:

- S&P 500 Index (`^GSPC`)
- Cboe Volatility Index (`^VIX`)
- Three-month Volatility Index (`^VIX3M`)
- Volatility-of-volatility Index (`^VVIX`)
- US Dollar Index (`DX-Y.NYB`) — supplementary macro confirmation

It evaluates volatility-term-structure inversion, SPX stabilization, staged-accumulation conditions, trend confirmation, DXY cross-market confirmation, and invalidation risk.

## How to use

1. Open [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md).
2. Copy the complete prompt.
3. Paste it into the AI agent, scheduled workflow, or monitoring system you use.
4. Provide access to reliable market data for `^GSPC`, `^VIX`, `^VIX3M`, `^VVIX`, and `DX-Y.NYB`.
5. Maintain persistent observation and alert history so repeated scans can be deduplicated.
6. Configure a scheduler and notification channel if you want recurring alerts.

The prompt defines the monitoring logic. It does not itself fetch data, run a scheduler, store state, or send notifications.

## Recommended schedule

The prompt is designed for U.S. equity trading days:

- Hourly scans from **10:00 to 16:00 America/Toronto**
- One additional finalized-close check at **17:00 America/Toronto**
- Skip U.S. market holidays
- Account for early closes and delayed or provisional data

If your platform uses another timezone, convert the schedule carefully and label all observations in U.S. Eastern Time.

## Core signal logic

The prompt calculates:

`R = VIX / VIX3M` and `Spread = VIX − VIX3M`

A completed inversion day requires a finalized closing `R > 1`. A formal resolution requires a finalized close transitioning from `R > 1` to `R <= 1`.

Important distinctions:

- Intraday resolution is provisional.
- A price-zone touch alone is not a buy signal.
- Falling VVIX and verified SPX stabilization strengthen a candidate setup.
- Rising VVIX, fresh SPX lows, renewed inversion, or stale data weaken it.
- Alerts must identify the data date, timestamp, source, delay, and confidence limits.

## DXY confirmation

DXY (`DX-Y.NYB`) is tracked each scan: latest level, % change from previous close, and 3-day / 5-day trends.

- **Risk deterioration:** DXY strengthening together with a worsening VIX/VIX3M inversion, rising VVIX, and weakening SPX.
- **Bottom confirmation:** DXY weakening together with inversion resolution, falling VVIX, and SPX stabilization.
- DXY is a supplementary indicator only — never a standalone buy/sell trigger, never assumed to be permanently negatively correlated with equities, and never used to override risk controls.
- Timing differences between DXY and US equity closes must be disclosed.

## Alert levels

Every meaningful alert uses one rating and one action:

- **Level 1 — No Reliable Bottom / Elevated Risk**
- **Level 2 — Potential Bottom Formation / Confirmation Pending**
- **Level 3 — Potential Staged Accumulation Window / Not an Absolute Bottom**

Possible actions:

- **Consider a Small Incremental Addition Now**
- **Continue Waiting**
- **Suspend Accumulation / Potential Strategy Invalidation**

## Data and safety notes

- Prefer Yahoo Finance data and cross-check Cboe, ICE, or other reliable sources when necessary.
- Do not treat unsynchronized intraday values as simultaneous.
- Do not convert provisional values into final confirmations.
- Do not invent missing values or economic-calendar events.
- The prompt never executes trades.
- All investment decisions remain with the user.

The historical SPX levels in the prompt are initial reference zones from November 9, 2026. They must be retired or updated when market structure changes.

---

# SPX / VIX Bottom Monitor（中文说明）

当前 Prompt 版本：**2026 年 11 月 27 日**（SPX + VIX + VIX3M + VVIX + DXY）

本仓库提供一份可复用的英文监控 Prompt：

- [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md)

📄 **原理说明与 20 年回测报告（PDF）：** [docs/spx-bottom-system-guide.pdf](./docs/spx-bottom-system-guide.pdf) —— 四层过滤架构、信号触发后的涨幅空间、胜率与防踩坑机制。

## 这个 Prompt 做什么

它指导 AI 监控代理分析以下市场数据：

- 标普 500 指数（`^GSPC`）
- Cboe 波动率指数（`^VIX`）
- 三个月波动率指数（`^VIX3M`）
- 波动率的波动率指数（`^VVIX`）
- 美元指数（`DX-Y.NYB`）——辅助宏观确认指标

监控内容包括：

- VIX 与 VIX3M 的期限结构倒挂
- 倒挂持续天数与正式解除
- SPX 是否在关键低点附近稳定
- VVIX 是否下降或继续恶化
- 分批加仓候选窗口
- 趋势确认
- 美元指数（DXY）是否支持或背离整体判断
- 原有抄底计划失效

## 怎么使用

1. 打开 [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md)。
2. 复制完整英文 Prompt。
3. 粘贴到你使用的 AI、自动化工作流或市场监控系统中。
4. 为系统提供 `^GSPC`、`^VIX`、`^VIX3M`、`^VVIX` 和 `DX-Y.NYB` 的可靠数据。
5. 保存每次扫描的观察结果和已发送告警，用于去重。
6. 如果需要持续提醒，再配置定时任务和通知渠道。

这份 Prompt 只定义监控逻辑。本身不会自动获取行情、运行定时任务、保存历史状态或发送通知。

## 推荐监控时间

建议只在美国股市交易日运行：

- Toronto 时间 **10:00–16:00 每小时扫描**
- Toronto 时间 **17:00 使用可靠收盘数据复核**
- 跳过美国市场假日
- 提前收盘时单独处理，不要假设正常收盘时间
- 所有数据都要标注美国东部时间、实际数据日期和报价延迟

## 核心逻辑

计算：

`R = VIX / VIX3M`，`Spread = VIX − VIX3M`

只有当最终收盘数据满足 `R > 1` 时，才算一个完整的期限结构倒挂日。

只有当最终收盘从 `R > 1` 转为 `R <= 1` 时，才算正式解除。盘中回到 `R <= 1` 只能标记为临时或未确认解除。

需要特别注意：

- SPX 触及价格区间本身不等于可以买入。
- 倒挂解除本身也不等于底部已经确认。
- VVIX 下降并且 SPX 出现可验证的稳定，才会增强候选底部信号。
- VVIX 上升、SPX 创出新低、倒挂重新恶化或数据不同步，都会降低信号可信度。
- 每次告警都必须说明数据日期、美国东部时间、来源、延迟、确认类型和置信度限制。

## 美元指数（DXY）确认

每次扫描记录 DXY 最新值、较前收盘涨跌幅，以及 3 日 / 5 日趋势。

- **风险加剧：** DXY 走强，同时 VIX/VIX3M 倒挂恶化、VVIX 上升、SPX 走弱。
- **底部确认增强：** DXY 走弱，同时倒挂解除、VVIX 下降、SPX 企稳。
- DXY 只是辅助确认指标：不能单独发出买卖信号，不能假设它与股市永远负相关，也不能凌驾于原有风控之上。
- 收盘复核时需说明 DXY 与美股收盘时间的差异。

## 告警等级

每条重要告警必须使用一个等级和一个动作：

- **Level 1 — 没有可靠底部 / 风险偏高**
- **Level 2 — 可能正在筑底 / 等待确认**
- **Level 3 — 候选分批建仓窗口 / 不代表绝对底部**

动作只能选择一个：

- **可以考虑少量加仓**
- **继续等待**
- **暂停加仓 / 原策略可能失效**

## 数据与风险说明

- 优先使用 Yahoo Finance，并在必要时与 Cboe、ICE 或其他可靠来源交叉核对。
- 不要把时间不同步的盘中数据当作同时发生的数据。
- 不要把临时收盘或延迟数据当成最终确认。
- 缺失数据不能猜测，矛盾数据要降低置信度。
- Prompt 不会自动执行交易。
- 是否交易由用户自行决定。

Prompt 中的 SPX 价格区间来自 **2026 年 11 月 9 日**的历史参考，只能作为初始观察区间。市场结构明显变化后，必须更新或废弃这些水平，不能机械沿用。
