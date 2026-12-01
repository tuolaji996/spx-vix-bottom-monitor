#!/usr/bin/env python3
"""Choose where the monitor stores recorded Level observations."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from level_store import SQLITE_NAME, LevelStore, read_config, save_config


DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
ET = ZoneInfo("America/New_York")
MESSAGES = {
    "title": ("Level history storage", "Level 历史存储"),
    "local": ("  1. Local SQLite", "  1. 本地 SQLite"),
    "remote": ("  2. Remote MySQL (TLS required)", "  2. 远程 MySQL（需要 TLS）"),
    "keep": ("keep current settings", "保留当前设置"),
    "choose": ("Select 1 or 2, or press Enter to skip [{default}]: ",
               "请选择 1 或 2，或按 Enter 跳过 [{default}]："),
    "kept_mysql": ("Keeping the configured MySQL history database.", "已保留当前配置的 MySQL 历史数据库。"),
    "bad_choice": ("Enter 1 for SQLite or 2 for MySQL.", "请输入 1 选择 SQLite，或输入 2 选择 MySQL。"),
    "host": ("MySQL host: ", "MySQL 主机名或 IP 地址："),
    "bad_host": ("Enter a hostname or IP address without a URL scheme.", "请输入主机名或 IP 地址，省略 URL 协议前缀。"),
    "port": ("MySQL port [3306]: ", "MySQL 端口 [3306]："),
    "bad_port": ("The port must be an integer from 1 to 65535.", "端口必须是 1 到 65535 之间的整数。"),
    "database": ("Existing MySQL database name: ", "已有的 MySQL 数据库名称："),
    "user": ("MySQL user: ", "MySQL 用户名："),
    "bad_credentials": ("Enter the database name and username.", "请输入数据库名称和用户名。"),
    "password": ("MySQL password: ", "MySQL 密码："),
    "password_terminal": ("Run the MySQL setup in a terminal that can hide the password.", "请在可以隐藏密码输入的终端中运行 MySQL 设置。"),
    "tls_ca": ("TLS CA certificate path (PEM; Enter uses system trust): ",
               "TLS CA 证书路径（PEM 格式，按 Enter 使用系统信任证书）："),
    "bad_ca": ("The TLS CA certificate file could not be read.", "无法读取 TLS CA 证书文件。"),
    "missing_driver": ("MySQL setup requires PyMySQL. Install the dependencies in webapp/requirements.txt.",
                       "MySQL 设置需要 PyMySQL。请安装 webapp/requirements.txt 中的依赖。"),
    "mysql_code": (" (code {code})", "（错误代码 {code}）"),
    "mysql_init_failed": ("MySQL initialization failed{suffix}. Verify the server, TLS certificate, existing database, "
                          "credentials, and permission to create the history table.",
                          "MySQL 初始化失败{suffix}。请检查服务器、TLS 证书、已有数据库、登录凭据以及创建历史表的权限。"),
    "sqlite_init_failed": ("Could not initialize SQLite. Check permissions and free space in the data directory.",
                           "无法初始化 SQLite。请检查数据目录的权限和剩余磁盘空间。"),
    "source_failed": ("Could not read the current history database. Restore its access before switching.",
                      "无法读取当前历史数据库。请恢复访问后再切换。"),
    "copy_failed": ("Could not apply the retention window or copy observations to the selected database.",
                    "无法应用保留期限或将历史记录复制到所选数据库。"),
    "save_failed": ("Could not save the history storage settings. Check permissions in the data directory.",
                    "无法保存历史存储设置。请检查数据目录的权限。"),
    "cancelled": ("\nStorage setup cancelled. Previous settings kept.", "\n已取消存储设置。已保留原有设置。"),
    "setup_error": ("{error} Previous settings kept.", "{error} 已保留原有设置。"),
    "read_failed": ("Could not read the history storage settings. Previous settings kept.",
                    "无法读取历史存储设置。已保留原有设置。"),
    "mysql_ready": ("MySQL history table is ready.", "MySQL 历史表已就绪。"),
    "sqlite_ready": ("Local SQLite history database is ready.", "本地 SQLite 历史数据库已就绪。"),
}


class SetupError(Exception):
    pass


def message(key, lang, **values):
    english, chinese = MESSAGES[key]
    return (chinese if lang == "zh" else english).format(**values)


def prompt_mysql(lang="en"):
    host = input(message("host", lang)).strip()
    if not host or any(char.isspace() for char in host) or "://" in host:
        raise SetupError(message("bad_host", lang))

    try:
        port = int(input(message("port", lang)).strip() or "3306")
    except ValueError:
        raise SetupError(message("bad_port", lang)) from None
    if not 1 <= port <= 65535:
        raise SetupError(message("bad_port", lang))

    database = input(message("database", lang)).strip()
    user = input(message("user", lang)).strip()
    if not database or not user:
        raise SetupError(message("bad_credentials", lang))

    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            password = getpass.getpass(message("password", lang))
        except getpass.GetPassWarning:
            raise SetupError(message("password_terminal", lang)) from None

    ca = input(message("tls_ca", lang)).strip()
    if ca:
        ca_path = Path(ca).expanduser().resolve()
        if not ca_path.is_file():
            raise SetupError(message("bad_ca", lang))
        ca = str(ca_path)

    return {
        "backend": "mysql", "host": host, "port": port, "database": database,
        "user": user, "password": password, "ssl_ca": ca,
    }


def storage_location(config):
    return tuple(config.get(field) for field in ("backend", "host", "port", "database"))


def retention_window(directory):
    today = datetime.now(ET).date()
    try:
        settings = json.loads((directory / "settings.json").read_text(encoding="utf-8"))
        days = settings.get("history_retention_days", 180) if isinstance(settings, dict) else 180
    except (FileNotFoundError, json.JSONDecodeError):
        days = 180
    if type(days) is not int or not 1 <= days <= 365:
        days = 180
    return (today - timedelta(days=days - 1)).isoformat(), today.isoformat()


def initialize_store(directory, config, current, lang="en"):
    destination = LevelStore(directory, config)
    try:
        destination.initialize()
    except ImportError:
        raise SetupError(message("missing_driver", lang)) from None
    except Exception as exc:
        if destination.backend == "mysql":
            error_code = exc.args[0] if exc.args and type(exc.args[0]) is int else None
            suffix = message("mysql_code", lang, code=error_code) if error_code is not None else ""
            raise SetupError(message("mysql_init_failed", lang, suffix=suffix)) from None
        raise SetupError(message("sqlite_init_failed", lang)) from None

    switching = storage_location(config) != storage_location(current)
    existing = current["backend"] == "mysql" or (directory / SQLITE_NAME).is_file()
    cutoff, today = retention_window(directory)
    previous = []
    if switching and existing:
        try:
            previous = LevelStore(directory, current).read(cutoff, today)
        except Exception:
            raise SetupError(message("source_failed", lang)) from None
    try:
        destination.import_observations(previous, cutoff)
    except Exception:
        raise SetupError(message("copy_failed", lang)) from None

    try:
        save_config(directory, config)
    except OSError:
        raise SetupError(message("save_failed", lang)) from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", action="store_true", help="Select local SQLite without interactive prompts.")
    parser.add_argument("--lang", choices=("en", "zh"), help="Wizard language (default: SPX_INSTALL_LANG or en).")
    args = parser.parse_args(argv)
    lang = args.lang or os.environ.get("SPX_INSTALL_LANG", "").strip().lower()
    directory = Path(os.environ.get("SPX_DATA_DIR", DEFAULT_DATA_DIR))

    try:
        current = read_config(directory)
        config = {"backend": "sqlite"}
        if not args.sqlite:
            for line in ("title", "local", "remote"):
                print(message(line, lang))
            default = message("keep", lang) if current["backend"] == "mysql" else "SQLite"
            choice = input(message("choose", lang, default=default)).strip().lower()
            skip = choice in ("", "skip", "跳过", "跳過")
            if skip and current["backend"] == "mysql":
                print(message("kept_mysql", lang))
                return 0
            if choice in ("2", "mysql"):
                config = prompt_mysql(lang)
            elif not skip and choice not in ("1", "sqlite"):
                raise SetupError(message("bad_choice", lang))

        initialize_store(directory, config, current, lang)
    except (KeyboardInterrupt, EOFError):
        print(message("cancelled", lang), file=sys.stderr)
        return 1
    except SetupError as exc:
        print(message("setup_error", lang, error=exc), file=sys.stderr)
        return 1
    except (OSError, ValueError):
        print(message("read_failed", lang), file=sys.stderr)
        return 1

    print(message("mysql_ready" if config["backend"] == "mysql" else "sqlite_ready", lang))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
