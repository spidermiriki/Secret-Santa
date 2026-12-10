"""Stockage SQLite des groupes Secret Santa du site web."""

import secrets
import sqlite3
from datetime import datetime

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    id                 INTEGER PRIMARY KEY,
    invite_token       TEXT NOT NULL UNIQUE,
    admin_token        TEXT NOT NULL UNIQUE,
    title              TEXT NOT NULL,
    budget             TEXT NOT NULL DEFAULT '',
    date               TEXT NOT NULL DEFAULT '',
    message            TEXT NOT NULL DEFAULT '',
    registrations_open INTEGER NOT NULL DEFAULT 1,
    drawn_at           TEXT,
    created_at         TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS participants (
    id          INTEGER PRIMARY KEY,
    group_id    INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    email       TEXT NOT NULL,
    receiver_id INTEGER REFERENCES participants(id) ON DELETE SET NULL,
    UNIQUE (group_id, email)
);
"""


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn):
    conn.executescript(SCHEMA)
    conn.commit()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def create_group(conn, title, budget="", date="", message=""):
    cur = conn.execute(
        "INSERT INTO groups (invite_token, admin_token, title, budget, date, message, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (secrets.token_urlsafe(9), secrets.token_urlsafe(24), title, budget, date, message, _now()),
    )
    conn.commit()
    return get_group(conn, cur.lastrowid)


def get_group(conn, group_id):
    return conn.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()


def group_by_token(conn, column, token):
    assert column in ("invite_token", "admin_token")
    return conn.execute(f"SELECT * FROM groups WHERE {column} = ?", (token,)).fetchone()


def participants(conn, group_id):
    return conn.execute(
        "SELECT * FROM participants WHERE group_id = ? ORDER BY id", (group_id,)
    ).fetchall()


def get_participant(conn, group_id, participant_id):
    return conn.execute(
        "SELECT * FROM participants WHERE group_id = ? AND id = ?", (group_id, participant_id)
    ).fetchone()


def add_participant(conn, group_id, name, email):
    conn.execute(
        "INSERT INTO participants (group_id, name, email) VALUES (?, ?, ?)",
        (group_id, name.strip(), email.strip().lower()),
    )
    conn.commit()


def update_email(conn, group_id, participant_id, email):
    conn.execute(
        "UPDATE participants SET email = ? WHERE group_id = ? AND id = ?",
        (email.strip().lower(), group_id, participant_id),
    )
    conn.commit()


def remove_participant(conn, group_id, participant_id):
    conn.execute(
        "DELETE FROM participants WHERE group_id = ? AND id = ?", (group_id, participant_id)
    )
    conn.commit()


def set_registrations(conn, group_id, is_open):
    conn.execute(
        "UPDATE groups SET registrations_open = ? WHERE id = ?", (int(is_open), group_id)
    )
    conn.commit()


def save_draw(conn, group_id, pairs):
    """Enregistre le tirage : `pairs` est une liste de (id du donneur, id du receveur)."""
    conn.executemany(
        "UPDATE participants SET receiver_id = ? WHERE group_id = ? AND id = ?",
        [(receiver, group_id, giver) for giver, receiver in pairs],
    )
    conn.execute(
        "UPDATE groups SET drawn_at = ?, registrations_open = 0 WHERE id = ?", (_now(), group_id)
    )
    conn.commit()
