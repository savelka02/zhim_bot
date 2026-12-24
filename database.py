# -*- coding: utf-8 -*-
"""
База данных SQLite.
Хранит пользователей, их расчёты и настройки (тексты, ссылки, реквизиты).
"""

import sqlite3
import os
import json
from datetime import datetime

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "bot.db"))


def get_conn():
    """Подключение к базе."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Создаёт таблицы, если их нет."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            registered_at TEXT,
            subscribed INTEGER DEFAULT 1
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS calculations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            weight REAL,
            reps INTEGER,
            result_avg REAL,
            formulas_json TEXT,
            created_at TEXT
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)
    conn.commit()
    conn.close()


def add_user(user_id, username, first_name):
    """Добавляет пользователя или обновляет данные. Ставит subscribed=1."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    if row is None:
        cur.execute(
            "INSERT INTO users (user_id, username, first_name, registered_at, subscribed) "
            "VALUES (?, ?, ?, ?, 1)",
            (user_id, username or "", first_name or "", datetime.now().isoformat())
        )
    else:
        cur.execute(
            "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
            (username or "", first_name or "", user_id)
        )
    conn.commit()
    conn.close()


def get_all_users():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT * FROM users ORDER BY registered_at DESC")
    rows = cur.fetchall()
    conn.close()
    return rows


def get_subscribed_users():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT user_id FROM users WHERE subscribed = 1")
    rows = cur.fetchall()
    conn.close()
    return [r["user_id"] for r in rows]


def set_subscribed(user_id, value):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("UPDATE users SET subscribed = ? WHERE user_id = ?",
                (1 if value else 0, user_id))
    conn.commit()
    conn.close()


def save_calculation(user_id, weight, reps, result_avg, formulas):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO calculations (user_id, weight, reps, result_avg, formulas_json, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, weight, reps, result_avg,
         json.dumps(formulas, ensure_ascii=False),
         datetime.now().isoformat())
    )
    conn.commit()
    conn.close()


def get_recent_calculations(limit=50):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "SELECT c.*, u.username, u.first_name FROM calculations c "
        "LEFT JOIN users u ON c.user_id = u.user_id "
        "ORDER BY c.id DESC LIMIT ?",
        (limit,)
    )
    rows = cur.fetchall()
    conn.close()
    return rows


def get_setting(key):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cur.fetchone()
    conn.close()
    return row["value"] if row else None


def set_setting(key, value):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value))
    )
    conn.commit()
    conn.close()
