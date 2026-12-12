import sqlite3
from typing import Dict, List, Optional
import pandas as pd
from config import DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS procurement_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ministry TEXT NOT NULL,
                title TEXT NOT NULL,
                year TEXT NOT NULL,
                document_url TEXT UNIQUE NOT NULL,
                source_page TEXT NOT NULL,
                collected_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def save_plans(plans: List[Dict[str, str]], clear_previous: bool = True) -> int:
    init_db()
    with get_connection() as conn:
        if clear_previous:
            conn.execute("DELETE FROM procurement_plans")

        cursor = conn.executemany(
            """
            INSERT OR IGNORE INTO procurement_plans (ministry, title, year, document_url, source_page)
            VALUES (:ministry, :title, :year, :document_url, :source_page)
            """,
            plans,
        )
        conn.commit()
        return cursor.rowcount


def load_all_plans() -> pd.DataFrame:
    init_db()
    columns = ["id", "ministry", "title", "year", "document_url", "source_page", "collected_at"]

    with get_connection() as conn:
        df = pd.read_sql_query(
            """
            SELECT id, ministry, title, year, document_url, source_page, collected_at
            FROM procurement_plans
            ORDER BY
                CASE WHEN year = 'Unknown' THEN 1 ELSE 0 END ASC,
                year DESC,
                ministry ASC,
                id ASC
            """,
            conn,
        )

    if df.empty:
        return pd.DataFrame(columns=columns)
    return df


def get_last_crawl_time() -> Optional[str]:
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT MAX(collected_at) AS last_run FROM procurement_plans").fetchone()
        return row["last_run"] if row and row["last_run"] else None