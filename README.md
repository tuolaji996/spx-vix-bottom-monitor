[![CI](https://github.com/tuolaji996/spx-vix-bottom-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/tuolaji996/spx-vix-bottom-monitor/actions/workflows/ci.yml)

# SPX / VIX Bottom Monitor

[English](#english) · [简体中文](#简体中文) · [Project map / 项目结构](#project-map) · [Releases / 版本发布](https://github.com/tuolaji996/spx-vix-bottom-monitor/releases)

## English

SPX / VIX Bottom Monitor tracks possible S&P 500 bottom formation and deterioration in market conditions. A deterministic rule engine evaluates SPX, VIX, VIX3M, VVIX, and DXY. The dashboard shows the current rating, strategy action, the conditions behind both, and a daily chart with historical signals. AI analysis is optional.

### Quick start

**macOS and Linux**

```bash
curl -fsSL https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.sh | bash
```

**Windows PowerShell**

```powershell
irm https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.ps1 | iex
```

Open <http://127.0.0.1:8787>. The Windows installer provisions Python 3.12 with uv. On macOS or Linux, the installer uses an existing Python 3.10+ or provisions Python 3.12 with uv. Run the same install command again to update the installation.

![English dashboard showing the Level 3 rating, Continue waiting action, and selected SPX daily candle](docs/screenshots/dashboard-en.png)

<details>
<summary>Example AI analysis and update controls</summary>

![English AI analysis panel](docs/screenshots/ai-analysis-en.png)

![English dashboard footer and update check](docs/screenshots/footer-en.png)

</details>

The dashboard and observation-zone screenshots use the December 1, 2026 closing snapshot in v1.3.1. The AI panel shows sample analysis text.

### Read the chart

The **Level** describes market conditions. The **strategy action** tells you what the current rules indicate for that session.

| Chart marker | Meaning |
| --- | --- |
| **L1** | Elevated risk or insufficient bottoming evidence. |
| **L2** | Possible bottom formation. The strategy action is **Continue waiting**. |
| **L3** | Candidate for staged accumulation. The strategy action depends on the price zone. |
| **+** | Consider a small addition. The current rules show this when the rating is L3 and SPX lies in zone A, B, or D. |
| **!** | Suspend accumulation. The strategy may be invalidated. |

A Level marker without a suffix represents **Continue waiting**. For example, an L3 outside zones A, B, and D appears as **L3**. Select a marker, candle, or linked date or Level in the history table to see that session’s open, high, low, close, strategy action, and signal conditions.

- **Solid markers** indicate saved scans with an Eastern Time timestamp. **Dashed markers** indicate historical close replays calculated with the current rules and zones.
- The chart shows up to **120 daily candles**. The collapsible history table supports **5, 10, or 15 rows** per page. Settings control recorded history retention from **1 to 365 calendar days**, with a default of **180**.
- The original SPX zones came from the **November 9, 2026** reference levels. Review them in Settings after significant changes in market structure.

![SPX observation zones showing the current price between zones, the invalidation line, and zones B, A, and D](docs/screenshots/observation-zones-en.png)

### Data, API, and alerts

- **Market data.** Yahoo Finance is the default. Connect an approved Charles Schwab Trader API app in Settings to use supported symbols. The dashboard labels Yahoo fallback for each affected series.
- **Data API and exports.** Select a recent-day window or an exact date range in Eastern Time. The JSON API and CSV, ZIP, and TAR.GZ downloads support raw provider data, Level history, or both. Available data may cover less than the requested window.
- **Scheduled scans.** On U.S. equity trading days, scans run hourly from **10:00 to 16:00 ET**, with a **17:00 ET** close verification. The monitor uses its bundled market calendar, accounts for configured early closes, and deduplicates alert events.
- **Optional AI analysis.** Configure Claude, OpenAI, Gemini, or an OpenAI-compatible endpoint in Settings. Use **Run AI analysis** for an on-demand report or enable analysis on new alerts. The classification comes from the rule engine.
- **Webhook alerts.** Configure a Discord or Slack webhook, or a relay that accepts the monitor’s JSON payload. Telegram delivery requires such a relay.

See the [API and operator FAQ](webapp/API-FAQ.md) for access modes, HTTP examples, Schwab setup, and backup formats. See the [AI-assisted setup prompt](webapp/AI-SETUP.md) for guided configuration.

### Storage, deployment, and updates

**History storage.** Python uses local SQLite by default. Run `bash install.sh --setup-storage` on macOS or Linux, `.\install.ps1 -SetupStorage` in PowerShell, or `python3 webapp/setup_storage.py` with the installed Python environment. Set `SPX_INSTALL_LANG=zh` or pass `--lang zh` to the Python wizard for Chinese prompts. Set `SPX_SETUP_STORAGE=1` to enable the wizard during one-line installation.

For MySQL, provide an existing TLS-enabled database and an account with `CREATE`, `SELECT`, `INSERT`, `UPDATE`, and `DELETE` permissions. The wizard verifies the server certificate and creates the history table. Supply the provider’s PEM CA file if required. When switching storage, the wizard copies retained observations before saving the new configuration. Restart the monitor afterward.

**Docker.** Set `SPX_ADMIN_TOKEN` in the environment before running the container. The named volume preserves local data.

```bash
docker build -t spx-monitor https://github.com/tuolaji996/spx-vix-bottom-monitor.git
docker run -d --name spx -p 127.0.0.1:8787:8787 \
  -e SPX_ADMIN_TOKEN -v spx-data:/data spx-monitor
```

**PHP 8.1+ hosting.** Use the browser installer with your hosting panel’s File Manager.

1. Download `spx-monitor-php.zip` from [GitHub Releases](https://github.com/tuolaji996/spx-vix-bottom-monitor/releases) and extract it into a site folder such as `public_html/spx-monitor/`.
2. Open `https://your-domain.example/spx-monitor/install.php`. Download the verification file and upload it beside `install.php` to confirm that you manage the folder.
3. Create your administrator account and choose local storage or TLS-enabled MySQL. Local storage uses SQLite when available outside the website root, with protected JSON as a fallback. For MySQL, create an empty database and grant the installation user access. The wizard verifies the connection and creates the history table.
4. Open the dashboard. To schedule scans, copy the cron command shown by the wizard into your hosting panel.

Build the ZIP from a checkout with `python3 scripts/build-php-package.py` if you need to prepare an upload. For a manual repository installation, point the site at `webapp/` and use `webapp/config.example.php` as a template for `config.php`. Claude is optional and requires `composer install` in the PHP application directory.

**Access and updates.** A direct local instance can administer settings without an account until you configure credentials. For public hosting, use HTTPS and set `SPX_ADMIN_TOKEN` for Python or Docker, or use the PHP installer to create your administrator account and token. Settings let you choose an administrator username and password and make data reads open or administrator-only. Backups require admin access on public deployments.

GitHub release checks are enabled by default. Automatic installation is opt-in, with a configurable time in ET. Supported native installations can update in one click. To enable PHP self-updates from a writable checkout of the official repository, set `define('SPX_PHP_GIT_UPDATES', true);` in `webapp/config.php`. Docker users rebuild the image. PHP users with an uploaded copy replace the application files and preserve their data and `config.php`.

### Use the monitoring prompt separately

The reusable [monitoring prompt](SPX-VIX-Bottom-Detection-Prompt.md) is dated **November 27, 2026**. Give it access to reliable data for `^GSPC`, `^VIX`, `^VIX3M`, `^VVIX`, and `DX-Y.NYB` and retain scan history for event deduplication.

The prompt uses `R = VIX / VIX3M` and `Spread = VIX − VIX3M`. A finalized close above `R = 1` counts as an inversion day. A finalized transition to `R <= 1` confirms resolution. An intraday move remains provisional. Falling VVIX and confirmed SPX stabilization strengthen a candidate setup. DXY provides supplementary context. The dashboard implements a deterministic approximation of the prompt. Its ratings are conditional, and the application does not place trades.

[System guide and historical backtest (Chinese PDF)](docs/spx-bottom-system-guide.pdf)

## 简体中文

SPX / VIX 底部监控用于跟踪标普 500 的潜在筑底迹象和风险变化。规则引擎根据 SPX、VIX、VIX3M、VVIX 和 DXY 计算评级及策略动作。网页展示当前评级、触发条件和带历史信号的日 K 图，也可以选择启用 AI 分析。

### 快速开始

**macOS 和 Linux**

```bash
curl -fsSL https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.sh | bash
```

**Windows PowerShell**

```powershell
irm https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.ps1 | iex
```

打开 <http://127.0.0.1:8787>。Windows 安装脚本使用 uv 配置 Python 3.12。macOS 和 Linux 会优先使用本机已有的 Python 3.10 或更新版本，否则通过 uv 配置 Python 3.12。再次运行同一条安装命令即可更新。

![中文仪表盘显示 Level 3 评级、继续等待的策略动作和选中的 SPX 日 K](docs/screenshots/dashboard-zh.png)

<details>
<summary>AI 分析示例和更新界面</summary>

![中文版 AI 分析面板](docs/screenshots/ai-analysis-zh.png)

![中文版网页底部和更新检查](docs/screenshots/footer-zh.png)

</details>

仪表盘和观察区间截图来自 v1.3.1，采用 2026 年 12 月 1 日的收盘快照。AI 面板展示示例分析文字。

### 如何读图

**评级（Level）**描述市场状态，**策略动作**说明按现行规则，该交易日应继续观察、考虑少量加仓，还是暂停加仓。

| 图表标记 | 含义 |
| --- | --- |
| **L1** | 风险偏高或筑底证据不足。 |
| **L2** | 出现潜在筑底迹象，策略动作是**继续等待**。 |
| **L3** | 进入分批加仓候选状态，具体动作取决于价格区间。 |
| **+** | 考虑少量加仓。现行规则要求评级为 L3，且 SPX 位于 A、B 或 D 区间。 |
| **!** | 暂停加仓，原有策略可能失效。 |

没有后缀的评级标记表示**继续等待**。例如，评级达到 L3 且价格在 A、B、D 区间之外时，图上显示 **L3**。点击标记、K 线或历史表中可点击的日期和评级，即可查看该日的开高低收、策略动作和信号条件。

- **实线标记**代表实际保存的扫描，附有美东时间。**虚线标记**代表按当前规则和观察区间重算的历史收盘回放。
- 图表最多显示 **120 根日 K**。历史表可以折叠，每页可选 **5、10 或 15 条**。实际扫描记录的保留期限可设为 **1 至 365 个日历日**，默认 **180 天**。
- SPX 初始观察区间采用 **2026 年 11 月 9 日**的参考水平。市场结构明显变化后，请在设置中重新检查这些区间。

![SPX 观察区间图，显示当前价格、失效线以及 B、A、D 区间](docs/screenshots/observation-zones-zh.png)

### 行情、API 与告警

- **行情来源。** 默认使用 Yahoo Finance。可以在设置中连接已获批的 Charles Schwab Trader API 应用，读取该应用支持的代码。使用 Yahoo 回退的指标会逐项标明来源。
- **数据 API 与备份。** 可按最近若干天或指定日期范围查询，日期按美东时间计算。JSON API 和 CSV、ZIP、TAR.GZ 下载均可选择原始行情、Level 历史或两者。实际数据范围取决于数据源与保留期限。
- **定时扫描。** 美股交易日 **10:00–16:00 ET** 每小时扫描一次，并在 **17:00 ET** 复核收盘。程序使用内置交易日历和提前收盘时间，并对告警事件去重。
- **可选 AI 分析。** 在设置中配置 Claude、OpenAI、Gemini 或兼容 OpenAI 的接口。可以手动生成分析，也可以在产生新告警时自动生成。评级由规则引擎计算。
- **Webhook 告警。** 可配置 Discord、Slack 或能接收本工具 JSON 数据的转发服务。发送至 Telegram 需要通过转发服务。

[API 与运维 FAQ](webapp/API-FAQ.md)提供访问权限、HTTP 调用、Schwab 连接和备份格式说明。[AI 辅助配置提示词](webapp/AI-SETUP.md)提供引导式配置步骤。

### 存储、部署与更新

**历史记录存储。** Python 默认使用本机 SQLite。可在 macOS 或 Linux 运行 `bash install.sh --setup-storage`，在 PowerShell 运行 `.\install.ps1 -SetupStorage`，也可用安装时的 Python 环境运行 `python3 webapp/setup_storage.py`。设置 `SPX_INSTALL_LANG=zh` 或直接传入 `--lang zh` 可启用中文引导。设置 `SPX_SETUP_STORAGE=1` 可在一行安装时打开向导。

使用 MySQL 时，请提供已启用 TLS 的现有数据库，以及具备 `CREATE`、`SELECT`、`INSERT`、`UPDATE`、`DELETE` 权限的账号。向导会验证服务端证书并建表。如需私有 CA，请填写服务商提供的 PEM 文件。切换存储时，向导会先复制保留期内的记录，再保存新配置。完成后重启监控。

**Docker。** 启动容器前在环境中设置 `SPX_ADMIN_TOKEN`。命名卷保存本地数据。

```bash
docker build -t spx-monitor https://github.com/tuolaji996/spx-vix-bottom-monitor.git
docker run -d --name spx -p 127.0.0.1:8787:8787 \
  -e SPX_ADMIN_TOKEN -v spx-data:/data spx-monitor
```

**PHP 8.1+ 主机。** 在主机控制面板的文件管理器中使用网页安装向导。

1. 从 [GitHub 发布页](https://github.com/tuolaji996/spx-vix-bottom-monitor/releases)下载 `spx-monitor-php.zip`，解压到网站目录，例如 `public_html/spx-monitor/`。
2. 打开 `https://your-domain.example/spx-monitor/install.php`。下载验证文件，上传到 `install.php` 所在目录，以确认您有权限管理该目录。
3. 创建管理员账号，并选择本地存储或支持 TLS 的 MySQL。如果 PHP 支持 SQLite，并且可以在网站根目录之外存储数据库，则使用 SQLite，否则使用受保护的本地 JSON 文件。如选用 MySQL，请先创建数据库并授权，向导会验证连接并创建历史记录表。
4. 打开仪表盘。如需自动扫描，请把向导生成的命令复制到主机控制面板的「定时任务」中。

如需自行打包，可在仓库中运行 `python3 scripts/build-php-package.py`。手动部署完整仓库时，可将网站指向 `webapp/`，并参照 `webapp/config.example.php` 创建 `config.php`。Claude 为可选功能，需要在 PHP 应用目录运行 `composer install`。

**权限与更新。** 直接从本机访问时，未配置凭证也可以管理设置。对公网部署，请使用 HTTPS，并在 Python 或 Docker 中设置 `SPX_ADMIN_TOKEN`，或使用 PHP 安装向导创建管理员账号和令牌。在设置里可以创建管理员账号和密码，并选择开放数据读取或仅允许管理员访问。公网部署的备份下载需要管理员权限。

默认启用 GitHub 版本检查。可以自行启用自动安装并指定美东时间。支持自更新的本机安装可以一键升级。PHP 自更新需要可写的官方仓库检出目录，并在 `webapp/config.php` 中设置 `define('SPX_PHP_GIT_UPDATES', true);`。Docker 部署通过重新构建镜像更新。上传文件部署的 PHP 主机替换程序文件即可，保留数据和 `config.php`。

### 单独使用监控提示词

[监控提示词](SPX-VIX-Bottom-Detection-Prompt.md)的当前版本日期为 **2026 年 11 月 27 日**。独立使用时，请为运行提示词的系统提供 `^GSPC`、`^VIX`、`^VIX3M`、`^VVIX` 和 `DX-Y.NYB` 的可靠行情，并保存扫描历史用于告警去重。

提示词计算 `R = VIX / VIX3M` 和 `Spread = VIX − VIX3M`。最终收盘的 `R > 1` 计为一个倒挂日。最终收盘跌回 `R <= 1` 才确认解除倒挂。盘中变化仍待收盘确认。VVIX 回落和可验证的 SPX 企稳会增强候选信号，DXY 提供辅助背景。网页使用规则引擎近似实现提示词逻辑，提供条件式评级，应用不会下单。

[系统原理及历史回测（中文 PDF）](docs/spx-bottom-system-guide.pdf)

## Project map

The diagram shows how either backend connects the dashboard to market data, the rule engine, and storage.

下图展示 Python 或 PHP 后端如何连接仪表盘、行情源、规则引擎和数据存储。

```mermaid
flowchart LR
    Browser["Dashboard and API clients / 仪表盘和 API 客户端"] <-->|"api.php"| Backend["Python server or PHP API / Python 或 PHP 后端"]
    Yahoo["Yahoo Finance"] --> Backend
    Schwab["Charles Schwab (optional / 可选)"] --> Backend
    Scheduler["Scheduler or cron / 定时任务"] --> Backend
    Backend <-->|"Level, action and replay / 评级、动作与回放"| Engine["Rules engine / 规则引擎"]
    Backend <-->|"Recorded Levels / 实际扫描评级"| History["SQLite / MySQL"]
    Backend <-->|"Settings and state / 设置与状态"| Local["Local files / 本地文件"]
    Backend --> Optional["AI analysis and webhooks / AI 分析与告警"]
```

| Area / 模块 | Entry points / 入口与文件 |
| --- | --- |
| Browser / 浏览器 | [Dashboard and settings](webapp/index.html), [chart and markers](webapp/spx-chart.js), [chart styles](webapp/spx-chart.css) |
| Python runtime / Python 运行时 | [HTTP server and scheduler](webapp/server.py), [market rules and replay](webapp/engine.py) |
| PHP runtime / PHP 运行时 | [HTTP API](webapp/api.php), [cron entry point](webapp/cron.php), [market rules and replay](webapp/lib/engine.php) |
| Schwab / 券商行情 | [Python adapter](webapp/schwab.py), [PHP adapter](webapp/lib/schwab.php) |
| History / 历史存储 | [Python storage](webapp/level_store.py), [PHP storage](webapp/lib/level_store.php), [Python setup wizard](webapp/setup_storage.py), [PHP configuration](webapp/config.example.php) |
| Access control / 访问控制 | [Python admin settings](webapp/admin.py), [PHP admin settings](webapp/lib/admin.php) |
| AI and exports / AI 与导出 | [Python AI](webapp/ai.py), [PHP AI](webapp/lib/ai.php), [Python export](webapp/backup.py), [PHP export](webapp/lib/backup.php) |
| Install and update / 安装与更新 | [macOS and Linux](install.sh), [Windows](install.ps1), [Docker](Dockerfile), [PHP browser installer](webapp/install.php), [PHP ZIP builder](scripts/build-php-package.py), [Python updater](webapp/updater.py), [PHP updater](webapp/lib/update.php) |
| Documentation / 文档 | [Monitoring prompt](SPX-VIX-Bottom-Detection-Prompt.md), [API FAQ](webapp/API-FAQ.md), [AI-assisted setup](webapp/AI-SETUP.md) |
| Verification / 验证 | [Engine parity](tests/test_engine.py), [operator checks](tests/test_operator.py), [GitHub Actions](.github/workflows/ci.yml) |

### Configuration reference / 配置速查

| Option / 选项 | Applies to / 生效范围 |
| --- | --- |
| `SPX_HOST`, `SPX_PORT` | Python server bind address and port, default `127.0.0.1:8787` / Python 监听地址和端口 |
| `SPX_DIR`, `SPX_REF` | Installer destination and Git branch / 安装目录和 Git 分支 |
| `SPX_SETUP_STORAGE`, `SPX_INSTALL_LANG` | Guided storage setup and wizard language / 存储向导开关和界面语言 |
| `SPX_DATA_DIR`, `DATA_DIR` | Python environment variable and PHP config constant for the data directory / Python 数据目录环境变量和 PHP 数据目录配置常量 |
| `SPX_ADMIN_TOKEN`, `ADMIN_TOKEN` | Python/Docker and PHP admin tokens / Python、Docker 与 PHP 管理令牌 |
| `--no-scheduler` | Start Python without background scans and update scheduling / 启动 Python 时关闭后台扫描和更新调度 |

From the project root / 在项目根目录运行。

```bash
python3 tests/test_engine.py
python3 tests/test_operator.py
```

Install PHP locally to run the cross-runtime checks. / 本机安装 PHP 后可运行双运行时校验。

© 2026 TuoLaji ([@tuolaji996](https://github.com/tuolaji996)). All rights reserved. SPX Bottom Detection & Risk Monitoring System was designed and developed by TuoLaji.

版权所有。SPX 底部检测与风险监控系统由 TuoLaji 原创设计与开发。
