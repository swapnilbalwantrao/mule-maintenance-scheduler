"""Tiny SQLite store for maintenance-window records (for display + start step).

Kept separate from APScheduler's own job table. This is only metadata so the
UI can show status and the start job can find the stop run's snapshot.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager

import config


@contextmanager
def _conn():
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _conn() as c:
        c.execute(
            """
            CREATE TABLE IF NOT EXISTS windows (
                id                TEXT PRIMARY KEY,
                environment       TEXT NOT NULL,
                api_names         TEXT NOT NULL,
                apply             INTEGER NOT NULL,
                stop_at_local     TEXT NOT NULL,
                start_at_local    TEXT NOT NULL,
                requested_by      TEXT,
                created_at        TEXT NOT NULL,
                stop_status       TEXT DEFAULT 'scheduled',
                stop_run_id       INTEGER,
                stop_run_url      TEXT,
                snapshot_name     TEXT,
                start_status      TEXT DEFAULT 'scheduled',
                start_run_id      INTEGER,
                start_run_url     TEXT,
                last_message      TEXT
            )
            """
        )


def create_window(row: dict) -> None:
    with _conn() as c:
        c.execute(
            """
            INSERT INTO windows
              (id, environment, api_names, apply, stop_at_local, start_at_local,
               requested_by, created_at)
            VALUES
              (:id, :environment, :api_names, :apply, :stop_at_local, :start_at_local,
               :requested_by, :created_at)
            """,
            row,
        )


def update_window(window_id: str, **fields) -> None:
    if not fields:
        return
    sets = ", ".join(f"{k} = :{k}" for k in fields)
    fields["id"] = window_id
    with _conn() as c:
        c.execute(f"UPDATE windows SET {sets} WHERE id = :id", fields)


def get_window(window_id: str) -> dict | None:
    with _conn() as c:
        r = c.execute("SELECT * FROM windows WHERE id = ?", (window_id,)).fetchone()
        return dict(r) if r else None


def list_windows() -> list[dict]:
    with _conn() as c:
        rows = c.execute(
            "SELECT * FROM windows ORDER BY created_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]
