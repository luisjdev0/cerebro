# Updates

Update a server by getting the new code and building it again.

## Steps

1. [Make a backup](/docs/server/backups).
2. Read the [changelog](/docs/server/changelog) for the changes of the versions you skip.
3. Update:

```bash
cd cerebro
git pull
docker compose --profile full build
docker compose --profile full up -d --remove-orphans
```

4. Check that every service is healthy:

```bash
docker compose ps
curl http://localhost:8080/health
```

Database migrations run by themselves when each service starts. `--remove-orphans` removes containers of services that were renamed or removed; the data lives in volumes and is not touched.

## Clients

The [binary](/docs/cli/install#install-the-binary) updates by running the install script again. If [the skill](/docs/agents/skill) changed, upload it again to your assistants.
