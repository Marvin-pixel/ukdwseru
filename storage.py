"""
storage.py - Penyimpanan data Anies (SQLite): akun dan watchlist

Hanya mengurus baca/tulis database. Validasi dan hashing password
ada di auth.py, logika watchlist ada di watchlist.py.
"""

import sqlite3
from datetime import datetime

DB_PATH = "anies_users.db"


def _get_conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    """Membuat tabel users dan watchlist jika belum ada."""
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                username      TEXT NOT NULL UNIQUE,
                email         TEXT NOT NULL UNIQUE,
                password_hash BLOB NOT NULL,
                salt          BLOB NOT NULL,
                created_at    TEXT NOT NULL
            )
            """
        )
        # Watchlist: satu baris = satu anime milik satu user.
        # `data` menyimpan salinan dictionary anime (JSON) dari MyAnimeList API
        # supaya watchlist bisa ditampilkan tanpa memanggil API lagi.
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS watchlist (
                user_id   INTEGER NOT NULL,
                anime_id  INTEGER NOT NULL,
                status    TEXT NOT NULL,
                data      TEXT NOT NULL,
                added_at  TEXT NOT NULL,
                PRIMARY KEY (user_id, anime_id)
            )
            """
        )


def create_user(username: str, email: str, password_hash: bytes, salt: bytes) -> bool:
    """Simpan akun baru. Mengembalikan False jika username/email sudah ada."""
    try:
        with _get_conn() as conn:
            conn.execute(
                "INSERT INTO users (username, email, password_hash, salt, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (username, email, password_hash, salt, datetime.now().isoformat()),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def get_user(identity: str):
    """Cari akun berdasarkan username atau email. Mengembalikan dict atau None."""
    with _get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, password_hash, salt FROM users "
            "WHERE username = ? OR email = ?",
            (identity.strip(), identity.strip().lower()),
        ).fetchone()

    if row is None:
        return None
    return {
        "id": row[0],
        "username": row[1],
        "email": row[2],
        "password_hash": row[3],
        "salt": row[4],
    }


def count_users() -> int:
    with _get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


# ---------------------------------------------------------------- Watchlist
def add_watch(user_id: int, anime_id: int, status: str, data: str) -> bool:
    """Tambah anime ke watchlist. False jika sudah ada."""
    try:
        with _get_conn() as conn:
            conn.execute(
                "INSERT INTO watchlist (user_id, anime_id, status, data, added_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, anime_id, status, data, datetime.now().isoformat(timespec="seconds")),
            )
        return True
    except sqlite3.IntegrityError:
        return False


def remove_watch(user_id: int, anime_id: int) -> None:
    with _get_conn() as conn:
        conn.execute(
            "DELETE FROM watchlist WHERE user_id = ? AND anime_id = ?", (user_id, anime_id)
        )


def set_watch_status(user_id: int, anime_id: int, status: str) -> None:
    with _get_conn() as conn:
        conn.execute(
            "UPDATE watchlist SET status = ? WHERE user_id = ? AND anime_id = ?",
            (status, user_id, anime_id),
        )


def get_watch_rows(user_id: int) -> list[dict]:
    """Seluruh watchlist milik user, urut dari yang pertama ditambahkan."""
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT anime_id, status, data, added_at FROM watchlist "
            "WHERE user_id = ? ORDER BY added_at, rowid",
            (user_id,),
        ).fetchall()
    return [{"anime_id": r[0], "status": r[1], "data": r[2], "added_at": r[3]} for r in rows]