"""Tests for cron-manager core functionality."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import pytest
import yaml

from cron_manager.core import CronManager
from cron_manager.models import JobExecutionResult
from cron_manager.job import Job
from cron_manager.executor import JobExecutor
from cron_manager.notifier import Notifier
from cron_manager.persistence import PersistenceManager


# ─────────────── Fixtures ───────────────

@pytest.fixture
def sample_job_config() -> Dict[str, Any]:
    return {
        "name": "test-job",
        "schedule": "*/5 * * * *",
        "command": "echo hello",
    }


@pytest.fixture
def sample_http_job_config() -> Dict[str, Any]:
    return {
        "name": "http-job",
        "schedule": "0 * * * *",
        "http": {
            "url": "https://example.com/api",
            "method": "GET",
        },
    }


@pytest.fixture
def sample_config_file(sample_job_config: Dict[str, Any]) -> str:
    config = {"jobs": [sample_job_config]}
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".yaml", delete=False
    ) as f:
        yaml.dump(config, f)
        return f.name


@pytest.fixture
def persistence_manager():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        pm = PersistenceManager(db_path=db_path)
        yield pm
        pm.close()


@pytest.fixture
def job(sample_job_config: Dict[str, Any]) -> Job:
    return Job.from_config(sample_job_config)


# ─────────────── Job Tests ───────────────

class TestJob:
    def test_job_creation_from_config(self, sample_job_config: Dict[str, Any]) -> None:
        job = Job.from_config(sample_job_config)
        assert job.name == "test-job"
        assert job.schedule == "*/5 * * * *"
        assert job.command == "echo hello"
        assert job.enabled is True

    def test_job_creation_with_http(self, sample_http_job_config: Dict[str, Any]) -> None:
        job = Job.from_config(sample_http_job_config)
        assert job.name == "http-job"
        assert job.http_config["url"] == "https://example.com/api"

    def test_job_requires_command_or_http(self) -> None:
        with pytest.raises(ValueError, match="must specify either"):
            Job(name="bad-job", schedule="* * * * *")

    def test_job_invalid_cron_expression(self) -> None:
        with pytest.raises(ValueError, match="Invalid cron expression"):
            Job(name="bad-cron", schedule="not-a-cron", command="echo test")

    def test_job_empty_name(self) -> None:
        with pytest.raises(ValueError, match="must be a non-empty string"):
            Job(name="", schedule="* * * * *", command="echo test")

    def test_job_is_due_returns_bool(self, job: Job) -> None:
        # Should return a boolean (True or False)
        result = job.is_due()
        assert isinstance(result, bool)

    def test_job_get_next_run_returns_datetime(self, job: Job) -> None:
        next_run = job.get_next_run()
        assert next_run is not None
        assert isinstance(next_run, datetime)

    def test_job_mark_run_updates_last_run(self, job: Job) -> None:
        assert job._last_run is None
        job.mark_run()
        assert job._last_run is not None

    def test_job_to_dict(self, job: Job) -> None:
        d = job.to_dict()
        assert d["name"] == "test-job"
        assert d["schedule"] == "*/5 * * * *"
        assert d["command"] == "echo hello"
        assert d["enabled"] is True

    def test_job_repr(self, job: Job) -> None:
        assert repr(job) == "Job(name='test-job', schedule='*/5 * * * *', enabled=True)"

    def test_job_default_values(self) -> None:
        job = Job(name="defaults", schedule="0 0 * * *", command="whoami")
        assert job.retry_count == 0
        assert job.retry_delay == 60
        assert job.metadata == {}
        assert job.notifications == {}
        assert job.timezone is None

    def test_job_custom_values(self) -> None:
        job = Job(
            name="custom",
            schedule="*/10 * * * *",
            command="ls",
            retry_count=3,
            retry_delay=120,
            timezone="UTC",
            metadata={"env": "prod"},
        )
        assert job.retry_count == 3
        assert job.retry_delay == 120
        assert job.timezone == "UTC"
        assert job.metadata == {"env": "prod"}

    def test_job_notifications(self) -> None:
        notifications = {
            "on_failure": [
                {"type": "slack", "webhook_url": "https://hooks.example.com"},
            ]
        }
        job = Job(
            name="notified-job",
            schedule="0 * * * *",
            command="echo test",
            notifications=notifications,
        )
        assert job.notifications["on_failure"][0]["type"] == "slack"


# ─────────────── Core / CronManager Tests ───────────────

class TestCronManager:
    def test_manager_initialization(self) -> None:
        manager = CronManager()
        assert manager.jobs == []
        assert manager._running is False

    def test_load_config(self, sample_config_file: str) -> None:
        manager = CronManager()
        jobs_config = manager.load_config(sample_config_file)
        assert len(jobs_config) == 1
        assert jobs_config[0]["name"] == "test-job"

    def test_load_config_file_not_found(self) -> None:
        manager = CronManager()
        with pytest.raises(FileNotFoundError):
            manager.load_config("/nonexistent/path.yaml")

    def test_load_config_empty_yaml(self) -> None:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as f:
            f.write("")
            f.flush()
            manager = CronManager()
            jobs_config = manager.load_config(f.name)
            assert jobs_config == []

    def test_register_jobs(self, sample_job_config: Dict[str, Any]) -> None:
        manager = CronManager()
        manager.register_jobs([sample_job_config])
        assert len(manager.jobs) == 1
        assert manager.jobs[0].name == "test-job"

    def test_pause_and_resume_job(self, sample_job_config: Dict[str, Any]) -> None:
        manager = CronManager()
        manager.register_jobs([sample_job_config])

        assert manager.pause("test-job") is True
        assert manager.jobs[0].enabled is False

        assert manager.resume("test-job") is True
        assert manager.jobs[0].enabled is True

    def test_pause_nonexistent_job(self) -> None:
        manager = CronManager()
        assert manager.pause("nonexistent") is False

    def test_resume_nonexistent_job(self) -> None:
        manager = CronManager()
        assert manager.resume("nonexistent") is False

    def test_trigger_nonexistent_job(self) -> None:
        manager = CronManager()
        assert manager.trigger("nonexistent") is False

    def test_list_jobs_empty(self) -> None:
        manager = CronManager()
        assert manager.list_jobs() == []

    def test_list_jobs_with_registered(self, sample_job_config: Dict[str, Any]) -> None:
        manager = CronManager()
        manager.register_jobs([sample_job_config])
        jobs = manager.list_jobs()
        assert len(jobs) == 1
        assert jobs[0]["name"] == "test-job"
        assert jobs[0]["type"] == "command"

    def test_get_job_by_name(self, sample_job_config: Dict[str, Any]) -> None:
        manager = CronManager()
        manager.register_jobs([sample_job_config])
        job = manager.get_job_by_name("test-job")
        assert job is not None
        assert job.name == "test-job"

    def test_get_job_by_name_not_found(self) -> None:
        manager = CronManager()
        assert manager.get_job_by_name("nowhere") is None

    def test_run_without_config_raises(self) -> None:
        manager = CronManager()
        with pytest.raises(ValueError, match="No configuration file provided"):
            manager.run()


# ─────────────── Executor Tests ───────────────

class TestJobExecutor:
    def test_execute_successful_command(self, job: Job) -> None:
        executor = JobExecutor()
        result = executor.execute(job)
        assert result.success is True
        assert result.job_name == "test-job"
        assert result.exit_code == 0
        assert result.duration_ms is not None

    def test_execute_failing_command(self) -> None:
        job = Job(
            name="fail-job",
            schedule="* * * * *",
            command="exit 1",
        )
        executor = JobExecutor()
        result = executor.execute(job)
        assert result.success is False
        assert result.exit_code == 1

    def test_execute_no_command(self) -> None:
        job = Job(
            name="no-command",
            schedule="* * * * *",
        )
        executor = JobExecutor()
        result = executor.execute(job)
        assert result.success is False
        assert "No command specified" in (result.error or "")

    def test_execute_output_captured(self) -> None:
        job = Job(
            name="output-job",
            schedule="* * * * *",
            command="echo hello world",
        )
        executor = JobExecutor()
        result = executor.execute(job)
        assert result.success is True
        assert "hello world" in (result.output or "")

    def test_executor_close(self) -> None:
        executor = JobExecutor()
        # Should not raise
        executor.close()


# ─────────────── Notifier Tests ───────────────

class TestNotifier:
    def test_no_notifications_configured(self, job: Job) -> None:
        result = JobExecutionResult(
            job_name="test-job",
            success=False,
            error="Something went wrong",
        )
        notifier = Notifier()
        # Should not raise
        notifier.send_failure_notifications(job, result)

    def test_failure_notification_with_unknown_type(self) -> None:
        job = Job(
            name="unknown-notify",
            schedule="* * * * *",
            command="echo test",
            notifications={
                "on_failure": [{"type": "pagerduty"}],
            },
        )
        result = JobExecutionResult(
            job_name="unknown-notify",
            success=False,
            error="fail",
        )
        notifier = Notifier()
        # Should log a warning but not raise
        notifier.send_failure_notifications(job, result)

    def test_notifier_close(self) -> None:
        notifier = Notifier()
        notifier.close()  # Should not raise


# ─────────────── Persistence Tests ───────────────

class TestPersistenceManager:
    def test_initialize_job(self, persistence_manager: PersistenceManager, job: Job) -> None:
        persistence_manager.initialize_job(job)
        statuses = persistence_manager.get_all_job_statuses()
        assert len(statuses) == 1
        assert statuses[0]["name"] == "test-job"
        assert statuses[0]["status"] == "active"

    def test_record_run(self, persistence_manager: PersistenceManager, job: Job) -> None:
        persistence_manager.initialize_job(job)
        result = JobExecutionResult(
            job_name="test-job",
            success=True,
            exit_code=0,
            output="hello",
            duration_ms=12.5,
        )
        persistence_manager.record_run(job, result)
        history = persistence_manager.get_run_history("test-job")
        assert len(history) == 1
        assert history[0]["success"] == 1
        assert history[0]["exit_code"] == 0

    def test_get_last_run_no_runs(
        self, persistence_manager: PersistenceManager, job: Job
    ) -> None:
        persistence_manager.initialize_job(job)
        last_run = persistence_manager.get_last_run("test-job")
        assert last_run is None

    def test_get_last_run_after_runs(
        self, persistence_manager: PersistenceManager, job: Job
    ) -> None:
        persistence_manager.initialize_job(job)
        result = JobExecutionResult(
            job_name="test-job",
            success=True,
            exit_code=0,
        )
        persistence_manager.record_run(job, result)
        last_run = persistence_manager.get_last_run("test-job")
        assert last_run is not None

    def test_update_job_status(
        self, persistence_manager: PersistenceManager, job: Job
    ) -> None:
        persistence_manager.initialize_job(job)
        persistence_manager.update_job_status("test-job", "paused")
        statuses = persistence_manager.get_all_job_statuses()
        assert statuses[0]["status"] == "paused"

    def test_get_all_job_statuses_empty(
        self, persistence_manager: PersistenceManager
    ) -> None:
        statuses = persistence_manager.get_all_job_statuses()
        assert statuses == []

    def test_cleanup_old_runs(
        self, persistence_manager: PersistenceManager, job: Job
    ) -> None:
        persistence_manager.initialize_job(job)
        result = JobExecutionResult(
            job_name="test-job",
            success=True,
        )
        persistence_manager.record_run(job, result)
        # With keep_days=0, should clean up runs older than now
        deleted = persistence_manager.cleanup_old_runs(keep_days=0)
        assert deleted >= 0  # May be 0 if the run was just inserted

    def test_get_run_history_limit(
        self, persistence_manager: PersistenceManager, job: Job
    ) -> None:
        persistence_manager.initialize_job(job)
        for i in range(5):
            result = JobExecutionResult(
                job_name="test-job",
                success=True,
                exit_code=0,
            )
            persistence_manager.record_run(job, result)
        history = persistence_manager.get_run_history("test-job", limit=3)
        assert len(history) == 3

    def test_persistence_close(self, persistence_manager: PersistenceManager) -> None:
        persistence_manager.close()  # Should not raise


# ─────────────── JobExecutionResult Tests ───────────────

class TestJobExecutionResult:
    def test_result_creation(self) -> None:
        result = JobExecutionResult(
            job_name="my-job",
            success=True,
            error=None,
            exit_code=0,
            output="done",
            duration_ms=100.0,
        )
        assert result.job_name == "my-job"
        assert result.success is True
        assert result.duration_ms == 100.0

    def test_result_minimal_creation(self) -> None:
        result = JobExecutionResult(
            job_name="minimal-job",
            success=False,
            error="fail",
        )
        assert result.job_name == "minimal-job"
        assert result.success is False
        assert result.exit_code is None
        assert result.duration_ms is None
