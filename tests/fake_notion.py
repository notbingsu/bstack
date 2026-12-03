"""A local stand-in for the Notion REST API, for tests. Point NOTION_API_BASE at `.url`. Nothing leaves the machine.

Knobs, set any time:  token (the one it accepts), databases (ids that exist), rate_limits (answer the next N requests with a 429
carrying Retry-After: retry_after), echo_token (put the token it was given into error messages, to test that clients scrub them).
`requests` records (time.monotonic(), method, path, headers) for every request.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeNotion:
    def __init__(self, token="ntn_FAKETOKEN0123456789", databases=("db-1",)):
        self.token, self.databases = token, set(databases)
        self.version = "2025-09-03"  # the Notion-Version it accepts; any other is a 400, so a drifting pin fails a test
        self.rate_limits, self.retry_after, self.echo_token = 0, "0", False
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, status, body, headers=()):
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                for k, v in headers:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(data)

            def error(self, status, code, message):
                given = self.headers.get("Authorization", "")[len("Bearer "):]
                if fake.echo_token:
                    message += " (got %s)" % given
                self.send(status, {"object": "error", "status": status, "code": code, "message": message})

            def do_GET(self):
                fake.requests.append((time.monotonic(), "GET", self.path, dict(self.headers)))
                if fake.rate_limits > 0:
                    fake.rate_limits -= 1
                    return self.send(429, {"object": "error", "status": 429, "code": "rate_limited", "message": "slow down"},
                                     [("Retry-After", fake.retry_after)])
                if self.headers.get("Notion-Version") != fake.version:
                    return self.error(400, "validation_error", "Notion-Version must be %s" % fake.version)
                if self.headers.get("Authorization") != "Bearer " + fake.token:
                    return self.error(401, "unauthorized", "API token is invalid.")
                if self.path == "/v1/users/me":
                    return self.send(200, {"object": "user", "id": "u-1", "type": "bot"})
                if self.path.startswith("/v1/databases/") and self.path[len("/v1/databases/"):] in fake.databases:
                    return self.send(200, {"object": "database", "id": self.path.rsplit("/", 1)[1],
                                           "data_sources": [{"id": "ds-1", "name": "Roadmap"}]})
                self.error(404, "object_not_found", "Could not find database. Make sure it is shared with your integration.")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
