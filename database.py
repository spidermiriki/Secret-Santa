"""Stockage des groupes Secret Santa du site web.

En local, les données sont dans un fichier SQLite. En ligne (Vercel), le disque
n'est pas conservé : on utilise alors PostgreSQL (Neon) via `DATABASE_URL`.
Les requêtes sont écrites une seule fois, avec des `?`, et adaptées à PostgreSQL.
"""

import secrets
import sqlite3
from datetime import datetime

SQLITE_SCHEMA = """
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
    wishlist    TEXT NOT NULL DEFAULT '',
    wishlist_token TEXT UNIQUE,
    UNIQUE (group_id, email)
);
"""

# Colonnes ajoutées après la première mise en ligne : on les crée si une base
# existante ne les a pas encore.
MIGRATIONS = {
    "wishlist": "TEXT NOT NULL DEFAULT ''",
    "wishlist_token": "TEXT",
}

POSTGRES_SCHEMA = SQLITE_SCHEMA.replace("INTEGER PRIMARY KEY", "SERIAL PRIMARY KEY")

try:
    import psycopg
    from psycopg.rows import dict_row

    IntegrityError = (sqlite3.IntegrityError, psycopg.IntegrityError)
except ImportError:  # psycopg n'est utile qu'avec PostgreSQL
    psycopg = None
    IntegrityError = (sqlite3.IntegrityError,)


class Database:
    """Petite enveloppe commune à SQLite et PostgreSQL."""

    def __init__(self, target):
        self.is_postgres = target.startswith(("postgres://", "postgresql://"))
        if self.is_postgres:
            if psycopg is None:
                raise RuntimeError("PostgreSQL demande le paquet psycopg (pip install -r requirements.txt).")
            self.conn = psycopg.connect(target, row_factory=dict_row)
        else:
            self.conn = sqlite3.connect(target)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")

    def execute(self, sql, params=()):
        if self.is_postgres:
            sql = sql.replace("?", "%s")
        return self.conn.execute(sql, params)

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def connect(target):
    return Database(target)


def init_db(db):
    schema = POSTGRES_SCHEMA if db.is_postgres else SQLITE_SCHEMA
    for statement in schema.split(";"):
        if statement.strip():
            db.execute(statement)

    if db.is_postgres:
        existing = {
            row["column_name"]
            for row in db.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'participants'"
            ).fetchall()
        }
    else:
        existing = {row["name"] for row in db.execute("PRAGMA table_info(participants)").fetchall()}
    for column, definition in MIGRATIONS.items():
        if column not in existing:
            db.execute(f"ALTER TABLE participants ADD COLUMN {column} {definition}")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS participants_wishlist_token ON participants (wishlist_token)"
    )
    db.commit()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def create_group(db, title, budget="", date="", message=""):
    row = db.execute(
        "INSERT INTO groups (invite_token, admin_token, title, budget, date, message, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
        (secrets.token_urlsafe(9), secrets.token_urlsafe(24), title, budget, date, message, _now()),
    ).fetchone()
    db.commit()
    return get_group(db, row["id"])


def get_group(db, group_id):
    return db.execute("SELECT * FROM groups WHERE id = ?", (group_id,)).fetchone()


def group_by_token(db, column, token):
    assert column in ("invite_token", "admin_token")
    return db.execute(f"SELECT * FROM groups WHERE {column} = ?", (token,)).fetchone()


def participants(db, group_id):
    return db.execute(
        "SELECT * FROM participants WHERE group_id = ? ORDER BY id", (group_id,)
    ).fetchall()


def get_participant(db, group_id, participant_id):
    return db.execute(
        "SELECT * FROM participants WHERE group_id = ? AND id = ?", (group_id, participant_id)
    ).fetchone()


def add_participant(db, group_id, name, email, wishlist=""):
    db.execute(
        "INSERT INTO participants (group_id, name, email, wishlist, wishlist_token) VALUES (?, ?, ?, ?, ?)",
        (group_id, name.strip(), email.strip().lower(), wishlist.strip(), secrets.token_urlsafe(18)),
    )
    db.commit()


def ensure_wishlist_tokens(db, group_id):
    """Donne un lien de wishlist aux participants créés avant l'arrivée des wishlists."""
    rows = db.execute(
        "SELECT id FROM participants WHERE group_id = ? AND wishlist_token IS NULL", (group_id,)
    ).fetchall()
    for row in rows:
        db.execute(
            "UPDATE participants SET wishlist_token = ? WHERE id = ?",
            (secrets.token_urlsafe(18), row["id"]),
        )
    if rows:
        db.commit()


def participant_by_wishlist_token(db, token):
    return db.execute("SELECT * FROM participants WHERE wishlist_token = ?", (token,)).fetchone()


def giver_of(db, group_id, participant_id):
    """Le participant qui a pioché `participant_id`, ou None."""
    return db.execute(
        "SELECT * FROM participants WHERE group_id = ? AND receiver_id = ?", (group_id, participant_id)
    ).fetchone()


def update_wishlist(db, participant_id, wishlist):
    db.execute(
        "UPDATE participants SET wishlist = ? WHERE id = ?", (wishlist.strip(), participant_id)
    )
    db.commit()


def update_email(db, group_id, participant_id, email):
    db.execute(
        "UPDATE participants SET email = ? WHERE group_id = ? AND id = ?",
        (email.strip().lower(), group_id, participant_id),
    )
    db.commit()


def remove_participant(db, group_id, participant_id):
    db.execute(
        "DELETE FROM participants WHERE group_id = ? AND id = ?", (group_id, participant_id)
    )
    db.commit()


def set_registrations(db, group_id, is_open):
    db.execute(
        "UPDATE groups SET registrations_open = ? WHERE id = ?", (int(is_open), group_id)
    )
    db.commit()


def save_draw(db, group_id, pairs):
    """Enregistre le tirage : `pairs` est une liste de (id du donneur, id du receveur)."""
    for giver, receiver in pairs:
        db.execute(
            "UPDATE participants SET receiver_id = ? WHERE group_id = ? AND id = ?",
            (receiver, group_id, giver),
        )
    db.execute(
        "UPDATE groups SET drawn_at = ?, registrations_open = 0 WHERE id = ?", (_now(), group_id)
    )
    db.commit()
