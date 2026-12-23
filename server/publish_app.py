#!/usr/bin/env python3
"""Publish an existing Loom JSON App package to a store over HTTPS."""
import argparse
import http.client
import json
import os
from pathlib import Path
from urllib.parse import urlsplit


def publish(base, package, token):
    url = urlsplit(base.rstrip("/"))
    if (url.scheme != "https" and not (url.scheme == "http" and url.hostname == "127.0.0.1")) or (
        not url.hostname or url.username is not None or url.query or url.fragment
    ):
        raise ValueError("use an HTTPS store address")
    if not token:
        raise ValueError("set LOOM_APP_PUBLISH_TOKEN")
    conn = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    client = conn(url.hostname, url.port, timeout=25)
    try:
        client.request("POST", url.path + "/publish", package,
                       {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        reply = client.getresponse()
        body = reply.read()
        if reply.status != 201:
            raise ValueError(f"publish failed: HTTP {reply.status} {body[:200].decode(errors='replace')}")
        return json.loads(body)
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store")
    parser.add_argument("package", type=Path)
    args = parser.parse_args()
    try:
        item = publish(args.store, args.package.read_bytes(), os.getenv("LOOM_APP_PUBLISH_TOKEN"))
        print(f"Published {item['id']} {item['version']} ({item['size']} bytes)")
    except (ValueError, OSError, http.client.HTTPException) as exc:
        parser.error(str(exc))
