"""Persistence module — job run history and state storage."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from cron_manager.job import Job
from cron_manager.models import JobExecutionResult

logger = logging.getLogger(__name__)


class PersistenceManager:
    """Manages persistent storage of job state and run history.

    Uses SQLite for lightweight, file-based persistence. Each job's
    run history, status, and configuration are stored in a local
    database.
    """

    def __init__(self, db_path: Optional[str] = None) -> None:
        self._local = threading.local()
        if db_path:
            self._db_path = Path(db_path)
        else:
            self._db_path = Path.home() / ".cron-manager" / "cron_manager.db"
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @property
    def _conn(self) -> sqlite3.Connection:
        """Get a thread-local database connection."""
        if not hasattr(self._local, "conn") or self._local.conn is None:
            self._local.conn = sqlite3.connect(str(self._db_path))
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA foreign_keys=ON")
        return self._local.conn

    def _init_db(self) -> None:
        """Create database tables if they don't exist."""
        conn = self._conn
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                name TEXT PRIMARY KEY,
                schedule TEXT NOT NULL,
                job_config TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS job_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_name TEXT NOT NULL,
                success INTEGER NOT NULL,
                error TEXT,
                exit_code INTEGER,
                output TEXT,
                duration_ms REAL,
                started_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (job_name) REFERENCES jobs(name)
            );

            CREATE INDEX IF NOT EXISTS idx_job_runs_job_name
                ON job_runs(job_name);
            CREATE INDEX IF NOT EXISTS idx_job_runs_started_at
                ON job_runs(started_at);
        """)
        conn.commit()

    def initialize_job(self, job: Job) -> None:
        """Register a job in the database.

        Args:
            job: The job to register.
        """
        conn = self._conn
        conn.execute(
            """
            INSERT OR REPLACE INTO jobs (name, schedule, job_config, status, updated_at)
            VALUES (?, ?, ?, 'active', datetime('now'))
            """,
            (job.name, job.schedule, json.dumps(job.to_dict())),
        )
        conn.commit()

    def record_run(self, job: Job, result: JobExecutionResult) -> None:
        """Record a job execution in the run history.

        Args:
            job: The job that was executed.
            result: The execution result.
        """
        conn = self._conn
        conn.execute(
            """
            INSERT INTO job_runs (job_name, success, error, exit_code, output, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                result.job_name,
                1 if result.success else 0,
                result.error,
                result.exit_code,
                result.output,
                result.duration_ms,
            ),
        )
        conn.commit()

    def update_job_status(self, job_name: str, status: str) -> None:
        """Update the status of a job.

        Args:
            job_name: Name of the job to update.
            status: New status value ('active', 'paused', 'disabled').
        """
        conn = self._conn
        conn.execute(
            """
            UPDATE jobs SET status = ?, updated_at = datetime('now')
            WHERE name = ?
            """,
            (status, job_name),
        )
        conn.commit()

    def get_last_run(self, job_name: str) -> Optional[str]:
        """Get the timestamp of the last run for a job.

        Args:
            job_name: Name of the job.

        Returns:
            ISO format timestamp string or None if no runs exist.
        """
        conn = self._conn
        cursor = conn.execute(
            """
            SELECT started_at FROM job_runs
            WHERE job_name = ?
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (job_name,),
        )
        row = cursor.fetchone()
        return row["started_at"] if row else None

    def get_run_history(
        self,
        job_name: str,
        limit: int = 50,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Get run history for a job.

        Args:
            job_name: Name of the job.
            limit: Maximum number of runs to return.
            offset: Number of runs to skip.

        Returns:
            List of run result dictionaries.
        """
        conn = self._conn
        cursor = conn.execute(
            """
            SELECT * FROM job_runs
            WHERE job_name = ?
            ORDER BY started_at DESC
            LIMIT ? OFFSET ?
            """,
            (job_name, limit, offset),
        )
        return [dict(row) for row in cursor.fetchall()]

    def get_all_job_statuses(self) -> List[Dict[str, Any]]:
        """Get status information for all registered jobs.

        Returns:
            List of dictionaries with job status info.
        """
        conn = self._conn
        cursor = conn.execute(
            """
            SELECT j.name, j.schedule, j.status, j.created_at, j.updated_at,
                   (SELECT started_at FROM job_runs
                    WHERE job_name = j.name
                    ORDER BY started_at DESC LIMIT 1) as last_run,
                   (SELECT success FROM job_runs
                    WHERE job_name = j.name
                    ORDER BY started_at DESC LIMIT 1) as last_success
            FROM jobs j
            ORDER BY j.name
            """
        )
        return [dict(row) for row in cursor.fetchall()]

    def cleanup_old_runs(self, keep_days: int = 30) -> int:
        """Remove run history older than the specified number of days.

        Args:
            keep_days: Number of days of history to retain.

        Returns:
            Number of deleted records.
        """
        conn = self._conn
        cursor = conn.execute(
            """
            DELETE FROM job_runs
            WHERE started_at < datetime('now', ?)
            """,
            (f"-{keep_days} days",),
        )
        conn.commit()
        deleted = cursor.rowcount
        if deleted:
            logger.info("Cleaned up %d old run records", deleted)
        return deleted

    def close(self) -> None:
        """Close the database connection."""
        if hasattr(self._local, "conn") and self._local.conn is not None:
            self._local.conn.close()
            self._local.conn = None
