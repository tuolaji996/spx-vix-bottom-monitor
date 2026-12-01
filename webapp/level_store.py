"""Storage for recorded Level observations. Alert settings and credentials stay local."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


CONFIG_NAME = "history-storage.json"
SQLITE_NAME = "level-history.sqlite3"
SQLITE_SCHEMA = """
    CREATE TABLE IF NOT EXISTS spx_level_history (
        session_date TEXT NOT NULL PRIMARY KEY,
        observed_at INTEGER NOT NULL,
        payload TEXT NOT NULL
    )
"""
MYSQL_SCHEMA = """
    CREATE TABLE IF NOT EXISTS spx_level_history (
        session_date DATE NOT NULL PRIMARY KEY,
        observed_at BIGINT NOT NULL,
        payload LONGTEXT NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""
SQLITE_WRITE = """
    INSERT INTO spx_level_history (session_date, observed_at, payload) VALUES (?, ?, ?)
    ON CONFLICT(session_date) DO UPDATE SET observed_at=excluded.observed_at, payload=excluded.payload
    WHERE excluded.observed_at > spx_level_history.observed_at
"""
MYSQL_WRITE = """
    INSERT INTO spx_level_history (session_date, observed_at, payload) VALUES (%s, %s, %s)
    ON DUPLICATE KEY UPDATE payload=IF(VALUES(observed_at)>observed_at, VALUES(payload), payload),
        observed_at=GREATEST(observed_at, VALUES(observed_at))
"""


def read_config(directory):
    try:
        config = json.loads((Path(directory) / CONFIG_NAME).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"backend": "sqlite"}
    if not isinstance(config, dict) or config.get("backend") not in ("sqlite", "mysql"):
        raise ValueError("Invalid Level history storage configuration")
    return config


def save_config(directory, config):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / CONFIG_NAME
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(config, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


class LevelStore:
    def __init__(self, directory, config=None):
        self.directory = Path(directory)
        self.config = read_config(directory) if config is None else config
        self.backend = self.config["backend"]
        self.mysql = self.backend == "mysql"
        self.param = "%s" if self.mysql else "?"
        self.writer = MYSQL_WRITE if self.mysql else SQLITE_WRITE

    def _connect(self):
        if self.mysql:
            import pymysql

            config = self.config
            return pymysql.connect(
                host=config["host"], port=config["port"], user=config["user"],
                password=config["password"], database=config["database"], charset="utf8mb4",
                ssl_ca=config.get("ssl_ca") or None, ssl_verify_cert=True, ssl_verify_identity=True,
                connect_timeout=4, read_timeout=4, write_timeout=4,
            )
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.directory / SQLITE_NAME
        descriptor = os.open(path, os.O_CREAT | os.O_RDONLY, 0o600)
        os.close(descriptor)
        return sqlite3.connect(path, timeout=5)

    @contextmanager
    def _transaction(self):
        connection = self._connect()
        try:
            cursor = connection.cursor()
            try:
                if not self.mysql:
                    cursor.execute(SQLITE_SCHEMA)
                yield cursor
                connection.commit()
            finally:
                cursor.close()
        finally:
            connection.close()

    def initialize(self):
        with self._transaction() as cursor:
            if self.mysql:
                cursor.execute(MYSQL_SCHEMA)

    def read(self, cutoff, today):
        with self._transaction() as cursor:
            cursor.execute(
                f"SELECT payload FROM spx_level_history WHERE session_date BETWEEN {self.param} AND {self.param} "
                "ORDER BY session_date DESC",
                (cutoff, today),
            )
            return [json.loads(payload) for (payload,) in cursor.fetchall()]

    @staticmethod
    def _row(observation):
        observed_at = datetime.fromisoformat(observation["at"])
        if observed_at.tzinfo is None:
            raise ValueError("Level observation timestamp needs a time zone")
        return (observation["date"], int(observed_at.timestamp()),
                json.dumps(observation, ensure_ascii=False, allow_nan=False))

    def import_observations(self, observations, cutoff=None):
        rows = [self._row(observation) for observation in observations]
        with self._transaction() as cursor:
            if rows:
                cursor.executemany(self.writer, rows)
            if cutoff is not None:
                cursor.execute(f"DELETE FROM spx_level_history WHERE session_date < {self.param}", (cutoff,))

    def retain(self, cutoff, observation=None):
        with self._transaction() as cursor:
            if observation is not None:
                cursor.execute(self.writer, self._row(observation))
            cursor.execute(f"DELETE FROM spx_level_history WHERE session_date < {self.param}", (cutoff,))
