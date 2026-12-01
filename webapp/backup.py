"""Build date-scoped downloads from provider candles and Level history."""

from __future__ import annotations

import csv
import io
import json
import math
import re
import tarfile
import zipfile
from datetime import date, timedelta


RAW_FIELDS = ("date", "series", "symbol", "provider", "open", "high", "low", "close", "volume")
LEVEL_FIELDS = ("date", "provenance", "observed_at", "provider", "level", "action", "zone", "r",
                "positive_signals", "negative_signals")
COMBINED_FIELDS = ("record_type", *RAW_FIELDS, *(field for field in LEVEL_FIELDS if field not in RAW_FIELDS))
FORMATS = {"csv": "text/csv; charset=utf-8", "zip": "application/zip", "tar.gz": "application/gzip"}


def backup_options(params: dict, today: date) -> dict:
    """Validate either an inclusive explicit range or a count of Eastern calendar days."""
    kind = params.get("kind", "both")
    file_format = params.get("format", "zip")
    if kind not in ("raw", "levels", "both"):
        raise ValueError("kind must be raw, levels, or both")
    if not isinstance(file_format, str) or file_format not in FORMATS:
        raise ValueError("format must be csv, zip, or tar.gz")

    start, end, days = (params.get(key, "") for key in ("start", "end", "days"))
    if not all(isinstance(value, str) for value in (start, end, days)):
        raise ValueError("days, start, and end must be single values")
    if start or end:
        if days or not all(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) for value in (start, end)):
            raise ValueError("use days, or both start and end in YYYY-MM-DD format")
        try:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError:
            raise ValueError("start and end must be valid calendar dates") from None
        if not 0 <= (last - first).days < 365 or last > today:
            raise ValueError("date range must be 1–365 days long and end on or before today")
    else:
        days = days or "30"
        if not re.fullmatch(r"[0-9]{1,3}", days) or not 1 <= int(days) <= 365:
            raise ValueError("days must be an integer from 1 to 365")
        first, last = today - timedelta(days=int(days) - 1), today
    return {"start": first.isoformat(), "end": last.isoformat(), "kind": kind, "format": file_format}


def _in_range(day, options: dict) -> bool:
    return isinstance(day, str) and options["start"] <= day <= options["end"]


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _raw_rows(data: dict, options: dict, provider: str) -> list[dict]:
    rows = []
    for key, series in data.items():
        if not series:
            continue
        for bar in series.get("bars", []):
            if not _in_range(bar.get("date"), options):
                continue
            rows.append({
                "date": bar["date"], "series": key, "symbol": series.get("symbol"),
                "provider": series.get("provider") or series.get("source") or provider,
                **{field: _number(bar.get(field)) for field in ("open", "high", "close", "volume")},
                "low": _number(bar.get("raw_low", bar.get("low"))),
            })
    return sorted(rows, key=lambda row: (row["date"], row["series"]))


def _level_row(day: str, signal: dict, provenance: str, provider: str | None) -> dict:
    return {
        "date": day, "provenance": provenance, "observed_at": signal.get("at"), "provider": provider,
        "level": signal.get("level"), "action": signal.get("action"), "zone": signal.get("zone"),
        "r": _number(signal.get("r")),
        **{group + "_signals": "|".join(item["key"] for item in signal.get(group, []) if isinstance(item.get("key"), str))
           for group in ("positive", "negative")},
    }


def _level_rows(chart: dict, observations: list, options: dict, provider: str) -> list[dict]:
    rows = []
    for session in chart.get("sessions", []):
        if session.get("signal") and _in_range(session.get("date"), options):
            rows.append(_level_row(session["date"], session["signal"], "replay", provider))
    for observed in observations:
        if _in_range(observed.get("date"), options):
            source = observed.get("provider") or observed.get("source")
            rows.append(_level_row(observed["date"], observed, "recorded", source))
    return sorted(rows, key=lambda row: (row["date"], row["provenance"]))


def _plain_cell(value):
    # CSV files can be opened directly in spreadsheets. Keep untrusted strings inert.
    if isinstance(value, str) and (value.startswith(("\t", "\r", "\n"))
                                   or value.lstrip().startswith(("=", "+", "-", "@"))):
        return "'" + value
    return value


def _csv(rows: list[dict], fields: tuple) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(fields)
    writer.writerows([_plain_cell(row.get(field)) for field in fields] for row in rows)
    return stream.getvalue().encode("utf-8")


def _coverage(rows: list[dict]) -> dict:
    return {"rows": len(rows), "first": rows[0]["date"] if rows else None,
            "last": rows[-1]["date"] if rows else None}


def build_backup(options: dict, raw_data: dict, chart: dict, observations: list,
                 errors=()) -> tuple[str, str, bytes]:
    """Return the fixed filename, content type, and complete download bytes."""
    file_format, kind = options["format"], options["kind"]
    provider = chart.get("source") or "Yahoo Finance"
    raw = _raw_rows(raw_data, options, provider) if kind in ("raw", "both") else None
    levels = _level_rows(chart, observations, options, provider) if kind in ("levels", "both") else None
    name = f"spx-{kind}-{options['start']}-to-{options['end']}.{file_format}"

    if file_format == "csv":
        if levels is None:
            body = _csv(raw, RAW_FIELDS)
        elif raw is None:
            body = _csv(levels, LEVEL_FIELDS)
        else:
            rows = ([{"record_type": "raw", **row} for row in raw]
                    + [{"record_type": "level", **row} for row in levels])
            body = _csv(rows, COMBINED_FIELDS)
        return name, FORMATS[file_format], body

    manifest = {
        "schema_version": 1, "start": options["start"], "end": options["end"],
        "calendar_timezone": "America/New_York", "provider_issue_count": len(errors),
        "coverage": {},
        "notes": [
            "The requested range is inclusive. Only available data is exported.",
            "Recorded levels are saved observations. Replayed levels use current rules and observation zones.",
        ],
    }
    files = {}
    if raw is not None:
        files["raw.csv"] = _csv(raw, RAW_FIELDS)
        manifest["coverage"]["raw"] = _coverage(raw)
    if levels is not None:
        files["levels.csv"] = _csv(levels, LEVEL_FIELDS)
        manifest["coverage"]["levels"] = _coverage(levels)
    files["manifest.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    stream = io.BytesIO()
    if file_format == "zip":
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
            for filename, content in files.items():
                archive.writestr(filename, content)
    else:
        with tarfile.open(fileobj=stream, mode="w:gz", format=tarfile.USTAR_FORMAT) as archive:
            for filename, content in files.items():
                entry = tarfile.TarInfo(filename)
                entry.size = len(content)
                archive.addfile(entry, io.BytesIO(content))
    return name, FORMATS[file_format], stream.getvalue()
