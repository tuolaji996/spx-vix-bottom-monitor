# Set up SPX Bottom Monitor with an AI coding assistant

[中文](#中文)

Copy the prompt below into a coding assistant with access to your local project. Replace the choices you know. Leave the others blank so the assistant can use the defaults. Enter passwords, provider keys, and callback URLs directly into the installer or dashboard when prompted.

```text
Set up SPX Bottom Monitor for me and verify that I can use it.

My choices
- Language: English or 中文
- Install: local Python, PHP hosting, or Docker
- Address and port: default local address 127.0.0.1:8787
- Storage: SQLite or MySQL
- Data source: Yahoo Finance or Charles Schwab
- API access: Open or Administrator only
- History retention: default 180 Eastern Time calendar days
- Updates: check periodically, and install automatically only if I ask
- Automatic update time: default 03:00 Eastern Time when enabled

Use the existing project if I have it checked out. Otherwise use the official
repository at https://github.com/tuolaji996/spx-vix-bottom-monitor. Inspect the
README and webapp/API-FAQ.md and check the actual entry points before running
commands. Preserve my existing settings and history. Ask only for a choice that
blocks setup, such as a deployment location. Keep the default install local
unless I explicitly request a public deployment.

For macOS/Linux, run bash install.sh --setup-storage from the project. On Windows,
use PowerShell and .\install.ps1 -SetupStorage. The guided installer sets up the
environment and starts the server. If I already have the Python environment, use
that Python to run webapp/setup_storage.py as needed, then start the monitor
with python3 webapp/server.py or the environment’s equivalent Python command.
Set SPX_INSTALL_LANG=zh before running the installer if I choose 中文.
For Docker or PHP, follow the corresponding README instructions. On public PHP,
configure HTTPS and let me enter a bootstrap ADMIN_TOKEN in the private
webapp/config.php before setting up the administrator account in the dashboard.

Use SQLite and Yahoo Finance when I leave the storage and data source blank.
For MySQL, let me enter the existing database details and any CA file directly
in the wizard. Confirm TLS and history storage from the running app. For Schwab,
guide me through the dashboard’s own login flow. I will sign in on Schwab’s
site and paste the redirect URL directly into the dashboard. Verify which
symbols the app actually returns and report any Yahoo fallback by series.
Apply only the API access and automatic update options I selected.

Keep all real credentials out of chat, source files, logs, command arguments,
and public configuration. Use the dashboard or the interactive installer for
secret entry. Never print credentials or guess an API key, account name, callback
URL, or market symbol. Ask me to complete any external sign-in in my browser.

Verify the app’s health and open the dashboard. Check the Level history filters
and make one small read-only API request. Try an export for the same period and
confirm that it can be opened. For Administrator-only access, show that an
unauthenticated request returns 401 and an authenticated request succeeds.
Verify the option and schedule settings without publishing, updating, or
placing trades. Report the URL, selected settings, checks that succeeded, and
any remaining browser or hosting step. Distinguish recorded scan data from replay
and identify any data or provider coverage you could not verify.
```

The setup prompt configures the monitor. For an AI analysis inside the dashboard, select an AI provider in Settings and run **Run AI analysis**. For API examples and backup formats, see the [API FAQ](API-FAQ.md).

## 中文

将下面的提示词复制给能访问项目的编程助手。填写你已确定的选项，其他选项可留空。密码、行情源密钥和回调 URL 请直接填入安装程式或仪表盘。

```text
请帮我配置 SPX Bottom Monitor，并验证我能正常使用。

我的选项
- 语言：中文或 English
- 安装方式：本机 Python、PHP 主机或 Docker
- 地址和端口：默认本机 127.0.0.1:8787
- 历史存储：SQLite 或 MySQL
- 行情源：Yahoo Finance 或 Charles Schwab
- API 权限：开放或仅管理员
- 历史保留天数：默认 180 个美东日历日
- 更新：定期检查，只有我明确要求时才启用自动安装
- 自动安装时间：开启时默认美东 03:00

如果已有项目目录，请使用现有目录。否则使用官方仓库
https://github.com/tuolaji996/spx-vix-bottom-monitor。
执行前先读 README 和 webapp/API-FAQ.md，并核对实际命令。
保留我的现有设置和历史，只问会阻碍配置的选项，例如部署位置。
我没有要求公开部署时，请保留默认的本机安装。

macOS/Linux 在项目目录运行 bash install.sh --setup-storage。
Windows 在 PowerShell 运行 .\install.ps1 -SetupStorage。
引导安装会准备运行环境并启动监控。已安装 Python 环境时，
使用该环境的 Python 运行 webapp/setup_storage.py（如需换存储），
再运行 python3 webapp/server.py 或该环境对应的 Python 命令。
Docker 和 PHP 按 README 对应方式安装。PHP 对外部署先用 HTTPS，
让我在私有的 webapp/config.php 中设置初始 ADMIN_TOKEN，
再从仪表盘配置管理员账号。

没选存储或行情源时，用 SQLite 和 Yahoo Finance。选 MySQL 时，
让我直接在安装程式中输入已创建的数据库信息和需要的 CA 文件，
启动后再验证 TLS 和历史存储。选 Schwab 时，引导我用仪表盘完成
授权。我会在 Schwab 官网登录，把跳转 URL 直接填回仪表盘。
请逐项核实可用的行情代码，并说明哪些使用了 Yahoo 回退。
按我选择的方式设置 API 权限和自动更新。

实际凭据不要放进聊天、源码、日志、命令参数或公开配置。
凭据由我直接在仪表盘或引导安装中输入。不要输出或猜测账号、
密钥、回调 URL 或行情代码。需要外部登录时，由我在浏览器完成。

核验服务健康状态并打开仪表盘，检查 Level 历史过滤功能，
执行一次小范围的只读 API 请求，并下载同一时间范围的数据，
确认文件可以打开。若 API 设为仅管理员，验证无凭据返回 401、
正确认证可以读取。核对更新选项和时间设置，不执行发布、升级或交易。
最后报告访问地址、采用的设置、成功的检查以及仍需我完成的操作。
请区分实际扫描和回放，并写清哪些来源和行情覆盖范围尚未验证。
```

这是安装与配置提示词。需要在仪表盘生成行情分析时，在设置中选择 AI 提供商，再点 **生成 AI 分析**。API 示例和备份格式见 [API FAQ](API-FAQ.md#中文)。
