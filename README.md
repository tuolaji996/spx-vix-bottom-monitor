# SPX / VIX Bottom Monitor

English and Chinese documentation for the **SPX Bottom-Detection & Volatility Risk Monitor** prompt.

## What this repository contains

This repository contains one reusable English prompt:

- [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md)

The prompt instructs an evidence-driven monitoring agent to review:

- S&P 500 Index (`^GSPC`)
- Cboe Volatility Index (`^VIX`)
- Three-month Volatility Index (`^VIX3M`)
- Volatility-of-volatility Index (`^VVIX`)

It evaluates volatility-term-structure inversion, SPX stabilization, staged-entry conditions, trend confirmation, and invalidation risk.

## How to use

1. Open [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md).
2. Copy the complete prompt.
3. Paste it into the AI agent, scheduled workflow, or monitoring system you use.
4. Provide access to reliable market data for `^GSPC`, `^VIX`, `^VIX3M`, and `^VVIX`.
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

`R = VIX / VIX3M`

A completed inversion day requires a finalized closing `R > 1`. A formal resolution requires a finalized close transitioning from `R > 1` to `R <= 1`.

Important distinctions:

- Intraday resolution is provisional.
- A price-zone touch alone is not a buy signal.
- Falling VVIX and verified SPX stabilization strengthen a candidate setup.
- Rising VVIX, fresh SPX lows, renewed inversion, or stale data weaken it.
- Alerts must identify the data date, timestamp, source, delay, and confidence limits.

## Alert levels

Every meaningful alert uses one rating and one action:

- **LEVEL 1 — NO RELIABLE BOTTOM / HIGH RISK**
- **LEVEL 2 — POSSIBLE BASE FORMATION / AWAIT CONFIRMATION**
- **LEVEL 3 — CANDIDATE STAGED-ENTRY WINDOW / NOT A GUARANTEED BOTTOM**

Possible actions:

- **CONSIDER A SMALL ADD NOW**
- **KEEP WAITING**
- **PAUSE ADDS / STRATEGY MAY BE INVALID**

## Data and safety notes

- Prefer Yahoo Finance data and cross-check Cboe official data when necessary.
- Do not treat unsynchronized intraday values as simultaneous.
- Do not convert provisional values into final confirmations.
- Do not invent missing values or economic-calendar events.
- The prompt never executes trades.
- All investment decisions remain with the user.

The historical SPX levels in the prompt are initial reference zones from November 9, 2026. They must be retired or updated when market structure changes.

---

# SPX / VIX Bottom Monitor（中文说明）

本仓库提供一份可复用的英文监控 Prompt：

- [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md)

## 这个 Prompt 做什么

它指导 AI 监控代理分析以下市场数据：

- 标普 500 指数（`^GSPC`）
- Cboe 波动率指数（`^VIX`）
- 三个月波动率指数（`^VIX3M`）
- 波动率的波动率指数（`^VVIX`）

监控内容包括：

- VIX 与 VIX3M 的期限结构倒挂
- 倒挂持续天数与正式解除
- SPX 是否在关键低点附近稳定
- VVIX 是否下降或继续恶化
- 分批加仓候选窗口
- 趋势确认
- 原有抄底计划失效

## 怎么使用

1. 打开 [SPX-VIX-Bottom-Detection-Prompt.md](./SPX-VIX-Bottom-Detection-Prompt.md)。
2. 复制完整英文 Prompt。
3. 粘贴到你使用的 AI、自动化工作流或市场监控系统中。
4. 为系统提供 `^GSPC`、`^VIX`、`^VIX3M` 和 `^VVIX` 的可靠数据。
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

`R = VIX / VIX3M`

只有当最终收盘数据满足 `R > 1` 时，才算一个完整的期限结构倒挂日。

只有当最终收盘从 `R > 1` 转为 `R <= 1` 时，才算正式解除。盘中回到 `R <= 1` 只能标记为临时或未确认解除。

需要特别注意：

- SPX 触及价格区间本身不等于可以买入。
- 倒挂解除本身也不等于底部已经确认。
- VVIX 下降并且 SPX 出现可验证的稳定，才会增强候选底部信号。
- VVIX 上升、SPX 创出新低、倒挂重新恶化或数据不同步，都会降低信号可信度。
- 每次告警都必须说明数据日期、美国东部时间、来源、延迟、确认类型和置信度限制。

## 告警等级

每条重要告警必须使用一个等级和一个动作：

- **LEVEL 1 — 没有可靠底部，高风险**
- **LEVEL 2 — 可能正在筑底，等待确认**
- **LEVEL 3 — 候选分批入场窗口，不代表底部已确定**

动作只能选择一个：

- **可以考虑少量加仓**
- **继续等待**
- **暂停加仓，原策略可能已经失效**

## 数据与风险说明

- 优先使用 Yahoo Finance，并在必要时与 Cboe 官方数据交叉核对。
- 不要把时间不同步的盘中数据当作同时发生的数据。
- 不要把临时收盘或延迟数据当成最终确认。
- 缺失数据不能猜测，矛盾数据要降低置信度。
- Prompt 不会自动执行交易。
- 是否交易由用户自行决定。

Prompt 中的 SPX 价格区间来自 **2026 年 11 月 9 日**的历史参考，只能作为初始观察区间。市场结构明显变化后，必须更新或废弃这些水平，不能机械沿用。
