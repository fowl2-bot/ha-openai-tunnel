#!/usr/bin/env python3
"""Fake Prowlarr API for integration testing extracted Nixflix scripts.

Never contacts a real service. Any DELETE is recorded as a test failure.
"""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json

received = []
deletions = []
application = {
    "id": 1,
    "name": "Sonarr",
    "implementationName": "Sonarr",
    "fields": [
        {"name": "apiKey", "value": "previous-key"},
        {"name": "baseUrl", "value": "http://previous:8989"},
        {"name": "prowlarrUrl", "value": "http://previous:9696"},
    ],
}


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, value):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/ready":
            return self.respond(200, {"ready": True})
        if self.path == "/api/v1/applications/schema":
            return self.respond(200, [])
        if self.path == "/api/v1/applications":
            return self.respond(200, [application])
        if self.path == "/assert":
            fields = {field["name"]: field["value"] for field in application["fields"]}
            ok = (
                len(received) == 1
                and not deletions
                and application["name"] == "Sonarr"
                and fields["apiKey"] == "test-sonarr-key"
                and fields["baseUrl"] == "http://sonarr:8989"
                and fields["prowlarrUrl"] == "http://prowlarr:9696"
            )
            return self.respond(200 if ok else 409, {
                "ok": ok,
                "writes": len(received),
                "deletes": len(deletions),
                "fields": {
                    key: "[redacted]" if key == "apiKey" else value
                    for key, value in fields.items()
                },
            })
        self.respond(404, {"error": self.path})

    def do_PUT(self):
        if self.path != "/api/v1/applications/1":
            return self.respond(404, {"error": self.path})
        content_length = int(self.headers.get("Content-Length", "0"))
        value = json.loads(self.rfile.read(content_length))
        if self.headers.get("X-Api-Key") != "test-prowlarr-key":
            return self.respond(401, {"error": "Missing API key"})
        application.update(value)
        received.append(value)
        self.respond(200, application)

    def do_DELETE(self):
        deletions.append(self.path)
        self.respond(409, {"error": "Deletion prohibited by test"})

    def do_POST(self):
        self.respond(409, {"error": "Unexpected POST prohibited by test"})

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 19696), Handler).serve_forever()
