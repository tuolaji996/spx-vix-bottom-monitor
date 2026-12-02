# SPX Bottom Monitor API FAQ

[中文](#中文)

## Try the API

Start the monitor, then run this from the same computer. Use your deployment’s URL in place of the loopback address when connecting to a server.

```bash
curl -fsS 'http://127.0.0.1:8787/api.php?action=data&kind=levels&days=30'
```

`action=data` returns JSON. Choose `kind=raw` for provider OHLCV, `kind=levels` for Level history, or `kind=both` for both. Choose one time window.

- `days=30` requests the last 30 Eastern Time calendar days, including today. The valid range is 1–365.
- `start=2026-11-16&end=2026-11-20` requests both dates and everything between them. Use `YYYY-MM-DD`, request at most 365 days, and end on or before today.

The response includes the requested Eastern Time window in `range`, the selected arrays in `data.raw` or `data.levels`, and an `issue_count` for data retrieval issues. An empty array means there are no available rows in the requested window. A dataset you did not select is omitted.

```json
{
  "range": {
    "start": "2026-11-16",
    "end": "2026-11-20",
    "timezone": "America/New_York"
  },
  "data": {"raw": [], "levels": []},
  "issue_count": 0
}
```

Raw rows carry the indicator key (`series`), provider-specific `symbol`, `provider`, and the available open, high, low, close, and volume. Level rows carry the date, Level, action, zone, R, and supporting or risk signals.

Weekends, holidays, and gaps can leave days without rows. The monitor requests six months of daily raw data, and the provider may return less. The chart uses up to 120 daily sessions. Saved scans are available within your retention setting.

A **recorded** Level comes from a saved scan and includes its observation time. A **replay** Level is calculated from daily data using the current rules and zones. A date can have both, and the two results can differ. The engine’s actions are conditional assessments. They do not place trades.

## Control access

In **Settings → Account & API**, choose **Open** for public reads or **Administrator only** to require credentials for data reads, including the dashboard. Settings changes and backup downloads require administrator access. A direct loopback browser can administer a local installation while no admin account or token is configured.

For public PHP hosting, open `install.php` over HTTPS to create your administrator account. For a manual PHP install, set a strong random `ADMIN_TOKEN` in the private `webapp/config.php` and use it to sign in and create the account. Public Python and Docker deployments use `SPX_ADMIN_TOKEN` for initial sign-in. Keep tokens and passwords out of URLs and chat.

With an administrator account, omit the password from the command and let curl prompt for it.

```bash
curl -fsS -u 'your-admin-name' \
  'https://monitor.example.com/api.php?action=data&kind=levels&start=2026-11-16&end=2026-11-20'
```

The bootstrap token also works. This example reads it without showing it on screen or storing it in shell history.

```bash
read -rs -p 'Admin token: ' SPX_REQUEST_TOKEN; printf '\n'
printf 'X-Admin-Token: %s\n' "$SPX_REQUEST_TOKEN" |
  curl -fsS -H @- 'https://monitor.example.com/api.php?action=data&kind=raw&days=7'
unset SPX_REQUEST_TOKEN
```

A `401` means the server needs valid credentials. If Basic authentication works locally but fails behind a PHP proxy, check that the proxy forwards the `Authorization` header. A `400` usually means a query value is invalid. Check that you sent either `days` or the two date parameters.

## Download a backup

In **Settings → Backup**, choose the date window, what to include, and the download format. Choose CSV for spreadsheet use. Choose ZIP or TAR.GZ for separate CSVs and a manifest with the actual coverage. A combined CSV includes a `record_type` column. Exports contain market and Level data. Administrator credentials, provider credentials, and alert configuration stay on the server.

```bash
curl -fsS -u 'your-admin-name' -o spx-backup.zip \
  'https://monitor.example.com/api.php?action=backup&kind=both&format=zip&days=30'
```

For CSV or TAR.GZ, set `format=csv` or `format=tar.gz` and give the output file the matching extension. Downloads use the same `days` or `start` and `end` date options as the JSON API.

## Change the market data source

**Yahoo Finance** works out of the box. To use **Charles Schwab**, register your own application with Market Data access. In **Settings → Data source**, enter the application credentials and the exact registered HTTPS callback URL. Open the Schwab sign-in link from the dashboard, sign in on Schwab’s site, then paste the complete redirected URL back into the dashboard to finish. Treat that URL as a temporary credential and keep it out of chat. If the registered callback has no page, copy the URL from the browser address bar.

`$SPX` and `$VIX` are starting candidates. Verify each configured symbol with your app’s access. Missing or unsupported series can fall back to Yahoo Finance, and the dashboard identifies the source for each series. An index is never automatically replaced with an ETF. [Schwab Trader API](https://developer.schwab.com/products/trader-api--individual)

## Keep history and updates working

- Set **history retention** to 1–365 calendar days. The default is 180. Recorded scans use SQLite, MySQL, or PHP’s protected local JSON fallback. Retention cannot make the upstream provider return older candles.
- Run the **storage wizard** on a Python install with `bash install.sh --setup-storage` or `.\install.ps1 -SetupStorage`. Set `SPX_INSTALL_LANG=zh` for Chinese prompts. Choose local SQLite or supply a TLS-enabled MySQL database and a user that can create and write the history table. The database itself must already exist. On PHP, choose local storage or MySQL in `install.php` during fresh setup. For manual configuration, see [`config.example.php`](https://github.com/tuolaji996/spx-vix-bottom-monitor/blob/main/webapp/config.example.php).
- In **Settings → Updates**, check for a release manually or enable periodic checks. Supported installs can apply updates and schedule automatic updates at a time in `HH:MM` Eastern Time. On PHP hosting, use the release download and preserve `config.php` and data unless the host is configured to update a writable official Git checkout. Rebuild and redeploy Docker to update it. [Official releases](https://github.com/tuolaji996/spx-vix-bottom-monitor/releases)

For step-by-step setup with a coding assistant, see [AI setup prompts](AI-SETUP.md).

## 中文

### 调用 API

启动监控，在同一台电脑上运行以下命令。访问部署好的服务器时，将本机地址换成你的站点地址。

```bash
curl -fsS 'http://127.0.0.1:8787/api.php?action=data&kind=levels&days=30'
```

`action=data` 返回 JSON。`kind=raw` 取行情源的 OHLCV，`kind=levels` 取 Level 历史，`kind=both` 同时取两类数据。日期范围有两种写法，选其中一种。

- `days=30` 表示最近 30 个美东日历日，含今天。可填 1–365。
- `start=2026-11-16&end=2026-11-20` 指定起止日，包含两端。用 `YYYY-MM-DD`，范围最多 365 天，结束日不能晚于今天。

返回结果的 `range` 是美东请求区间，`data.raw` 和 `data.levels` 分别是行情及 Level 数据。未选择的数据类型会省略，空数组表示范围内没有可用记录。`issue_count` 是取数问题计数。周末、休市日和行情缺口可能没有数据行。监控向行情源请求最近六个月的日线，实际返回可能更少。图表最多显示 120 个交易日，实际扫描受你设置的保留天数限制。

行情行包含指标键（`series`）、行情源的 `symbol`、`provider` 和可用的开、高、低、收、量。Level 行包含日期、Level、动作、区间、R 和支持或风险信号。

**实际扫描（recorded）**来自当时保存的结果，包含观测时间。**回放（replay）**用当前规则和观察区间，根据日线重新计算。同一天可以同时有这两类，结果也可能不同。Level 和动作仅供观察，程序不会下单。

### 设置权限

打开 **设置 → 账号与 API**。选**开放**可公开读取数据，选**仅管理员**则读取 API 和仪表盘都需要凭据。更改设置和下载备份需要管理员权限。未配置管理员账号或口令时，本机浏览器可通过回环地址直接管理本机安装。

公网部署 PHP 时，通过 HTTPS 打开 `install.php` 创建管理员账号。手动安装 PHP 时，在私有的 `webapp/config.php` 中设置随机且足够长的 `ADMIN_TOKEN`，再用它登录并创建管理员账号。公网 Python 和 Docker 使用 `SPX_ADMIN_TOKEN` 初次登录。请勿将令牌或密码放进网址或聊天。

使用管理员账号时，让 curl 在终端提示输入密码。

```bash
curl -fsS -u 'your-admin-name' \
  'https://monitor.example.com/api.php?action=data&kind=levels&start=2026-11-16&end=2026-11-20'
```

管理员口令也可使用。下面的命令从终端读入口令，输入值不会回显或写进命令历史。

```bash
read -rs -p 'Admin token: ' SPX_REQUEST_TOKEN; printf '\n'
printf 'X-Admin-Token: %s\n' "$SPX_REQUEST_TOKEN" |
  curl -fsS -H @- 'https://monitor.example.com/api.php?action=data&kind=raw&days=7'
unset SPX_REQUEST_TOKEN
```

遇到 `401` 时检查凭据。Basic 认证在本机可用、经 PHP 反向代理后失败时，检查是否传递了 `Authorization` 请求头。遇到 `400` 时，检查是否混用了两种日期参数或填了无效值。

### 下载备份

在 **设置 → 备份** 选日期范围、数据类型和格式。CSV 可以直接用电子表格打开，ZIP 和 TAR.GZ 内有分开的 CSV 及实际覆盖范围清单。合并 CSV 用 `record_type` 标明记录类型。备份只导出行情和 Level 数据，管理员凭据、行情源凭据和告警设置留在服务器上。

```bash
curl -fsS -u 'your-admin-name' -o spx-backup.zip \
  'https://monitor.example.com/api.php?action=backup&kind=both&format=zip&days=30'
```

要下载其他格式，可用 `format=csv` 或 `format=tar.gz`，并把输出文件改为对应扩展名。日期参数与 JSON API 相同。

### 切换行情源

**Yahoo Finance** 可直接使用。使用 **Charles Schwab** 时，先注册并取得 Market Data 应用权限。在 **设置 → 行情源** 填应用凭据和已注册的完整 HTTPS 回调地址。通过仪表盘提供的链接到 Schwab 网站登录，再把登录后跳转的完整 URL 粘回仪表盘完成授权。该 URL 是临时凭据，请勿发到聊天里。回调页打不开时，可从浏览器地址栏复制 URL。

`$SPX` 和 `$VIX` 是可尝试的代码。各指标能否使用取决于应用权限和 Schwab 覆盖范围。缺失或不支持的数据可回退到 Yahoo Finance，仪表盘会按指标显示来源。程序不会自行用 ETF 代替指数。 [Schwab Trader API](https://developer.schwab.com/products/trader-api--individual)

### 留存与更新

- **历史保留天数**可设 1–365 天，默认 180 天。实际扫描记录可存入 SQLite、MySQL 或 PHP 的受保护本地 JSON 文件。增加天数不会让行情源返回更多历史。
- Python 安装可运行 `bash install.sh --setup-storage` 或 `.\install.ps1 -SetupStorage`，选择本机 SQLite 或远程 MySQL。MySQL 数据库需要先创建，账号须能通过 TLS 连接、创建及读写历史表。全新安装 PHP 时，在 `install.php` 选择本地存储或 MySQL。手动配置请参考 [`config.example.php`](https://github.com/tuolaji996/spx-vix-bottom-monitor/blob/main/webapp/config.example.php)。
- 在 **设置 → 更新** 可以手动检查，也可以启用自动检查。支持自动升级的部署可按 `HH:MM` 美东时间安排升级。普通 PHP 主机请下载新版本并保留 `config.php` 和数据，配置了可写的官方 Git 工作区并明确启用自动更新的环境除外。Docker 需要重建并部署镜像。 [官方发布页](https://github.com/tuolaji996/spx-vix-bottom-monitor/releases)

需要让编程助手协助设置时，可使用 [AI 配置提示词](AI-SETUP.md)。
