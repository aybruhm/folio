# Backups and updates

Portfolio records are stored in the PostgreSQL database that runs with Folio. Back up the database before updating Folio, and keep a copy of the backup somewhere separate from the server.

## Back up a production database

Run these commands from the Folio directory on a system with a Bash-compatible terminal:

```bash
mkdir -p backups
docker compose -f docker-compose.prod.yml --env-file api/.env.prod --env-file web/.env.local exec -T db pg_dump -U folio folio_prod > "backups/folio-$(date +%Y%m%d-%H%M%S).sql"
```

This command uses the default database name (`folio_prod`) and database user (`folio`). If you changed either value in your settings, use those values in the command. The backup file contains private financial data, so store it securely.

## Update Folio

From the Folio directory, run:

```bash
make prod-pull
make prod-up
make prod-migrate
```

This downloads the latest application images, starts the updated services, and applies any required database changes. Check the result with:

```bash
make prod-health
```

## Sample data

The `make prod-seed` command adds demo data and creates a demo account with the credentials `demo@example.com` and `demo1234`. Do not run it on an internet-facing installation or an installation that contains real portfolio data.
