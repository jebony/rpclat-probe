#!/usr/bin/env python3
"""Probe JSON-RPC endpoints for latency and block freshness."""

from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request
from urllib.parse import urlsplit

DEFAULT_DB = "rpclat.sqlite3"
DEFAULT_TIMEOUT = 4.0
USER_AGENT = "rpclat/0.1"


@dataclass
class Sample:
    label: str
    url: str
    latency_ms: float
    block: int | None
    ok: bool
    error: str | None = None


@dataclass
class EndpointReport:
    label: str
    url: str
    samples: list[Sample]
    median_ms: float | None
    min_ms: float | None
    max_ms: float | None
    block: int | None
    ok_count: int
    lag: int | None = None

    def as_dict(self) -> dict:
        data = asdict(self)
        data["samples"] = [asdict(item) for item in self.samples]
        return data


def parse_endpoints(text: str) -> list[tuple[str, str]]:
    endpoints: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) == 1:
            url = parts[0]
            label = urlsplit(url).hostname or url
        elif len(parts) == 2:
            label, url = parts
        else:
            raise ValueError(f"bad endpoint line: {line}")
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"unsupported endpoint: {url}")
        endpoints.append((label, url))
    if not endpoints:
        raise ValueError("endpoint file is empty")
    return endpoints


def _rpc(url: str, method: str, params: list, timeout: float) -> object:
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        separators=(",", ":"),
    ).encode("utf-8")
    req = request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout) as response:
            payload = response.read()
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:120]
        raise RuntimeError(f"http {exc.code}: {detail}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"network: {exc.reason}") from exc
    try:
        data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("invalid json response") from exc
    if data.get("error") is not None:
        raise RuntimeError(str(data["error"])[:160])
    if "result" not in data:
        raise RuntimeError("missing result")
    return data["result"]


def _block_number(value: object) -> int:
    if not isinstance(value, str) or not value.startswith("0x"):
        raise ValueError("block number is not hex")
    return int(value, 16)


def _short_error(exc: Exception) -> str:
    message = " ".join(str(exc).splitlines()).strip()
    return f"{type(exc).__name__}: {message}"[:180]


def probe_endpoint(label: str, url: str, samples: int, timeout: float) -> EndpointReport:
    rows: list[Sample] = []
    for _ in range(samples):
        started = time.perf_counter()
        try:
            result = _rpc(url, "eth_blockNumber", [], timeout)
            block = _block_number(result)
            latency = (time.perf_counter() - started) * 1000.0
            rows.append(Sample(label, url, latency, block, True))
        except Exception as exc:
            latency = (time.perf_counter() - started) * 1000.0
            rows.append(Sample(label, url, latency, None, False, _short_error(exc)))
    good = [row for row in rows if row.ok and row.block is not None]
    latencies = [row.latency_ms for row in good]
    blocks = [row.block for row in good if row.block is not None]
    return EndpointReport(
        label=label,
        url=url,
        samples=rows,
        median_ms=statistics.median(latencies) if latencies else None,
        min_ms=min(latencies) if latencies else None,
        max_ms=max(latencies) if latencies else None,
        block=blocks[-1] if blocks else None,
        ok_count=len(good),
    )


def store_results(db_path: str, reports: list[EndpointReport], started_at: str) -> int:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS runs ("
            "id INTEGER PRIMARY KEY, started_at TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS samples ("
            "id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL, label TEXT NOT NULL, "
            "url TEXT NOT NULL, latency_ms REAL NOT NULL, block INTEGER, "
            "ok INTEGER NOT NULL, error TEXT, "
            "FOREIGN KEY(run_id) REFERENCES runs(id))"
        )
        cur = conn.execute("INSERT INTO runs(started_at) VALUES (?)", (started_at,))
        run_id = int(cur.lastrowid)
        rows = []
        for report in reports:
            for sample in report.samples:
                rows.append(
                    (
                        run_id,
                        sample.label,
                        sample.url,
                        sample.latency_ms,
                        sample.block,
                        int(sample.ok),
                        sample.error,
                    )
                )
        conn.executemany(
            "INSERT INTO samples(run_id, label, url, latency_ms, block, ok, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.commit()
        return run_id
    finally:
        conn.close()


def _fmt_ms(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def render_table(reports: list[EndpointReport]) -> str:
    lines = ["LABEL              MEDIAN   MIN   MAX   BLOCK   LAG   OK"]
    for report in reports:
        block = "-" if report.block is None else str(report.block)
        lag = "-" if report.lag is None else str(report.lag)
        lines.append(
            f"{report.label[:18]:18} {_fmt_ms(report.median_ms):>6} "
            f"{_fmt_ms(report.min_ms):>5} {_fmt_ms(report.max_ms):>5} "
            f"{block:>7} {lag:>5} {report.ok_count}/{len(report.samples)}"
        )
    return "\n".join(lines)


def _apply_lag(reports: list[EndpointReport]) -> None:
    blocks = [report.block for report in reports if report.block is not None]
    if not blocks:
        return
    newest = max(blocks)
    for report in reports:
        report.lag = newest - report.block if report.block is not None else None


def run(args: argparse.Namespace) -> int:
    text = Path(args.endpoints).read_text(encoding="utf-8")
    pairs = parse_endpoints(text)
    reports = [
        probe_endpoint(label, url, args.samples, args.timeout)
        for label, url in pairs
    ]
    _apply_lag(reports)
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_id = None if args.no_store else store_results(args.db, reports, started_at)
    if args.json:
        payload = {
            "started_at": started_at,
            "run_id": run_id,
            "endpoints": [report.as_dict() for report in reports],
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(render_table(reports))
        if run_id is not None:
            print(f"stored run {run_id} in {args.db}")
    return 0 if any(report.ok_count for report in reports) else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rpclat",
        description="Measure JSON-RPC latency and block freshness.",
    )
    parser.add_argument("endpoints", type=Path, help="file with one URL per line")
    parser.add_argument("--samples", type=int, default=5, help="samples per endpoint")
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="request timeout in seconds",
    )
    parser.add_argument("--db", default=DEFAULT_DB, help="sqlite database path")
    parser.add_argument("--no-store", action="store_true", help="skip sqlite writes")
    parser.add_argument("--json", action="store_true", help="emit json instead of a table")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.samples < 1:
        parser.error("--samples must be >= 1")
    if args.timeout <= 0:
        parser.error("--timeout must be > 0")
    try:
        return run(args)
    except (OSError, ValueError) as exc:
        print(f"rpclat: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
