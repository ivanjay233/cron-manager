"""Notifier module — handles notification delivery."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

import requests

from cron_manager.job import Job
from cron_manager.models import JobExecutionResult

logger = logging.getLogger(__name__)


class Notifier:
    """Sends notifications on job events (primarily failures).

    Supports multiple notification channels including email, Slack,
    and generic webhooks. New channels can be added by extending
    the notification handlers.
    """

    def __init__(self) -> None:
        self._session = requests.Session()

    def send_failure_notifications(
        self, job: Job, result: JobExecutionResult
    ) -> None:
        """Send notifications for a failed job execution.

        Iterates through the job's notification configuration and
        dispatches to the appropriate channel.

        Args:
            job: The job that failed.
            result: The execution result with error details.
        """
        on_failure = job.notifications.get("on_failure", [])
        if not on_failure:
            logger.debug(
                "No failure notifications configured for job '%s'", job.name
            )
            return

        for notify_config in on_failure:
            notify_type = notify_config.get("type", "").lower()
            try:
                if notify_type == "slack":
                    self._send_slack(job, result, notify_config)
                elif notify_type == "email":
                    self._send_email(job, result, notify_config)
                elif notify_type == "webhook":
                    self._send_webhook(job, result, notify_config)
                else:
                    logger.warning("Unknown notification type: %s", notify_type)
            except Exception as exc:
                logger.error(
                    "Failed to send %s notification for job '%s': %s",
                    notify_type,
                    job.name,
                    exc,
                )

    def _send_slack(
        self, job: Job, result: JobExecutionResult, config: Dict[str, Any]
    ) -> None:
        """Send a Slack notification via webhook.

        Args:
            job: The job that triggered the notification.
            result: The execution result.
            config: Notification configuration with webhook_url.
        """
        webhook_url = config.get("webhook_url")
        if not webhook_url:
            logger.warning("Slack notification missing webhook_url")
            return

        message = {
            "text": self._format_slack_message(job, result),
            "username": "Cron Manager",
            "icon_emoji": ":warning:",
        }

        response = self._session.post(
            webhook_url,
            json=message,
            timeout=10,
        )
        response.raise_for_status()
        logger.info("Slack notification sent for job '%s'", job.name)

    def _format_slack_message(self, job: Job, result: JobExecutionResult) -> str:
        """Format a Slack message for a failed job.

        Args:
            job: The failed job.
            result: The execution result.

        Returns:
            Formatted Slack message string.
        """
        return (
            f"*Job Failed:* `{job.name}`\n"
            f"*Schedule:* `{job.schedule}`\n"
            f"*Error:* {result.error or 'Unknown error'}\n"
            f"*Exit Code:* {result.exit_code}"
        )

    def _send_email(
        self, job: Job, result: JobExecutionResult, config: Dict[str, Any]
    ) -> None:
        """Send an email notification.

        This is a simplified implementation that logs the email
        content. A production implementation would use SMTP.

        Args:
            job: The failed job.
            result: The execution result.
            config: Notification configuration with recipient details.
        """
        to = config.get("to", "")
        subject = config.get("subject", f"Cron Job Failed: {job.name}")

        body = (
            f"Job: {job.name}\n"
            f"Schedule: {job.schedule}\n"
            f"Error: {result.error or 'Unknown error'}\n"
            f"Exit Code: {result.exit_code}\n"
        )
        if result.output:
            body += f"\nOutput:\n{result.output}"

        logger.info(
            "Email notification would be sent to %s with subject '%s'",
            to,
            subject,
        )
        logger.debug("Email body:\n%s", body)

    def _send_webhook(
        self, job: Job, result: JobExecutionResult, config: Dict[str, Any]
    ) -> None:
        """Send a generic webhook notification.

        Args:
            job: The failed job.
            result: The execution result.
            config: Notification configuration with webhook URL and format.
        """
        url = config.get("url")
        if not url:
            logger.warning("Webhook notification missing url")
            return

        payload = {
            "event": "job_failed",
            "job_name": job.name,
            "schedule": job.schedule,
            "error": result.error,
            "exit_code": result.exit_code,
            "timestamp": __import__("datetime").datetime.now().isoformat(),
        }

        headers = {"Content-Type": "application/json"}
        if "headers" in config:
            headers.update(config["headers"])

        response = self._session.post(url, json=payload, headers=headers, timeout=10)
        response.raise_for_status()
        logger.info("Webhook notification sent for job '%s'", job.name)

    def close(self) -> None:
        """Clean up HTTP session resources."""
        self._session.close()
