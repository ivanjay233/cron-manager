"""Executor module — handles job execution."""

from __future__ import annotations

import logging
import subprocess
import time
from typing import Any, Dict, Optional

import requests

from cron_manager.job import Job
from cron_manager.models import JobExecutionResult

logger = logging.getLogger(__name__)


class JobExecutor:
    """Executes jobs by running shell commands or making HTTP requests."""

    def __init__(self) -> None:
        self._session = requests.Session()

    def execute(self, job: Job) -> JobExecutionResult:
        """Execute a job and return the result.

        Determines the execution type based on the job configuration.
        HTTP jobs use requests; command jobs use subprocess.

        Args:
            job: The job to execute.

        Returns:
            A JobExecutionResult with execution outcome.
        """
        start_time = time.time()

        if job.http_config:
            result = self._execute_http(job)
        else:
            result = self._execute_command(job)

        result.duration_ms = (time.time() - start_time) * 1000
        job.mark_run()

        return result

    def _execute_command(self, job: Job) -> JobExecutionResult:
        """Execute a shell command job.

        Args:
            job: The job with a command to run.

        Returns:
            Result of the command execution.
        """
        if not job.command:
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error="No command specified",
                exit_code=-1,
            )

        try:
            logger.debug("Running command for job '%s': %s", job.name, job.command)
            completed = subprocess.run(
                job.command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=3600,
            )

            output_lines = []
            if completed.stdout:
                output_lines.append(completed.stdout)
            if completed.stderr:
                output_lines.append(completed.stderr)

            output = "\n".join(output_lines)
            success = completed.returncode == 0

            if not success:
                logger.warning(
                    "Command for job '%s' exited with code %d",
                    job.name,
                    completed.returncode,
                )

            return JobExecutionResult(
                job_name=job.name,
                success=success,
                error=completed.stderr if not success else None,
                exit_code=completed.returncode,
                output=output,
            )

        except subprocess.TimeoutExpired:
            logger.error("Command for job '%s' timed out", job.name)
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error="Command timed out",
                exit_code=-1,
            )
        except FileNotFoundError as exc:
            logger.error("Command not found for job '%s': %s", job.name, exc)
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error=f"Command not found: {exc}",
                exit_code=-1,
            )
        except Exception as exc:
            logger.exception("Unexpected error running command for job '%s'", job.name)
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error=str(exc),
                exit_code=-1,
            )

    def _execute_http(self, job: Job) -> JobExecutionResult:
        """Execute an HTTP request job.

        Args:
            job: The job with HTTP configuration.

        Returns:
            Result of the HTTP request.
        """
        try:
            url = job.http_config.get("url", "")
            method = job.http_config.get("method", "GET").upper()
            headers = job.http_config.get("headers", {})
            body = job.http_config.get("body")
            timeout = job.http_config.get("timeout", 30)

            logger.debug(
                "Making %s request for job '%s' to %s", method, job.name, url
            )

            response = self._session.request(
                method=method,
                url=url,
                headers=headers,
                json=body if isinstance(body, dict) else None,
                data=body if not isinstance(body, dict) else None,
                timeout=timeout,
            )

            success = 200 <= response.status_code < 300

            if not success:
                logger.warning(
                    "HTTP job '%s' returned status %d",
                    job.name,
                    response.status_code,
                )

            return JobExecutionResult(
                job_name=job.name,
                success=success,
                error=f"HTTP {response.status_code}" if not success else None,
                exit_code=response.status_code,
                output=response.text[:2000],
            )

        except requests.ConnectionError as exc:
            logger.error("Connection error for job '%s': %s", job.name, exc)
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error=f"Connection error: {exc}",
                exit_code=-1,
            )
        except requests.Timeout:
            logger.error("HTTP request for job '%s' timed out", job.name)
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error="HTTP request timed out",
                exit_code=-1,
            )
        except Exception as exc:
            logger.exception("Unexpected HTTP error for job '%s'", job.name)
            return JobExecutionResult(
                job_name=job.name,
                success=False,
                error=str(exc),
                exit_code=-1,
            )

    def close(self) -> None:
        """Clean up resources."""
        self._session.close()
