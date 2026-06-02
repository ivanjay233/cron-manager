"""CLI module — command-line interface for cron-manager."""

from __future__ import annotations

import logging
import sys
from typing import Optional

import click

from cron_manager.core import CronManager

logger = logging.getLogger(__name__)


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable verbose output")
@click.option(
    "--db-path",
    default=None,
    help="Path to the persistence database",
)
@click.pass_context
def cli(ctx: click.Context, verbose: bool, db_path: Optional[str]) -> None:
    """Cron Manager — simplified cron job scheduling with notifications.

    Manage scheduled jobs with YAML configuration, HTTP or command
    execution, and multi-channel notifications.
    """
    log_level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stderr,
    )

    ctx.ensure_object(dict)
    ctx.obj["manager"] = CronManager()
    ctx.obj["db_path"] = db_path


@cli.command()
@click.argument("config", type=click.Path(exists=True))
@click.pass_context
def run(ctx: click.Context, config: str) -> None:
    """Run the scheduler with a configuration file.

    CONFIG is the path to the YAML configuration file defining jobs.
    """
    manager: CronManager = ctx.obj["manager"]
    try:
        manager.run(config)
    except KeyboardInterrupt:
        logger.info("Scheduler stopped by user")
    except Exception as exc:
        logger.error("Fatal error: %s", exc)
        sys.exit(1)


@cli.command()
@click.pass_context
def list(ctx: click.Context) -> None:
    """List all registered jobs and their current status."""
    manager: CronManager = ctx.obj["manager"]
    jobs = manager.list_jobs()

    if not jobs:
        click.echo("No jobs registered.")
        return

    click.echo(f"{'Name':<30} {'Schedule':<20} {'Status':<10} {'Type':<10} {'Last Run'}")
    click.echo("-" * 90)

    for job in jobs:
        status = "Active" if job.get("enabled") else "Paused"
        job_type = job.get("type", "unknown")
        last_run = job.get("last_run") or "Never"
        click.echo(
            f"{job['name']:<30} {job['schedule']:<20} {status:<10} "
            f"{job_type:<10} {last_run}"
        )


@cli.command()
@click.argument("job_name")
@click.pass_context
def pause(ctx: click.Context, job_name: str) -> None:
    """Pause a scheduled job by name.

    JOB_NAME is the name of the job to pause.
    """
    manager: CronManager = ctx.obj["manager"]
    if manager.pause(job_name):
        click.echo(f"Job '{job_name}' paused.")
    else:
        click.echo(f"Error: Job '{job_name}' not found.", err=True)
        sys.exit(1)


@cli.command()
@click.argument("job_name")
@click.pass_context
def resume(ctx: click.Context, job_name: str) -> None:
    """Resume a paused job by name.

    JOB_NAME is the name of the job to resume.
    """
    manager: CronManager = ctx.obj["manager"]
    if manager.resume(job_name):
        click.echo(f"Job '{job_name}' resumed.")
    else:
        click.echo(f"Error: Job '{job_name}' not found.", err=True)
        sys.exit(1)


@cli.command()
@click.argument("job_name")
@click.pass_context
def trigger(ctx: click.Context, job_name: str) -> None:
    """Trigger a job immediately regardless of its schedule.

    JOB_NAME is the name of the job to trigger.
    """
    manager: CronManager = ctx.obj["manager"]
    if manager.trigger(job_name):
        click.echo(f"Job '{job_name}' triggered.")
    else:
        click.echo(f"Error: Job '{job_name}' not found.", err=True)
        sys.exit(1)


@cli.command()
@click.argument("job_name")
@click.pass_context
def logs(ctx: click.Context, job_name: str) -> None:
    """Show recent logs for a job.

    JOB_NAME is the name of the job to show logs for.
    """
    manager: CronManager = ctx.obj["manager"]
    if not manager.get_job_by_name(job_name):
        click.echo(f"Error: Job '{job_name}' not found.", err=True)
        sys.exit(1)

    runs = manager.persistence.get_run_history(job_name, limit=20)
    if not runs:
        click.echo(f"No runs recorded for job '{job_name}'.")
        return

    for run in runs:
        status = "SUCCESS" if run["success"] else "FAILURE"
        click.echo(
            f"[{run['started_at']}] {status} "
            f"(exit: {run['exit_code']}, "
            f"duration: {run.get('duration_ms', 'N/A'):.1f}ms)"
        )
        if run["error"]:
            click.echo(f"  Error: {run['error']}")


def main() -> None:
    """Entry point for the CLI application."""
    cli(obj={})


if __name__ == "__main__":
    main()
