# Cron Manager

Simplified cron job scheduling with notification delivery.

## Features

- **Simple YAML-based configuration** — define jobs in a single config file
- **Flexible scheduling** — cron expressions, intervals, and named schedules
- **HTTP and command execution** — run shell commands or make HTTP requests
- **Multi-channel notifications** — email, Slack, and webhook delivery
- **Job persistence** — SQLite-backed job history and status tracking
- **CLI interface** — manage jobs from the command line

## Installation

```bash
pip install cron-manager
```

## Quick Start

Create a `config.yaml`:

```yaml
jobs:
  - name: backup-database
    schedule: "0 3 * * *"
    command: pg_dump mydb > /backups/mydb.sql
    notifications:
      on_failure:
        - type: email
          to: admin@example.com

  - name: health-check
    schedule: "*/5 * * * *"
    http:
      url: https://api.example.com/health
      method: GET
    notifications:
      on_failure:
        - type: slack
          webhook_url: https://hooks.slack.com/...
```

Run:

```bash
cron-manager run config.yaml
```

## CLI Usage

```
cron-manager run <config>      Run scheduler with config file
cron-manager list              List all jobs and their status
cron-manager pause <job>       Pause a job
cron-manager resume <job>      Resume a paused job
cron-manager trigger <job>     Trigger a job immediately
cron-manager logs <job>        Show recent logs for a job
```

## Development

```bash
make install    # Install dependencies
make test       # Run tests
make lint       # Lint code
```

## License

MIT
