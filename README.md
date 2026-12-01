[![CI](https://github.com/tuolaji996/spx-vix-bottom-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/tuolaji996/spx-vix-bottom-monitor/actions/workflows/ci.yml)

# SPX / VIX Bottom Monitor

English and Chinese documentation for the **SPX Bottom Detection & Risk Monitoring System** prompt (SPX + VIX + VIX3M + VVIX + DXY).

Current prompt version: **November 27, 2026**

## 🖥 Web dashboard (local, one command)

A small web app that shows the **current Level (1/2/3) and action** live, computed by a deterministic rule engine that follows the prompt. You can add AI analysis with your own API key.

![SPX Bottom Monitor dashboard: live Level, action, market data, observation zones and signal checklist](docs/screenshots/dashboard-en.png)

<details>
<summary><b>More screenshots</b>: AI analysis (bring your own key) and footer</summary>

![AI analysis written in the mandatory alert format from the rule-engine snapshot](docs/screenshots/ai-analysis-en.png)

![Footer with disclaimer, copyright, version and update check](docs/screenshots/footer-en.png)

</details>

*Live example from 2026-11-27 (intraday). The AI panel uses an OpenAI-compatible endpoint with qwen3.8-flash.*

**macOS / Linux: one command:**

```bash
curl -fsSL https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.sh | bash
```

Then open <http://127.0.0.1:8787>. Run the same command again to update. Works on stock macOS too: if Python 3.10+ is missing, the installer uses [uv](https://docs.astral.sh/uv/) to set up a private Python 3.12.

**Windows: one command in PowerShell:**

```powershell
irm https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.ps1 | iex
```

No Python needed beforehand: the installer uses uv to set up a private Python 3.12, then opens on <http://127.0.0.1:8787>.

**Guided history storage setup:** From the checked-out project, run `bash install.sh --setup-storage` on macOS/Linux or `.\install.ps1 -SetupStorage` in PowerShell. Set `SPX_SETUP_STORAGE=1` before the one-line install to get the same prompts. For an existing Python install, run `python3 webapp/setup_storage.py` with the installation’s Python environment.

- Set `SPX_INSTALL_LANG=zh` for Chinese prompts, or pass `--lang zh` directly to the storage wizard.
- Press Enter on a new install to use SQLite in the local data directory.
- Select MySQL to enter the host, port, existing database, and credentials. The wizard verifies TLS and creates the history table. Use a database dedicated to this monitor and grant its user `CREATE`, `SELECT`, `INSERT`, `UPDATE`, and `DELETE` on the history database. Supply the provider’s CA certificate when system trust does not cover it.
- Restart the monitor after switching storage. The wizard copies existing observations to the new database and saves the configuration after the copy succeeds. Only recorded Level history goes to the database.

Run the engine tests with `python3 tests/test_engine.py`, which also checks Python/PHP parity when `php` is installed.

**Docker:**

```bash
docker build -t spx-monitor https://github.com/tuolaji996/spx-vix-bottom-monitor.git
docker run -d --name spx -p 127.0.0.1:8787:8787 -e SPX_ADMIN_TOKEN=<your-long-password> -v spx-data:/data spx-monitor
```

**PHP hosting (shared hosting, cPanel, any PHP 8.1+ server):** upload the repository, point the site at `webapp/`, copy `webapp/config.example.php` to `config.php` and set `ADMIN_TOKEN`, then add a cron job: `*/5 * * * * php /path/to/webapp/cron.php`. The Claude provider additionally needs `composer install` inside `webapp/`; OpenAI, Gemini and OpenAI-compatible endpoints work without Composer.

See the [API and operator FAQ](webapp/API-FAQ.md) and [AI-assisted setup prompt](webapp/AI-SETUP.md).

What you get:

- **Live Level + action**, R = VIX/VIX3M, Spread, inversion streak, VVIX and DXY trends, and an SPX zone bar for Scenarios A–D.
- **Interactive SPX daily candles** with Level and strategy-action markers at the matching trading session. Select a candle to see its OHLC and supporting signals. Historical replays apply the current rules and observation zones to daily data. Actual scans are labeled with their Eastern Time recording time.
- **Level history** below the chart can be collapsed, paged, and set to 5, 10, or 15 rows per page. In Settings, choose how many calendar days of scan history to keep (1–365, default 180). The chart shows up to 120 daily candles, subject to available data.
- **Backups and Data API** for actual provider rows and daily Levels. Choose the latest N Eastern calendar days or exact dates, then download CSV, ZIP or TAR.GZ. The JSON API supports the same filters. Access can be open or administrator-only.
- **Market sources** default to Yahoo Finance. Connect an approved Charles Schwab Trader API app in Settings to sync its supported symbols. The dashboard identifies Yahoo fallback per symbol.
- **Signal checklist**: which bottom-supporting and risk conditions are on right now.
- **Scheduled scans** at 10:00–16:00 ET hourly plus 17:00 ET on US trading days, holidays and early closes included. Events are deduplicated, and the dashboard stays quiet when nothing new happens.
- **AI analysis, bring your own key**: Claude, OpenAI, Gemini, or any OpenAI-compatible endpoint (Ollama, DeepSeek, OpenRouter…). The AI receives the prompt and the engine's snapshot and writes the alert in the mandatory format. It can run automatically on new alerts.
- **Push alerts** to a Discord, Slack or Telegram webhook.
- **Updates from GitHub**: turn background checks on or off in Settings, or check manually any time. Supported native installs can apply a release in one click or at a selected daily Eastern Time. PHP Git self-updates require explicit server opt-in and a writable official checkout. Other PHP deployments and Docker use a manual upload or image rebuild.
- **Administrator access**: local installations may leave the account blank. For public hosting, serve over HTTPS and set `SPX_ADMIN_TOKEN` (Python/Docker) or `ADMIN_TOKEN` (PHP) initially. Use Settings to create an optional username/password and choose whether data access is open or administrator-only. Provider credentials stay on the server.
- **Configuration options**: `install.sh` / `server.py` support `SPX_PORT` (default `8787`), `SPX_DIR` (install directory), `SPX_DATA_DIR` (data directory), `SPX_ADMIN_TOKEN`, and `--no-scheduler`.

> The rule engine is an approximation of the prompt's rules (the exact thresholds are in `webapp/engine.py`). It is conditional evidence, not investment advice, and it never trades.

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

The prompt itself only defines the monitoring logic. The web dashboard above adds data fetching, scheduling, state, and notifications.

## Recommended schedule

The prompt is designed for U.S. equity trading days:

- Hourly scans from **10:00 to 16:00 America/New_York (ET)**
- One additional finalized-close check at **17:00 America/New_York (ET)**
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

## 🖥 网页版（本地一行命令部署）

打开网页就能实时看到**当前处于哪个 Level、该做什么动作**。评级由规则引擎按 Prompt 的规则计算，不需要 AI 也能用；想要 AI 解读，可以填入你自己的 API Key。

![SPX 底部监控网页：实时 Level、动作建议、市场数据、观察区间和信号清单](docs/screenshots/dashboard-zh.png)

<details>
<summary><b>更多截图</b>：AI 分析（自带 Key）和页面底部</summary>

![AI 根据规则引擎快照，按强制告警格式写出的分析](docs/screenshots/ai-analysis-zh.png)

![页面底部：免责声明、版权信息、版本号和检查更新](docs/screenshots/footer-zh.png)

</details>

*2026-11-27 盘中实时截图。AI 面板使用 OpenAI 兼容接口，模型为 qwen3.8-flash。*

**macOS / Linux 一行命令：**

```bash
curl -fsSL https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.sh | bash
```

然后打开 <http://127.0.0.1:8787>。再运行一次同一条命令就是更新。macOS 自带环境也能用：没有 Python 3.10+ 时，安装脚本会用 [uv](https://docs.astral.sh/uv/) 自动装一个独立的 Python 3.12。

**Windows：在 PowerShell 里运行一行命令：**

```powershell
irm https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.ps1 | iex
```

不需要事先装 Python：安装脚本会用 uv 自动装一个独立的 Python 3.12，然后打开 <http://127.0.0.1:8787>。

**引导式历史存储安装**：在项目目录运行 `bash install.sh --setup-storage`（macOS/Linux）或 `.\install.ps1 -SetupStorage`（PowerShell）。一行安装前也可设置 `SPX_SETUP_STORAGE=1`。已安装的 Python 版本可用安装时的 Python 环境运行 `python3 webapp/setup_storage.py`。

- 设置 `SPX_INSTALL_LANG=zh` 可使用中文引导，或在运行存储向导时加上 `--lang zh`。
- 首次安装直接按 Enter 会使用本机数据目录中的 SQLite。
- 选 MySQL 后输入主机、端口、已创建的数据库及账号。安装程式会验证 TLS 并建立历史表。请给监控使用独立数据库，并授予用户该库的 `CREATE`、`SELECT`、`INSERT`、`UPDATE`、`DELETE` 权限。需要私有 CA 时填写服务商提供的 PEM 证书路径。
- 切换存储后重启监控。安装程式复制既有记录，成功后保存新配置。数据库只保存实际扫描的 Level 历史。

运行引擎测试：`python3 tests/test_engine.py`（如果安装了 `php`，会同时校验 Python 与 PHP 的规则一致性）。

**Docker：**

```bash
docker build -t spx-monitor https://github.com/tuolaji996/spx-vix-bottom-monitor.git
docker run -d --name spx -p 127.0.0.1:8787:8787 -e SPX_ADMIN_TOKEN=<你的长口令> -v spx-data:/data spx-monitor
```

**PHP 虚拟主机 / cPanel / 任意 PHP 8.1+ 服务器：**
1. 上传整个仓库，网站根目录指向 `webapp/`。
2. 把 `webapp/config.example.php` 复制为 `config.php`，并设置 `ADMIN_TOKEN`。
3. 添加定时任务：`*/5 * * * * php /path/to/webapp/cron.php`。

选 Claude 时还需要在 `webapp/` 里运行 `composer install`；OpenAI、Gemini 和 OpenAI 兼容接口不需要 Composer。

使用前可查阅 [API 与运维 FAQ](webapp/API-FAQ.md) 和 [AI 辅助配置提示词](webapp/AI-SETUP.md)。

功能：

- **实时 Level 与动作**，以及 R = VIX/VIX3M、Spread、倒挂天数、VVIX / DXY 趋势、SPX 在 A–D 观察区间里的位置。
- **SPX 日 K 图**：Level 与策略动作标在对应交易日，点选 K 线可查看开高低收和触发条件。历史回放采用当前规则和观察区间，实际扫描显示记录时间（美东）。
- **Level 历史**：图下的历史表可折叠、翻页，每页可显示 5、10 或 15 条。可在设置里指定实际扫描保留 1–365 个日历日，默认 180 天。图表最多显示 120 根可用日 K。
- **备份与数据 API**：可按最近 N 个美东日历日或明确起讫日期，导出原始行情或 Level，支持 CSV、ZIP 和 TAR.GZ。JSON API 使用同一组筛选条件，可开放或仅限管理员。
- **数据源**：默认 Yahoo Finance。在设置中连接已获批的 Charles Schwab Trader API 应用，可同步受支持的代码。缺少的数据会在各指标上标明 Yahoo 补齐来源。
- **信号清单**：哪些底部信号、哪些风险信号正在成立。
- **定时扫描**：美股交易日 10:00–16:00（ET）每小时一次，17:00 收盘复核，自动跳过假日、处理提前收盘。事件会去重，没有新信号就保持安静。
- **AI 分析（自带 Key）**：支持 Claude、OpenAI、Gemini，以及任何 OpenAI 兼容接口（Ollama 本地模型、DeepSeek、OpenRouter 等）。AI 读取 Prompt 和规则引擎的快照，按强制格式写告警；也可以设置成新告警时自动生成。
- **推送告警**到 Discord、Slack 或 Telegram webhook。
- **GitHub 更新**：设置中可关闭自动查版，或随时手动检查。支持自更新的原生安装可一键升级或选择每日应用更新的美东时间。PHP 需显式启用且使用可写的官方 Git checkout 才可自更新；其他 PHP 或 Docker 部署可手动上传新版或重建映像。
- **管理员**：纯本机可不设账号。对公网部署请使用 HTTPS，先通过 `SPX_ADMIN_TOKEN`（Python / Docker）或 `ADMIN_TOKEN`（PHP）启用设置，之后可设置管理员账号密码，以及选择数据 API 开放或仅管理员。服务商凭证只保存在自己的服务器上。
- **常用环境变量 / 启动参数**：`install.sh` 与 `server.py` 支持 `SPX_PORT`（默认 `8787`）、`SPX_DIR`（安装目录）、`SPX_DATA_DIR`（数据目录）、`SPX_ADMIN_TOKEN` 以及 `--no-scheduler`。

### 常见问题：能不能直接「登录」ChatGPT / Gemini / Claude 账号，或者同步各个 AI 的聊天记录？

不行，这是平台限制：
- ChatGPT、Gemini、Claude 的网页订阅账号**不对第三方网站开放登录授权**。
- 它们也**没有读取聊天记录的公开接口**。
- 用抓网页或拿 Cookie 的方式会违反服务条款，还有封号风险。

可行、也是本项目采用的做法：
- **API Key**：每家平台都可以申请，按量付费，几分钟就能配好。
- **本地模型**：用 Ollama，完全免费，数据不出本机。
- **主动推送**：把告警推到你常用的 Discord、Slack 或 Telegram。这就是「同步消息」的可行替代。

> 规则引擎是 Prompt 规则的近似实现（具体阈值见 `webapp/engine.py`）。它只是条件式证据，不构成投资建议，也绝不会自动下单。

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

Prompt 本身只定义监控逻辑；上面的网页版负责抓取行情、定时扫描、保存状态和发送通知。

## 推荐监控时间

建议只在美国股市交易日运行：

- 美国东部时间（`America/New_York` / ET）**10:00–16:00 每小时扫描**
- 美国东部时间（`America/New_York` / ET）**17:00 使用可靠收盘数据复核**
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

---

© 2026 TuoLaji ([@tuolaji996](https://github.com/tuolaji996)). All rights reserved. SPX Bottom Detection & Risk Monitoring System is an original design and work by TuoLaji.
© 2026 TuoLaji（[@tuolaji996](https://github.com/tuolaji996)）版权所有。SPX 底部检测与风险监控系统由 TuoLaji 原创设计与开发。
