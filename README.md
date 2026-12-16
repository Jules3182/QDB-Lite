# QDB-Lite
### A lightweight, self hosted database and service for your favorite quotes!
<img width="2416" height="734" alt="2026-12-16-064044_hyprshot" src="https://github.com/user-attachments/assets/fde982e7-ac45-4793-9a7c-6c773b5570ab" />
*Work in progress*

# Overview:
QDB-Lite is a self hosted repository of your favorite quotes. It functions as the database, api, and interface for viewing them wrapped up into one. You can pull random quotes using curl, allowing for easy and interesting integrations with all of your other projects. Add them to your dashboard, send a random one each day via NTFY, display them in widgets, 

It also has a management and viewing web interface on (by default) port 8080. 

## Key Features:
- Importing & exporting of libraries as .csv
- Importing from URLs
- Kiosk mode page (/splash)
- Light and Dark modes
- Easy management of quotes

## What's next?
- Build out the categories system (Adding sorting by person, creating groups/topics, etc.)
- Improve security
- Expand on theming
- Set up a demo page so you can test it out live
- One line curl deployment
- Clean up docs, add pictures, etc.

# Set Up (LXC):

`deploy/install-lxc.sh` runs **inside** the container as root. It installs Python and CA certificates, copies the app to `/opt/qdb-lite`, creates a restricted `qdb-lite` service account and systemd unit, and stores configuration and SQLite data in `/etc/qdb-lite/` and `/var/lib/qdb-lite/`. The install script can be run again after an update; it preserves the token, config, and data while copying in the new app files and restarting the service.

### 1. Create the LXC

In Proxmox, create an unprivileged Debian 12/13 or Ubuntu container. One vCPU, 128 MiB RAM, and an 8 GiB root disk are plenty. Nesting isn't required. 
*Allow inbound TCP port `8080` from your LAN in the Proxmox or guest firewall.*

### 2. Copy the app and install
*(I am working on a direct curl install right now to turn this into a one liner run on the host)*

