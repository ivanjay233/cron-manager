"""Core module — CronManager orchestrator."""

from __future__ import annotations

import logging
import signal
import sys
import time
from typing import Any, Dict, List, Optional

import yaml

from cron_manager.job import Job
from cron_manager.executor import JobExecutor
from cron_manager.notifier import Notifier
from cron_manager.persistence import PersistenceManager

logger = logging.getLogger(__name__)


class CronManager:
    """Central orchestrator for cron job scheduling and execution.

    Loads job configurations, manages the scheduling loop, and
    coordinates execution with notification delivery.
    """

    def __init__(self, config_path: Optional[str] = None) -> None:
        self.config_path = config_path
        self.jobs: List[Job] = []
        self.executor = JobExecutor()
        self.notifier = Notifier()
        self.persistence = PersistenceManager()
        self._running = False
        self._sleep_interval = 1  # seconds between schedule checks

    def load_config(self, path: str) -> List[Dict[str, Any]]:
        """Load job configurations from a YAML file.

        Args:
            path: Path to the YAML configuration file.

        Returns:
            List of job configuration dictionaries.

        Raises:
            FileNotFoundError: If the config file does not exist.
            yaml.YAMLError: If the YAML is malformed.
        """
        logger.info("Loading configuration from %s", path)
        with open(path) as f:
            config = yaml.safe_load(f)

        if config is None:
            return []

        jobs_config = config.get("jobs", [])
        if not isinstance(jobs_config, list):
            raise ValueError("'jobs' must be a list in the configuration file")

        logger.info("Loaded %d job definitions", len(jobs_config))
        return jobs_config

    def register_jobs(self, jobs_config: List[Dict[str, Any]]) -> None:
        """Create Job objects from configuration dicts and register them.

        Args:
            jobs_config: List of job configuration dictionaries.
        """
        for cfg in jobs_config:
            job = Job.from_config(cfg)
            self.jobs.append(job)
            self.persistence.initialize_job(job)
            logger.info("Registered job: %s (schedule: %s)", job.name, job.schedule)

    def run(self, config_path: Optional[str] = None) -> None:
        """Main scheduler loop. Loads config and runs jobs on schedule.

        Args:
            config_path: Optional override for configuration path.
        """
        path = config_path or self.config_path
        if not path:
            raise ValueError("No configuration file provided")

        jobs_config = self.load_config(path)
        self.register_jobs(jobs_config)

        self._running = True
        self._setup_signal_handlers()

        logger.info("CronManager started with %d job(s)", len(self.jobs))

        while self._running:
            self._tick()
            time.sleep(self._sleep_interval)

        self._shutdown()

    def _tick(self) -> None:
        """Check each job's schedule and run if due."""
        for job in self.jobs:
            if not job.enabled:
                continue

            if job.is_due():
                logger.debug("Job '%s' is due — executing", job.name)
                self._execute_job(job)

    def _execute_job(self, job: Job) -> None:
        """Execute a job and handle notifications on failure.

        Args:
            job: The job to execute.
        """
        try:
            result = self.executor.execute(job)
            self.persistence.record_run(job, result)

            if not result.success:
                logger.warning("Job '%s' failed: %s", job.name, result.error)
                self.notifier.send_failure_notifications(job, result)
            else:
                logger.info("Job '%s' completed successfully", job.name)

        except Exception as exc:
            logger.exception("Unexpected error executing job '%s'", job.name)
            result = JobExecutionResult(
                job_name=job.name,
                success=False,
                error=str(exc),
                exit_code=-1,
            )
            self.persistence.record_run(job, result)
            self.notifier.send_failure_notifications(job, result)

    def pause(self, job_name: str) -> bool:
        """Pause a job by name.

        Args:
            job_name: Name of the job to pause.

        Returns:
            True if job was found and paused, False otherwise.
        """
        for job in self.jobs:
            if job.name == job_name:
                job.enabled = False
                self.persistence.update_job_status(job_name, "paused")
                logger.info("Job '%s' paused", job_name)
                return True
        return False

    def resume(self, job_name: str) -> bool:
        """Resume a paused job by name.

        Args:
            job_name: Name of the job to resume.

        Returns:
            True if job was found and resumed, False otherwise.
        """
        for job in self.jobs:
            if job.name == job_name:
                job.enabled = True
                self.persistence.update_job_status(job_name, "active")
                logger.info("Job '%s' resumed", job_name)
                return True
        return False

    def trigger(self, job_name: str) -> bool:
        """Trigger a job immediately regardless of schedule.

        Args:
            job_name: Name of the job to trigger.

        Returns:
            True if the job was found and triggered, False otherwise.
        """
        for job in self.jobs:
            if job.name == job_name:
                logger.info("Triggering job '%s' immediately", job_name)
                self._execute_job(job)
                return True
        return False

    def list_jobs(self) -> List[Dict[str, Any]]:
        """Return a list of job status dictionaries.

        Returns:
            List of dicts with job name, schedule, enabled status, etc.
        """
        return [
            {
                "name": job.name,
                "schedule": job.schedule,
                "enabled": job.enabled,
                "type": "http" if job.http_config else "command",
                "last_run": self.persistence.get_last_run(job.name),
            }
            for job in self.jobs
        ]

    def _setup_signal_handlers(self) -> None:
        """Register signal handlers for graceful shutdown."""
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, signum: int, frame) -> None:
        """Handle shutdown signals gracefully."""
        logger.info("Received signal %d — shutting down", signum)
        self._running = False

    def _shutdown(self) -> None:
        """Clean up resources on shutdown."""
        logger.info("CronManager shutting down")
        self.persistence.close()
        self.executor.close()

    def get_job_by_name(self, name: str) -> Optional[Job]:
        """Find a job by its name.

        Args:
            name: Job name to look up.

        Returns:
            The Job object if found, None otherwise.
        """
        for job in self.jobs:
            if job.name == name:
                return job
        return None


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
