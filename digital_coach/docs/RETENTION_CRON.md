# Retention purge (Render cron — documented, not deployed)

Purge coaching conversations older than `CONVERSATION_RETENTION_DAYS` (default 90). Payment records are not deleted.

## CLI

```bash
cd digital_coach
PYTHONPATH=. python -m app.cli retention-purge
PYTHONPATH=. python -m app.cli sweep-spend-reservations
```

## Example `render.yaml` cron (create manually when approved)

```yaml
  - type: cron
    name: digital-coach-retention
    schedule: "0 3 * * *"
    envVars:
      - key: DATABASE_URL
        fromDatabase:
          name: digital-coach-db
          property: connectionString
    startCommand: cd digital_coach && PYTHONPATH=. python -m app.cli retention-purge
```