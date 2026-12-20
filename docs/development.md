# Development

This guide is for contributors running Folio from the source code. It assumes Git, GNU Make, and Docker Compose are installed.

## Start a development environment

From the Folio directory, create the local settings files and start the development services:

```bash
make setup
docker compose --profile core up -d --build
docker compose --profile core exec api python -m alembic upgrade head
```

Open [http://localhost:3000](http://localhost:3000). The API health check is available at [http://localhost:8000/health](http://localhost:8000/health).

To stop the development services without deleting the database volume, run:

```bash
docker compose --profile core down
```

## Check changes

With the development services running, run the API test suite and build the web application:

```bash
make api-test
make web-build
```

Run `make help` to see the other available commands.

## Code layout

The API separates application logic, domain rules, and infrastructure integrations. HTTP routes are adapters around the application layer. The web application is built with SvelteKit.
