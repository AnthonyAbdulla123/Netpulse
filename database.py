"""SQLite storage for scan history and agent conversations.

SQLite keeps the demo zero-setup. The schema maps directly onto PostgreSQL
for the Azure deployment (swap the connection, keep the tables).
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "netpulse.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    overall_status  TEXT NOT NULL,
    simulated_fault TEXT,
    results_json    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diagnoses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id     INTEGER NOT NULL REFERENCES scans(id),
    created_at  TEXT NOT NULL,
    question    TEXT,
    answer      TEXT NOT NULL,
    tools_used  TEXT,
    engine      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS simulations (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at     TEXT NOT NULL,
    business       TEXT NOT NULL,
    fault          TEXT NOT NULL,
    root_found     INTEGER NOT NULL,
    tool_calls     INTEGER NOT NULL,
    engine         TEXT NOT NULL,
    agent_seconds  REAL NOT NULL,
    result_json    TEXT NOT NULL
);
"""


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    with _conn() as c:
        c.executescript(SCHEMA)


def save_scan(results: dict) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO scans (created_at, overall_status, simulated_fault, results_json) VALUES (?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), results["overall"],
             results.get("simulated_fault"), json.dumps(results)),
        )
        return cur.lastrowid


def get_scan(scan_id: int) -> dict | None:
    with _conn() as c:
        row = c.execute("SELECT * FROM scans WHERE id=?", (scan_id,)).fetchone()
    if not row:
        return None
    data = json.loads(row["results_json"])
    data["id"], data["created_at"] = row["id"], row["created_at"]
    return data


def list_scans(limit: int = 20) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT id, created_at, overall_status, simulated_fault FROM scans ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def save_diagnosis(scan_id: int, question: str | None, answer: str, tools_used: list, engine: str) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO diagnoses (scan_id, created_at, question, answer, tools_used, engine) VALUES (?,?,?,?,?,?)",
            (scan_id, datetime.now().isoformat(timespec="seconds"), question, answer, json.dumps(tools_used), engine),
        )
        return cur.lastrowid


def save_simulation(r: dict) -> int:
    root_found = int(any(st.get("node") == r["root_node"] and st["status"] != "ok" for st in r["steps"]))
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO simulations (created_at, business, fault, root_found, tool_calls, engine, agent_seconds, result_json)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), r["business"], r["fault_label"], root_found,
             len(r["steps"]), r["engine"], r["agent_seconds"], json.dumps(r)),
        )
        return cur.lastrowid


def list_simulations(limit: int = 15) -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT id, created_at, business, fault, root_found, tool_calls, engine FROM simulations ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def sim_stats() -> dict:
    with _conn() as c:
        row = c.execute("SELECT COUNT(*) n, COALESCE(SUM(root_found),0) found, COALESCE(AVG(tool_calls),0) avg_calls FROM simulations").fetchone()
    return {"runs": row["n"], "root_found": row["found"], "avg_tool_calls": round(row["avg_calls"], 1)}
