# Install Folio

This guide starts Folio on a computer or private server. It assumes you have Git, GNU Make, and Docker Compose available in a terminal. Docker Desktop includes Docker Compose on Windows and macOS. On Windows, run the commands from a terminal with GNU Make installed.

This guide does not configure a public internet-facing installation. Before exposing Folio to the internet, configure HTTPS and a reverse proxy.

## 1. Download Folio

```bash
git clone https://github.com/aybruhm/folio.git
cd folio
```

## 2. Create the settings files

```bash
make prod-setup
cp web/.env.prod.example web/.env.prod
```

The setup command creates `api/.env.prod` and `web/.env.local`. The copy command creates the production web settings file, which the production setup also needs.

## 3. Set private passwords and keys

Open `api/.env.prod` and `web/.env.prod` in a text editor.

- Replace the example `SECRET_KEY` values with one long, randomly generated secret. Use the same value in both files.
- Set a private database password in `api/.env.prod` as `DB_PASSWORD=...`, and use the same password in the `DATABASE_URL` value in that file.
- For a local installation, leave the allowed web address settings as provided. If you change the address or port, update the related settings to match.

Do not share these files or publish them. They contain credentials used by your installation.

## 4. Start Folio

Run these commands from the Folio directory:

```bash
make prod-pull
make prod-up
make prod-migrate
```

The first command downloads the application images, the second starts Folio and its database, and the third prepares the database for use.

## 5. Create your account

Open [http://localhost:3000](http://localhost:3000) on the computer running Folio.

Registration is disabled by default in the API settings. To create your first account, temporarily set `ENABLE_REGISTRATION=true` in `api/.env.prod` and `PUBLIC_ENABLE_REGISTRATION=true` in `web/.env.prod`. Run `make prod-up` again, create your account, then set both values to `false` and run `make prod-up` once more. This turns off further sign-ups.

Folio is now available at `http://localhost:3000`. To check the service status later, run `make prod-health`.
