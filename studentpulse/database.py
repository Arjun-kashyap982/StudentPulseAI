import re
from datetime import date, datetime
from pathlib import Path


def _normalize_row(row):
    if row is None:
        return None
    return {
        key: value.isoformat(sep=" ") if isinstance(value, datetime) else (
            value.isoformat() if isinstance(value, date) else value
        )
        for key, value in row.items()
    }


class PostgreSQLCursor:
    def __init__(self, cursor):
        self._cursor = cursor
        self.lastrowid = None

    def fetchone(self):
        return _normalize_row(self._cursor.fetchone())

    def fetchall(self):
        return [_normalize_row(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())

    @property
    def rowcount(self):
        return self._cursor.rowcount


class PostgreSQLConnection:
    def __init__(self, database_url):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL support is not installed. Install requirements.txt dependencies."
            ) from exc

        connection_kwargs = {
            "row_factory": dict_row,
            "connect_timeout": 10,
            "application_name": "studentpulse",
        }
        if "sslmode=" not in database_url:
            connection_kwargs["sslmode"] = "require"
        self._connection = psycopg.connect(database_url, **connection_kwargs)
        self.backend = "postgresql"

    def _rewrite(self, query):
        query = re.sub(r"\s+COLLATE\s+NOCASE\b", "", query, flags=re.IGNORECASE)
        query = re.sub(
            r"\bdate\(([^()]+)\)",
            r"CAST(\1 AS DATE)",
            query,
            flags=re.IGNORECASE,
        )
        ignore_insert = bool(re.search(
            r"\bINSERT\s+OR\s+IGNORE\s+INTO\b",
            query,
            flags=re.IGNORECASE,
        ))
        query = re.sub(
            r"\bINSERT\s+OR\s+IGNORE\s+INTO\b",
            "INSERT INTO",
            query,
            flags=re.IGNORECASE,
        )
        if ignore_insert and "ON CONFLICT" not in query.upper():
            query = query.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
        query = re.sub(r"\?", "%s", query)
        query = re.sub(
            r"\bCURRENT_TIMESTAMP\b(?!\s*::text)",
            "CURRENT_TIMESTAMP::text",
            query,
            flags=re.IGNORECASE,
        )
        query = re.sub(
            r"(CAST\([^)]*\s+AS\s+DATE\))\s*(=|<>|>=|<=|>|<)\s*%s",
            r"\1 \2 %s::date",
            query,
            flags=re.IGNORECASE,
        )
        query = re.sub(
            r"(CAST\([^)]*\s+AS\s+DATE\)\s+BETWEEN\s+)%s(\s+AND\s+)%s",
            r"\1%s::date\2%s::date",
            query,
            flags=re.IGNORECASE,
        )
        return query

    def execute(self, query, parameters=()):
        rewritten = self._rewrite(query)
        needs_returning = bool(
            re.search(r"\bINSERT\s+INTO\b", rewritten, flags=re.IGNORECASE)
            and "RETURNING" not in rewritten.upper()
        )
        if needs_returning:
            table_match = re.search(
                r"\bINSERT\s+INTO\s+([A-Za-z_][A-Za-z0-9_]*)",
                rewritten,
                flags=re.IGNORECASE,
            )
            if table_match and table_match.group(1).lower() in {
                "users",
                "skills",
                "skill_history",
                "projects",
                "certifications",
                "assessments",
                "tasks",
                "activities",
                "ai_messages",
                "faculty_feedback",
                "mock_interviews",
                "ai_usage_logs",
                "resumes",
                "github_connections",
                "learning_progress",
                "job_applications",
            }:
                rewritten = rewritten.rstrip() + " RETURNING id"

        cursor = self._connection.cursor()
        cursor.execute(rewritten, parameters)
        proxy = PostgreSQLCursor(cursor)
        if "RETURNING ID" in rewritten.upper():
            row = _normalize_row(cursor.fetchone())
            proxy.lastrowid = row["id"] if row and "id" in row else None
        return proxy

    def executemany(self, query, parameter_sets):
        rewritten = self._rewrite(query)
        cursor = self._connection.cursor()
        cursor.executemany(rewritten, parameter_sets)
        return PostgreSQLCursor(cursor)

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        self._connection.close()


def open_database(database, timeout=5):
    if isinstance(database, str) and (
        database.startswith("postgresql://") or database.startswith("postgres://")
    ):
        return PostgreSQLConnection(database)

    import sqlite3

    Path(database).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=timeout)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection
