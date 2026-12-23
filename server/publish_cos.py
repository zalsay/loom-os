#!/usr/bin/env python3
"""Publish Loom App packages to a static directory or directly to Tencent COS."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

LIMIT = 65536
INDEX = "catalog.json"


def version(text):
    if not isinstance(text, str) or len(text) > 32 or not re.fullmatch(
            r"(0|[1-9][0-9]*)(\.(0|[1-9][0-9]*)){2}", text):
        raise ValueError("expected a version like 1.2.3")
    return tuple(map(int, text.split(".")))


def listing(data):
    if not 0 < len(data) <= LIMIT:
        raise ValueError("App must fit in 64 KiB")
    pkg = json.loads(data.decode("utf-8"))
    m = pkg["manifest"]
    key, name = m["id"], m["name"]
    if len(key) > 80 or not re.fullmatch(r"[a-z][a-z0-9]*(\.[a-z0-9][a-z0-9-]*)+", key):
        raise ValueError("invalid App ID")
    if not name.strip() or len(name.encode()) > 96 or re.search(r"[\x00-\x1f\x7f]", name):
        raise ValueError("invalid App name")
    version(m["version"])
    if not any(f["path"] == m["entry"] and isinstance(f["content"], str) for f in pkg["files"]):
        raise ValueError("missing App entry")
    return dict(id=key, name=name, version=m["version"], size=len(data),
                sha256=hashlib.sha256(data).hexdigest())


class Directory:
    def __init__(self, path):
        path.mkdir(parents=True, exist_ok=True)
        self.path = path

    def catalog(self):
        path = self.path / INDEX
        return path.read_bytes() if path.exists() else None

    def put(self, name, body):
        with tempfile.NamedTemporaryFile(dir=self.path, delete=False) as f:
            tmp = Path(f.name)
            try:
                f.write(body)
                f.close()
                tmp.chmod(0o644)
                tmp.replace(self.path / name)
            finally:
                tmp.unlink(missing_ok=True)


def cos_credentials():
    keys = ("COS_SECRET_ID", "COS_SECRET_KEY", "COS_SESSION_TOKEN")
    values = {}
    path = Path(__file__).resolve().with_name(".env")
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            key, value = key.strip(), value.strip()
            if sep and key in keys:
                if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
                    value = value[1:-1]
                values[key] = value
    secret_id, secret_key, token = (os.getenv(k, values.get(k)) for k in keys)
    if not secret_id or not secret_key:
        raise ValueError("fill COS_SECRET_ID and COS_SECRET_KEY in server/.env or the environment")
    return secret_id, secret_key, token or None


class COS:
    def __init__(self, bucket, region, prefix):
        try:
            from qcloud_cos import CosConfig, CosS3Client
            from qcloud_cos.cos_exception import CosServiceError, CosClientError
        except ImportError as exc:
            raise ValueError("install cos-python-sdk-v5 for direct upload") from exc
        self.service_error, self.client_error = CosServiceError, CosClientError
        secret_id, secret_key, token = cos_credentials()
        config = CosConfig(Region=region, Scheme="https",
                           SecretId=secret_id, SecretKey=secret_key, Token=token)
        self.client = CosS3Client(config)
        self.bucket = bucket
        self.prefix = prefix + "/"

    def catalog(self):
        try:
            result = self.client.get_object(Bucket=self.bucket, Key=self.prefix + INDEX)
            with result["Body"].get_raw_stream() as stream:
                data = stream.read(LIMIT + 1)
            if len(data) > LIMIT or len(data) != len(result["Body"]):
                raise ValueError("invalid catalog length")
            return data
        except self.service_error as error:
            if error.get_status_code() == 404 and error.get_error_code() == "NoSuchKey":
                return None
            raise ValueError(f"COS GET: {error.get_error_code()}") from None
        except self.client_error:
            raise ValueError("COS GET failed") from None

    def put(self, name, body):
        cache = "no-store" if name == INDEX else "public, max-age=31536000, immutable"
        try:
            self.client.put_object(Bucket=self.bucket, Key=self.prefix + name, Body=body,
                                   ContentType="application/json", CacheControl=cache, EnableMD5=True)
        except self.service_error as error:
            raise ValueError(f"COS PUT {name}: {error.get_error_code()}") from None
        except self.client_error:
            raise ValueError(f"COS PUT {name} failed") from None


def publish(store, packages):
    original = store.catalog()
    catalog = json.loads(original) if original is not None else {"schema": 1, "apps": []}
    if catalog["schema"] != 1 or not isinstance(catalog["apps"], list):
        raise ValueError("unsupported catalog")
    entries = {row["id"]: row for row in catalog["apps"]}
    if len(entries) != len(catalog["apps"]):
        raise ValueError("duplicate catalog ID")
    objects = {}
    for data in packages:
        item = listing(data)
        key = item["id"]
        if key in entries:
            prior = entries[key]
            if prior == item:
                continue
            if version(item["version"]) <= version(prior["version"]):
                raise ValueError(f"{key}: increment manifest.version before publishing")
        entries[key] = item
        objects[key] = data
    if not objects:
        return []
    catalog["apps"] = [entries[k] for k in sorted(entries)]
    body = json.dumps(catalog, ensure_ascii=False, separators=(",", ":")).encode()
    if len(entries) > 64 or len(body) > LIMIT:
        raise ValueError("catalog exceeds device limits")
    for key, data in objects.items():
        store.put(entries[key]["sha256"] + ".json", data)
    # Only one publisher per prefix. Detect intervening edits before committing.
    if store.catalog() != original:
        raise ValueError("catalog changed during publication; run again")
    store.put(INDEX, body)
    if store.catalog() != body:
        raise ValueError("catalog readback mismatch")
    return [entries[k] for k in objects]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--out", type=Path, help="write a local store directory")
    dest.add_argument("--cos", action="store_true", help="publish to the store configured in store.json")
    dest.add_argument("--bucket", help="COS bucket name including -APPID")
    parser.add_argument("--region", help="e.g. ap-guangzhou")
    parser.add_argument("--prefix", help="object directory (default: store)")
    parser.add_argument("packages", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        if args.cos:
            if args.region or args.prefix:
                parser.error("use --bucket for a custom target")
            target = json.loads(Path(__file__).with_name("store.json").read_text(encoding="utf-8"))
            args.bucket, args.region, args.prefix = target["bucket"], target["region"], target["prefix"]
        if args.bucket:
            if not args.region or not re.fullmatch(r"[a-z0-9-]+", args.region):
                parser.error("--region is required for COS")
            if not re.fullmatch(r"[a-z0-9-]+-[0-9]+", args.bucket):
                parser.error("include the bucket APPID")
            prefix = (args.prefix or "store").strip("/")
            if not re.fullmatch(r"[\w-]+(/[\w-]+)*", prefix, re.ASCII):
                parser.error("invalid COS prefix")
            address = f"https://{args.bucket}.cos.{args.region}.myqcloud.com/{prefix}"
            if len(address) > 128:
                parser.error("store address exceeds 128 characters")
            store = COS(args.bucket, args.region, prefix)
        else:
            store, address = Directory(args.out), args.out.resolve()
        changes = publish(store, (p.read_bytes() for p in args.packages))
        for item in changes:
            print(f"Published {item['id']} {item['version']}")
        print(f"Store: {address} ({len(changes)} changed)")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
