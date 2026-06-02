"""Job module — defines the Job data model."""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from croniter import croniter

logger = logging.getLogger(__name__)


class Job:
    """Represents a single scheduled job.

    Supports both shell command jobs and HTTP request jobs, each
    with optional notification configurations.
    """

    def __init__(
        self,
        name: str,
        schedule: str,
        command: Optional[str] = None,
        http_config: Optional[Dict[str, Any]] = None,
        notifications: Optional[Dict[str, Any]] = None,
        enabled: bool = True,
        timezone: Optional[str] = None,
        retry_count: int = 0,
        retry_delay: int = 60,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.name = name
        self.schedule = schedule
        self.command = command
        self.http_config = http_config or {}
        self.notifications = notifications or {}
        self.enabled = enabled
        self.timezone = timezone
        self.retry_count = retry_count
        self.retry_delay = retry_delay
        self.metadata = metadata or {}
        self._last_run: Optional[datetime] = None

        self._validate()

    def _validate(self) -> None:
        """Validate job configuration.

        Raises:
            ValueError: If the job configuration is invalid.
        """
        if not self.name or not isinstance(self.name, str):
            raise ValueError("Job name must be a non-empty string")

        if not self.command and not self.http_config:
            raise ValueError(
                f"Job '{self.name}' must specify either 'command' or 'http'"
            )

        # Validate cron expression using croniter
        try:
            croniter(self.schedule)
        except (KeyError, ValueError) as exc:
            raise ValueError(
                f"Invalid cron expression '{self.schedule}' for job '{self.name}': {exc}"
            ) from exc

    @classmethod
    def from_config(cls, config: Dict[str, Any]) -> Job:
        """Create a Job instance from a configuration dictionary.

        Args:
            config: Configuration dictionary with job settings.

        Returns:
            A new Job instance.
        """
        return cls(
            name=config.get("name", ""),
            schedule=config.get("schedule", "*/5 * * * *"),
            command=config.get("command"),
            http_config=config.get("http"),
            notifications=config.get("notifications", {}),
            enabled=config.get("enabled", True),
            timezone=config.get("timezone"),
            retry_count=config.get("retry_count", 0),
            retry_delay=config.get("retry_delay", 60),
            metadata=config.get("metadata", {}),
        )

    def is_due(self) -> bool:
        """Check if the job is due to run based on its schedule.

        Uses croniter to check whether the current time matches
        the job's cron expression.

        Returns:
            True if the job is due, False otherwise.
        """
        now = datetime.now()
        if self._last_run is None:
            # If never run, schedule the first run
            cron = croniter(self.schedule, now)
            next_run = cron.get_next(datetime)
            return now >= next_run

        cron = croniter(self.schedule, self._last_run)
        next_run = cron.get_next(datetime)
        return now >= next_run

    def get_next_run(self) -> Optional[datetime]:
        """Calculate the next scheduled run time.

        Returns:
            Datetime of the next run, or None if the schedule is invalid.
        """
        try:
            cron = croniter(self.schedule)
            return cron.get_next(datetime)
        except (KeyError, ValueError):
            return None

    def mark_run(self) -> None:
        """Record that the job has been executed."""
        self._last_run = datetime.now()

    def to_dict(self) -> Dict[str, Any]:
        """Serialize job to a dictionary.

        Returns:
            Dictionary representation of the job.
        """
        return {
            "name": self.name,
            "schedule": self.schedule,
            "command": self.command,
            "http_config": self.http_config,
            "enabled": self.enabled,
            "timezone": self.timezone,
            "retry_count": self.retry_count,
            "retry_delay": self.retry_delay,
            "metadata": self.metadata,
            "last_run": self._last_run.isoformat() if self._last_run else None,
        }

    def __repr__(self) -> str:
        return f"Job(name='{self.name}', schedule='{self.schedule}', enabled={self.enabled})"
