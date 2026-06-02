"""Data models for cron-manager."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from datetime import datetime


class JobExecutionResult:
    """Result of a single job execution."""

    def __init__(
        self,
        job_name: str,
        success: bool,
        error: Optional[str] = None,
        exit_code: Optional[int] = None,
        output: Optional[str] = None,
        duration_ms: Optional[float] = None,
    ) -> None:
        self.job_name = job_name
        self.success = success
        self.error = error
        self.exit_code = exit_code
        self.output = output
        self.duration_ms = duration_ms

    def __repr__(self) -> str:
        status = "SUCCESS" if self.success else "FAILURE"
        return f"<JobExecutionResult job='{self.job_name}' status={status} exit={self.exit_code}>"