From the repository root on your workstation, archive the app without local database files and copy it to the LXC (**replace the address with the container's IP**):

```sh
tar --exclude='.git' --exclude='data' --exclude='__pycache__' -czf /tmp/qdb-lite-lxc.tar.gz .
scp /tmp/qdb-lite-lxc.tar.gz root@192.168.1.50:/tmp/
```

Open a shell in the container and run the installer:

```sh
mkdir -p /tmp/qdb-lite-source
tar -xzf /tmp/qdb-lite-lxc.tar.gz -C /tmp/qdb-lite-source
cd /tmp/qdb-lite-source
./deploy/install-lxc.sh
```

The installer runs `apt-get`, generates a random API token if `QDB_API_TOKEN` was not supplied, enables the `qdb-lite` systemd service, and prints the generated token once. Save it for signing into `/manage`. It is also stored with root-only permissions in `/etc/qdb-lite/qdb-lite.env`.

### 3. Open and verify QDB-Lite

From a browser on your LAN, visit `http://192.168.1.50:8080`, then open **Manage quotes** and sign in with the token. Add a quote. From another machine, verify that the API returns JSON:

```sh
curl http://192.168.1.50:8080/api/quote
```

Use `systemctl status qdb-lite` to inspect service state and `journalctl -u qdb-lite -f` to follow logs. The service listens on all container interfaces at port 8080 by default. This setup uses plain HTTP; keep it on your trusted LAN for the test. Use a VPN or TLS reverse proxy before exposing it outside the home network.

### Updating

Transfer a fresh source archive, unzip it, and run `./deploy/install-lxc.sh` again. The installer updates `/opt/qdb-lite`, reloads systemd, and restarts the service while preserving `/var/lib/qdb-lite/quotes.sqlite3`, `/etc/qdb-lite/config.json`, and the API token.

If you want to make changes, edit `/etc/qdb-lite/config.json` for theme and kiosk defaults; edit `/etc/qdb-lite/qdb-lite.env` for the bind address or port, then restart with `systemctl restart qdb-lite`.

*As the app gets built out more I will work on making deployments easier with less steps to help make it more accessible*

## Run locally

From inside of the directory:
```sh
QDB_API_TOKEN='choose-a-long-secret' python3 app.py
```

Then you can access it on `http://localhost:8080` on the same machine (assuming you have python 3 installed)

## Configuration

Edit `config.json` to set the default theme and kiosk rotation interval:

```json
{
  "ui": {
    "default_theme": "light"
  },
  "kiosk": {
    "rotation_seconds": 45
  }
}
```

Valid themes are `light` and `dark`; kiosk intervals are clamped to 5–3600 seconds. A browser's saved theme choice overrides the configured default. The kiosk URL's `?interval=30` overrides the file for that display. Set `QDB_CONFIG_FILE` to load a different file.


## API

All responses use JSON. Reads are public. Set `QDB_API_TOKEN` to enable writes, then send it as `Authorization: Bearer <token>`.

The management page validates the token through `POST /api/auth`; this endpoint does not return or store the token on the server. The library page exports quotes to CSV, and the management page can import either a public CSV URL or a local CSV file. URL imports can use another QDB-Lite instance's `/api/quotes.csv` endpoint. Imports require the destination instance's admin token and skip existing quotes with the same text and author. CSV URLs must resolve to public IP addresses; files are limited to 2 MiB and 5,000 rows.

## Using the API with curl

Read endpoints are public, so another machine can use the service's hostname or IP directly:

```sh
curl http://qdb-host:8080/api/quote                 # one random quote
curl http://qdb-host:8080/api/quotes/today          # quote of the day
curl 'http://qdb-host:8080/api/quotes?limit=20'     # quote list as JSON
curl -OJ http://qdb-host:8080/api/quotes.csv        # download portable CSV
```

Write endpoints require `QDB_API_TOKEN` as a bearer token:

```sh
curl -X POST http://qdb-host:8080/api/quotes \
  -H 'Authorization: Bearer your-token' -H 'Content-Type: application/json' \
  -d '{"text":"A quote worth keeping.","author":"Someone","year":"2024"}'
curl -X POST http://qdb-host:8080/api/import/csv \
  -H 'Authorization: Bearer your-token' -H 'Content-Type: application/json' \
  -d '{"url":"https://example.com/quotes.csv"}'
curl -X POST http://qdb-host:8080/api/import/csv-file \
  -H 'Authorization: Bearer your-token' -H 'Content-Type: text/csv' \
  --data-binary @quotes.csv
```

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/quotes` | List quotes; optional `?limit=100&offset=0` (maximum limit 500) |
| GET | `/api/quotes/{id}` | Fetch a quote |
| GET | `/api/quote` or `/api/quotes/random` | Fetch a random quote; optional `?exclude={id}` avoids repeating one quote |
| GET | `/api/quote/today` or `/api/quotes/today` | Deterministic quote of the day |
| GET | `/api/quotes.csv` | Download all quotes as CSV |
| POST | `/api/quotes` | Create a quote |
| PATCH | `/api/quotes/{id}` | Update supplied fields |
| DELETE | `/api/quotes/{id}` | Delete a quote |
| POST | `/api/import/csv` | Import quotes from a public HTTP(S) CSV URL (token required) |
| POST | `/api/import/csv-file` | Import CSV bytes directly (token required) |

Quote JSON requires `text` and `author`. Optional fields are `year`, `source`, and `notes`.

```sh
curl http://localhost:8080/api/quotes/random
curl -X POST http://localhost:8080/api/quotes \
  -H 'Authorization: Bearer choose-a-long-secret' \
  -H 'Content-Type: application/json' \
  -d '{"text":"The secret of getting ahead is getting started.","author":"Mark Twain","year":"attributed"}'
```
