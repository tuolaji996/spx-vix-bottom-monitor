# Set up SPX Bottom Monitor with an AI coding assistant

[简体中文](#中文)

Copy the prompt below into a coding assistant that can access your project. Fill in the choices you know and leave the rest blank. Enter passwords, API keys, and Schwab callback URLs directly in the installer or dashboard.

## Copyable setup prompt

```text
Set up SPX Bottom Monitor for me and verify that I can use it.

My choices
- Dashboard language: English or 中文
- Installation: local Python (default), PHP hosting, or Docker
- Address and port: 127.0.0.1:8787 by default for local use
- Level history: local storage (default) or MySQL
- Market data: Yahoo Finance (default) or Charles Schwab
- API access: Open or Administrator only
- History retention: 180 Eastern Time calendar days by default
- Updates: check for releases by default, install automatically only if I ask
- Automatic update time: 03:00 Eastern Time by default when enabled
- Optional AI analysis: off by default, or Claude, OpenAI, Gemini, or an OpenAI-compatible endpoint
- Optional AI model, output language, and analysis on new alerts

Use my existing installation if present. Otherwise use the official repository at
https://github.com/tuolaji996/spx-vix-bottom-monitor. Read the installation section
of the README and the API FAQ for the selected version. Find the FAQ at
webapp/API-FAQ.md in the repository or API-FAQ.md in the extracted PHP ZIP.
Preserve existing settings and history, and ask only for choices that block setup.
Keep a new installation local unless I explicitly request public hosting.

Local Python: run bash install.sh --setup-storage from the repository on macOS
or Linux. On Windows, run .\install.ps1 -SetupStorage in PowerShell. Set
SPX_INSTALL_LANG=zh for the installer if I choose Chinese. With an existing
Python environment, use its interpreter to run webapp/setup_storage.py when
needed and start the app with webapp/server.py. Local history uses SQLite.

PHP 8.1+ hosting: use an official spx-monitor-php.zip that includes install.php.
If I have a checkout containing the installer and build script, prepare the ZIP
with python3 scripts/build-php-package.py. Guide me through extracting the ZIP into
my site folder, opening install.php over HTTPS, and downloading and uploading the
verification file beside install.php in the hosting panel. Let me enter the admin
credentials and choose storage in the browser. The wizard writes config.php and
shows the cron command. If automatic scans are wanted, have me add that command
in the hosting panel. Local PHP history uses private SQLite when supported, with
protected JSON as the fallback. Preserve config.php and data on an existing site.
If my version predates the wizard, show me its README's manual PHP steps.

Docker: follow the README for the selected version. Use a persistent data volume
and keep the default published port on loopback unless I request public access.
For public Python or Docker, configure HTTPS and let me set SPX_ADMIN_TOKEN
through the deployment environment. For new public PHP installations using the
wizard, use the administrator account created during setup. Confirm my intended
API access mode before making any data public.

For MySQL, let me provide an existing TLS-enabled database, an account with the
required table permissions, and a CA file when needed. The wizard creates the
history table. Verify the active backend without printing database credentials.
For Schwab, have me authorize my approved app on Schwab's site and paste the
complete redirected URL directly into Settings → Data source. Check the source
reported for each series and identify any Yahoo Finance fallback.

If I choose AI analysis, guide me to Settings → Monitoring. Let me enter the API
key directly. For an OpenAI-compatible endpoint, use the Base URL and model ID I
provide. On PHP, Claude requires composer install in the folder containing
composer.json. OpenAI, Gemini, and compatible endpoints use PHP's cURL extension.
Run one analysis only if I ask for a provider test. Keep automatic analysis on
new alerts off unless I enable it.

In Settings → Updates, verify that release checks work. A PHP ZIP installation
checks for releases and requires a manual file update that preserves config.php
and data. PHP one-click updates require a writable checkout of the official repository with SPX_PHP_GIT_UPDATES
enabled in config.php. Scheduled PHP updates also need cron. Docker updates use
an image rebuild. Enable a supported automatic update schedule only if I ask.

Keep real credentials out of chat, tracked files, command arguments, logs, and
public configuration. Have me complete external sign-ins and secret entry in
the appropriate browser or hosting panel. Avoid changing an existing storage
backend, public access policy, or update settings without my instruction.

Check api.php?action=health, open the dashboard, and verify Level history. Check
a small read-only API response and open an export for the same period. If reads
are administrator-only, confirm that an unauthenticated request returns 401 and
that signed-in access succeeds. Distinguish recorded scans from replay. Report
the URL, settings, coverage gaps, and any remaining browser or hosting step.
During these checks, leave deployment, upgrade, and trading actions untouched.
```

## Enable AI analysis in the dashboard

1. Open **Settings → Monitoring** and select Claude, OpenAI, Gemini, or an OpenAI-compatible provider. Leave AI off to use the rule engine alone.
2. Enter the provider’s **API Key** and choose an **AI output language**. For a compatible provider, enter the model ID and its API **Base URL**, such as `http://localhost:11434/v1` if Ollama runs on the same machine as the monitor. The app appends `/chat/completions`. Supply a key if the endpoint requires one. Enter the appropriate key again if you change provider or Base URL.
3. Select **Save**, then **Run AI analysis** in the dashboard. Enable automatic AI analysis on new alerts only if you want it. AI receives the current snapshot and recent events and leaves the rule engine’s recorded Level unchanged.

On PHP, install the Claude dependencies with `composer install` in the folder containing `composer.json`. This is the extracted app folder for the PHP ZIP or `webapp/` for a full checkout. The other providers use PHP cURL. For read and backup examples, see the [API FAQ](API-FAQ.md).

## 中文

将下面的提示词复制给能访问项目的编程助手。填写已确定的选项，其余可留空。密码、API 密钥和 Schwab 回调网址请直接填入安装向导或仪表盘。

### 可复制的配置提示词

```text
请帮我配置 SPX Bottom Monitor，并验证我能正常使用。

我的选项
- 界面语言：中文或 English
- 安装方式：本机 Python（默认）、PHP 主机或 Docker
- 地址和端口：本机默认 127.0.0.1:8787
- Level 历史存储：本地存储（默认）或 MySQL
- 行情数据源：Yahoo Finance（默认）或 Charles Schwab
- API 权限：开放或仅限管理员
- 历史保留期：默认 180 个美东日历日
- 更新：默认检查新版本，只有我要求时才启用自动安装
- 自动安装时间：开启时默认美东时间 03:00
- 可选 AI 分析：默认关闭，也可选 Claude、OpenAI、Gemini 或 OpenAI 兼容服务
- 可选设置：AI 模型、输出语言，以及是否在新告警时自动分析

已有安装时请使用现有目录，否则使用官方仓库
https://github.com/tuolaji996/spx-vix-bottom-monitor。
先阅读所选版本的 README 安装说明和 API FAQ。仓库中的 FAQ 位于
webapp/API-FAQ.md，PHP ZIP 解压后的 FAQ 位于应用目录。
保留现有设置和历史记录，只询问会阻碍安装的选项。
没有明确要求公网部署时，请使用本机安装。

本机 Python：macOS 或 Linux 在仓库目录运行 bash install.sh --setup-storage。
Windows 在 PowerShell 运行 .\install.ps1 -SetupStorage。
需要中文安装界面时，设置 SPX_INSTALL_LANG=zh。已有 Python 环境时，
用该环境的解释器按需运行 webapp/setup_storage.py，再运行 webapp/server.py。
本机 Python 历史记录使用 SQLite。

PHP 8.1+ 主机：使用包含 install.php 的官方 spx-monitor-php.zip。
如果当前仓库已有安装向导和打包脚本，可运行 python3 scripts/build-php-package.py。
引导我将 ZIP 解压到网站目录，通过 HTTPS 打开 install.php，下载验证文件，
然后用主机面板把验证文件上传到 install.php 所在目录。
由我在浏览器创建管理员账号并选择存储。向导会生成 config.php 和 cron 命令。
如需自动扫描，请让我把命令添加到主机面板的定时任务。
PHP 本地存储优先使用网站根目录之外的 SQLite，否则使用受保护的 JSON。
更新现有网站时保留 config.php 和数据。旧版本没有向导时，按该版本 README
中的手动 PHP 步骤操作。

Docker：按所选版本的 README 部署并使用持久数据卷。除非我要求公网访问，
否则端口只绑定到本机。Python 或 Docker 对公网开放时，使用 HTTPS，
由我在部署环境中设置 SPX_ADMIN_TOKEN。新装 PHP 向导会创建管理员账号。
公开数据前，请确认我选择的 API 访问权限。

选择 MySQL 时，由我提供已启用 TLS 的数据库、有建表和读写权限的账号，以及
需要的 CA 文件。向导负责建表，请核验实际使用的后端，并保护数据库凭据。
选择 Schwab 时，请让我在 Schwab 官网授权已获批的应用，然后把完整回调网址
直接粘贴到「设置 → 数据源」。核对每个指标的行情来源，并注明用了 Yahoo Finance
回退的项目。

如我选择 AI 分析，引导我在「设置 → 监控」选择提供商，由我输入 API 密钥。
使用 OpenAI 兼容服务时，填写我提供的 Base URL 和模型 ID。PHP 上使用 Claude
需要在 composer.json 所在目录运行 composer install。其他提供商使用 PHP cURL。
只有我要求测试服务时才运行一次分析。新告警自动分析默认保持关闭。

在「设置 → 更新」中检查 GitHub 版本查询是否正常。PHP ZIP 安装支持检查新版本，
升级时需要手动替换程序文件，并保留 config.php 和数据。PHP 一键升级需要可写的官方 Git 仓库副本，且在
config.php 中启用 SPX_PHP_GIT_UPDATES。定时升级还需要 cron。Docker 通过重建
镜像升级。只有我明确要求时才开启受支持的定时升级。

真实凭据只由我在适当的浏览器界面或主机面板输入，避免写入聊天、受版本控制的
文件、命令参数、日志或公开配置。未经我要求，请保留现有存储后端、API 访问策略
及更新设置。

检查 api.php?action=health，打开仪表盘并核对 Level 历史。试一次小范围只读 API
查询并打开同一区间的导出文件。若设为仅限管理员，确认未登录访问返回 401，
登录后可以读取。区分实际扫描和回放。最后报告访问地址、采用的配置、尚未验证的
行情范围及仍需我完成的操作。验收期间请保持现有部署，不执行升级或交易。
```

### 在仪表盘启用 AI 分析

1. 打开「设置 → 监控」，选择 Claude、OpenAI、Gemini 或 OpenAI 兼容服务。也可关闭 AI，只使用规则引擎。
2. 填写提供商的 **API Key**，并选择 **AI 输出语言**。兼容服务还需填写模型 ID 和 API **Base URL**。如果 Ollama 与监控程序运行在同一台机器上，可用 `http://localhost:11434/v1`。程序会自动附加 `/chat/completions`。如果服务需要密钥，请一并填写。更换提供商或 Base URL 时，请重新填写对应密钥。
3. 点击「保存」，回到仪表盘点击「生成 AI 分析」。如需在新告警时自动分析，再开启相应选项。AI 会收到当前行情快照和近期事件，规则引擎记录的 Level 保持原样。

PHP 使用 Claude 时，请在 `composer.json` 所在目录运行 `composer install`。ZIP 安装时使用解压后的应用目录，完整仓库则使用 `webapp/`。其他提供商通过 PHP cURL 调用。读取与备份示例见 [API FAQ](API-FAQ.md#中文)。
