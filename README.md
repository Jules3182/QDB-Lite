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
- Clean up docs, add pictures, etc.

# Set Up (LXC):

The quickest way to get set up is to run the bootstrap script as root. It installs into an existing LXC, or detects a Proxmox VE host and interactively creates a new LXC before installing. The PVE path offers DHCP or static IPv4, enables start-on-boot, and asks before creating the container.

```sh
curl -fsSL https://raw.githubusercontent.com/Jules3182/QDB-Lite/main/deploy/quick-install.sh | bash
```

On a PVE host, the script prompts for the CT ID, hostname, Debian template, storage, bridge, disk, memory, CPU, and network mode. Defaults are 8 GiB disk, 128 MiB RAM, one core, and DHCP. For static IPv4, enter the address with CIDR prefix (i.e.  `192.168.1.50/24`), gateway, and DNS server (the DNS default is the gateway). The address and gateway must be valid IPv4 values in the same subnet. Review the summary and type `yes` to proceed. To use an existing LXC, run the same command from a root shell inside it; it must use systemd and Debian/Ubuntu with `apt-get`.

The installer installs Python and CA certificates, deploys the app to `/opt/qdb-lite`, creates a restricted service account, and enables the `qdb-lite` systemd service. It stores configuration and quote data in `/etc/qdb-lite/` and `/var/lib/qdb-lite/`. A random API token is generated and printed once; save it for signing into `/manage`. It is also stored in `/etc/qdb-lite/qdb-lite.env` with root-only permissions.

Open `http://<container-ip>:8080` from a browser on your LAN. Read-only API calls are public; quote writes require the generated bearer token. You may need to allow inbound TCP port `8080` through the guest and Proxmox firewalls. This setup uses plain HTTP, so keep it on a trusted LAN or place it behind a TLS reverse proxy before exposing it outside your home network.

### Updating

Run the same one-line command again inside the existing LXC. It downloads the current `main` branch and updates the app while preserving the database, configuration, and API token. Back up `/var/lib/qdb-lite/` before future schema-changing upgrades.

## Run locally

Clone the repo to your machine, then from inside the directory run:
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
