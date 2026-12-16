#!/usr/bin/env python3
"""A small self-hosted quote database API and web interface."""

from __future__ import annotations

import csv
import http.client
import io
import ipaddress
import json
import os
import random
import sqlite3
import socket
import ssl
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse, urlsplit


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
STATIC_PAGES = {
    "/": STATIC / "pages" / "index.html",
    "/library": STATIC / "pages" / "library.html",
    "/manage": STATIC / "pages" / "manage.html",
    "/splash": STATIC / "pages" / "kiosk.html",
    "/kiosk": STATIC / "pages" / "kiosk.html",
}
STATIC_ASSETS = {
    "/css/site.css": (STATIC / "css" / "site.css", "text/css; charset=utf-8"),
    "/js/app.js": (STATIC / "js" / "app.js", "text/javascript; charset=utf-8"),
    "/js/manage.js": (STATIC / "js" / "manage.js", "text/javascript; charset=utf-8"),
    "/js/library.js": (STATIC / "js" / "library.js", "text/javascript; charset=utf-8"),
    "/js/kiosk.js": (STATIC / "js" / "kiosk.js", "text/javascript; charset=utf-8"),
    "/js/theme.js": (STATIC / "js" / "theme.js", "text/javascript; charset=utf-8"),
}
DATA_DIR = Path(os.environ.get("QDB_DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "quotes.sqlite3"
CONFIG_PATH = Path(os.environ.get("QDB_CONFIG_FILE", ROOT / "config.json"))
HOST = os.environ.get("QDB_HOST", "0.0.0.0")
PORT = int(os.environ.get("QDB_PORT", "8080"))
API_TOKEN = os.environ.get("QDB_API_TOKEN", "")
MAX_BODY = 64 * 1024
MAX_CSV_BYTES = 2 * 1024 * 1024
MAX_CSV_ROWS = 5000
DEFAULT_CONFIG = {"ui": {"default_theme": "light"}, "kiosk": {"rotation_seconds": 45}}


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def initialize() -> None:
    db = connect()
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS quotes (
        id INTEGER PRIMARY KEY,
        text TEXT NOT NULL,
        author TEXT NOT NULL,
        year TEXT,
        source TEXT,
        notes TEXT,
        created_at TEXT NOT NULL
    )""")
    db.close()


def quote_json(row: sqlite3.Row) -> dict:
    return dict(row)


def public_config() -> dict:
    try:
        with CONFIG_PATH.open(encoding="utf-8") as config_file:
            config = json.load(config_file)
    except (OSError, json.JSONDecodeError):
        config = {}
    if not isinstance(config, dict):
        config = {}
    ui = config.get("ui") if isinstance(config.get("ui"), dict) else {}
    kiosk = config.get("kiosk") if isinstance(config.get("kiosk"), dict) else {}
    theme = ui.get("default_theme", DEFAULT_CONFIG["ui"]["default_theme"])
    if theme not in ("light", "dark"):
        theme = DEFAULT_CONFIG["ui"]["default_theme"]
    try:
        rotation = int(kiosk.get("rotation_seconds", DEFAULT_CONFIG["kiosk"]["rotation_seconds"]))
    except (TypeError, ValueError):
        rotation = DEFAULT_CONFIG["kiosk"]["rotation_seconds"]
    rotation = min(max(rotation, 5), 3600)
    return {"ui": {"default_theme": theme}, "kiosk": {"rotation_seconds": rotation}}


class PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str, timeout: int):
        super().__init__(host, port, timeout=timeout)
        self.address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self.address, self.port), self.timeout, self.source_address)


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, address: str, timeout: int):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self.address = address

    def connect(self) -> None:
        raw_socket = socket.create_connection((self.address, self.port), self.timeout, self.source_address)
        self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)


def validate_remote_url(url: str) -> tuple[str, int, str]:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("CSV URL must be an HTTP or HTTPS URL without embedded credentials")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        addresses = socket.getaddrinfo(parsed.hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError("Could not resolve the CSV host") from exc
    if not addresses or any(not ipaddress.ip_address(item[4][0].split("%")[0]).is_global for item in addresses):
        raise ValueError("CSV URL must resolve only to public IP addresses")
    pinned_address = addresses[0][4][0].split("%")[0]
    return parsed.hostname, port, pinned_address


def fetch_remote_csv(url: str) -> bytes:
    current_url = url
    for _ in range(6):
        host, port, pinned_address = validate_remote_url(current_url)
        parsed = urlsplit(current_url)
        connection_type = PinnedHTTPSConnection if parsed.scheme == "https" else PinnedHTTPConnection
        connection = connection_type(host, port, pinned_address, timeout=12)
        request_target = parsed.path or "/"
        if parsed.query:
            request_target += f"?{parsed.query}"
        try:
            connection.request("GET", request_target, headers={
                "User-Agent": "QDB-Lite/0.1",
                "Accept": "text/csv, text/plain, */*",
            })
            response = connection.getresponse()
            location = response.getheader("Location")
            if response.status in (301, 302, 303, 307, 308) and location:
                current_url = urljoin(current_url, location)
                continue
            if response.status != 200:
                raise ValueError(f"CSV server returned HTTP {response.status}")
            body = response.read(MAX_CSV_BYTES + 1)
            if len(body) > MAX_CSV_BYTES:
                raise ValueError("CSV exceeds the 2 MiB import limit")
            return body
        except (OSError, http.client.HTTPException) as exc:
            raise ValueError("Could not fetch the CSV URL") from exc
        finally:
            connection.close()
    raise ValueError("CSV URL redirected too many times")


def import_csv(content: bytes) -> dict[str, int]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("CSV must be encoded as UTF-8") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    headers = {str(name).strip().lower() for name in (reader.fieldnames or []) if name}
    if not ("text" in headers or "quote" in headers) or "author" not in headers:
        raise ValueError("CSV needs text (or quote) and author columns")

    imported = duplicates = invalid = total = 0
    db = connect()
    try:
        for row in reader:
            total += 1
            if total > MAX_CSV_ROWS:
                raise ValueError("CSV exceeds the 5,000 row import limit")
            fields = {str(key).strip().lower(): value for key, value in row.items() if key}
            quote_text = (fields.get("text") or fields.get("quote") or "").strip()
            author = (fields.get("author") or "").strip()
            if not quote_text or not author:
                invalid += 1
                continue
            if len(quote_text) > 20000 or len(author) > 1000:
                invalid += 1
                continue
            if db.execute("SELECT 1 FROM quotes WHERE text = ? AND author = ? LIMIT 1", (quote_text, author)).fetchone():
                duplicates += 1
                continue
            db.execute(
                "INSERT INTO quotes (text, author, year, source, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (quote_text, author, optional(fields.get("year")), optional(fields.get("source")),
                 optional(fields.get("notes")), datetime.now(timezone.utc).isoformat()),
            )
            imported += 1
        db.commit()
    except (csv.Error, ValueError):
        db.rollback()
        raise
    finally:
        db.close()
    return {"imported": imported, "duplicates": duplicates, "invalid": invalid, "total": total}


class Handler(BaseHTTPRequestHandler):
    server_version = "QDB-Lite/0.1"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"{self.address_string()} - {fmt % args}")

    def send_json(self, value: object, status: int = 200) -> None:
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_csv(self, rows: list[sqlite3.Row]) -> None:
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("text", "author", "year", "source", "notes"))
        for row in rows:
            writer.writerow(tuple(row[key] or "" for key in ("text", "author", "year", "source", "notes")))
        body = output.getvalue().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", 'attachment; filename="qdb-lite-quotes.csv"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, content_type: str) -> None:
        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_BODY:
            raise ValueError("Request body must be between 1 byte and 64 KiB")
        try:
            value = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("Request body must be valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object")
        return value

    def read_csv_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_CSV_BYTES:
            raise ValueError("CSV upload must be between 1 byte and 2 MiB")
        content = self.rfile.read(length)
        if len(content) != length:
            raise ValueError("Incomplete CSV upload")
        return content

    def authorized(self) -> bool:
        if not API_TOKEN:
            self.send_json({"error": "Writes are disabled; configure QDB_API_TOKEN"}, 503)
            return False
        if self.headers.get("Authorization", "") != f"Bearer {API_TOKEN}":
            self.send_json({"error": "A valid bearer token is required"}, 401)
            return False
        return True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path in STATIC_PAGES:
            return self.send_file(STATIC_PAGES[path], "text/html; charset=utf-8")
        if path in STATIC_ASSETS:
            asset, content_type = STATIC_ASSETS[path]
            return self.send_file(asset, content_type)
        if path == "/config.json":
            return self.send_json(public_config())
        if path == "/api/quotes.csv":
            with connect() as db:
                rows = db.execute("SELECT * FROM quotes ORDER BY id").fetchall()
            return self.send_csv(rows)
        if not path.startswith("/api/"):
            return self.send_json({"error": "Not found"}, 404)
        with connect() as db:
            if path == "/api/quotes":
                try:
                    query = parse_qs(parsed.query)
                    limit = min(max(int(query.get("limit", ["100"])[0]), 1), 500)
                    offset = max(int(query.get("offset", ["0"])[0]), 0)
                except ValueError:
                    return self.send_json({"error": "limit and offset must be integers"}, 400)
                rows = db.execute("SELECT * FROM quotes ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
                return self.send_json([quote_json(row) for row in rows])
            if path in ("/api/quote", "/api/quotes/random"):
                try:
                    excluded_id = parse_qs(parsed.query).get("exclude", [None])[0]
                    if excluded_id is not None:
                        excluded_id = int(excluded_id)
                except ValueError:
                    return self.send_json({"error": "exclude must be an integer"}, 400)
                rows = db.execute("SELECT * FROM quotes WHERE id != ?", (excluded_id if excluded_id is not None else -1,)).fetchall()
                if not rows and excluded_id is not None:
                    rows = db.execute("SELECT * FROM quotes").fetchall()
                if not rows:
                    return self.send_json({"error": "No quotes available"}, 404)
                return self.send_json(quote_json(random.choice(rows)))
            if path in ("/api/quote/today", "/api/quotes/today"):
                rows = db.execute("SELECT * FROM quotes ORDER BY id").fetchall()
                if not rows:
                    return self.send_json({"error": "No quotes available"}, 404)
                index = date.today().toordinal() % len(rows)
                return self.send_json(quote_json(rows[index]))
            parts = path.split("/")
            if len(parts) == 4 and parts[2] == "quotes" and parts[3].isdigit():
                row = db.execute("SELECT * FROM quotes WHERE id = ?", (int(parts[3]),)).fetchone()
                if row is None:
                    return self.send_json({"error": "Quote not found"}, 404)
                return self.send_json(quote_json(row))
        self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/auth":
            if not self.authorized():
                return
            return self.send_json({"authenticated": True})
        if path == "/api/import/csv":
            if not self.authorized():
                return
            try:
                payload = self.read_body()
                url = payload.get("url")
                if not isinstance(url, str) or len(url) > 2048:
                    raise ValueError("url must be a valid HTTP or HTTPS URL")
                content = fetch_remote_csv(url.strip())
                return self.send_json(import_csv(content))
            except (ValueError, csv.Error) as exc:
                return self.send_json({"error": str(exc)}, 400)
            except OSError:
                return self.send_json({"error": "Could not read the CSV URL"}, 502)
        if path == "/api/import/csv-file":
            if not self.authorized():
                return
            try:
                return self.send_json(import_csv(self.read_csv_body()))
            except (ValueError, csv.Error) as exc:
                return self.send_json({"error": str(exc)}, 400)
        if path != "/api/quotes":
            return self.send_json({"error": "Not found"}, 404)
        if not self.authorized():
            return
        try:
            payload = self.read_body()
            text, author = payload.get("text"), payload.get("author")
            if not isinstance(text, str) or not text.strip() or not isinstance(author, str) or not author.strip():
                raise ValueError("text and author are required strings")
            with connect() as db:
                cursor = db.execute(
                    "INSERT INTO quotes (text, author, year, source, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (text.strip(), author.strip(), optional(payload.get("year")), optional(payload.get("source")),
                     optional(payload.get("notes")), datetime.now(timezone.utc).isoformat()),
                )
                row = db.execute("SELECT * FROM quotes WHERE id = ?", (cursor.lastrowid,)).fetchone()
            return self.send_json(quote_json(row), 201)
        except ValueError as exc:
            return self.send_json({"error": str(exc)}, 400)

    def do_PATCH(self) -> None:
        self.update_quote(delete=False)

    def do_DELETE(self) -> None:
        self.update_quote(delete=True)

    def update_quote(self, delete: bool) -> None:
        parts = urlparse(self.path).path.rstrip("/").split("/")
        if len(parts) != 4 or parts[1:3] != ["api", "quotes"] or not parts[3].isdigit():
            return self.send_json({"error": "Not found"}, 404)
        if not self.authorized():
            return
        quote_id = int(parts[3])
        with connect() as db:
            row = db.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
            if row is None:
                return self.send_json({"error": "Quote not found"}, 404)
            if delete:
                db.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))
                return self.send_json({"deleted": True, "id": quote_id})
            try:
                payload = self.read_body()
                values = dict(row)
                for key in ("text", "author", "year", "source", "notes"):
                    if key in payload:
                        values[key] = optional(payload[key]) if key in ("year", "source", "notes") else payload[key]
                if not isinstance(values["text"], str) or not values["text"].strip() or not isinstance(values["author"], str) or not values["author"].strip():
                    raise ValueError("text and author must be non-empty strings")
                db.execute("UPDATE quotes SET text=?, author=?, year=?, source=?, notes=? WHERE id=?",
                           (values["text"].strip(), values["author"].strip(), values["year"], values["source"], values["notes"], quote_id))
                updated = db.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
                return self.send_json(quote_json(updated))
            except ValueError as exc:
                return self.send_json({"error": str(exc)}, 400)


def optional(value: object) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, (str, int)):
        raise ValueError("Optional quote fields must be strings or integers")
    return str(value).strip() or None


if __name__ == "__main__":
    initialize()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"QDB-Lite listening on http://{HOST}:{PORT} (database: {DB_PATH})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down")
    finally:
        server.server_close()
