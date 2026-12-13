"""Smoke test for the admin API on a running deployment. Standard library only.

    python scripts/smoke_admin.py https://sublimer.app
    ADMIN_TOKEN=<jwt> python scripts/smoke_admin.py https://sublimer.app
    NONADMIN_TOKEN=<jwt> ADMIN_TOKEN=<jwt> python scripts/smoke_admin.py http://localhost:8000

Without tokens it proves outsiders are turned away. ADMIN_TOKEN is a 15-minute
backend JWT of an admin (copy it from the browser network tab; never commit it).
Only GET requests are sent, so nothing is changed. Exit code 1 if any check fails.
"""

import json
import os
import sys
import urllib.error
import urllib.request
import uuid

READ_PATHS = [
    "/me", "/overview", "/users", f"/users/{uuid.uuid4()}", "/jobs", "/activity", "/health",
    "/storage", "/waiting-list", "/audit",
]
FORBIDDEN_KEYS = {"object_key", "bucket_name", "options", "token", "secret", "signed", "url"}
failures: list[str] = []


def call(base: str, path: str, token: str | None = None) -> tuple[int, dict, object]:
    request = urllib.request.Request(f"{base}/api/v1/admin{path}")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, dict(response.headers), json.load(response)
    except urllib.error.HTTPError as err:
        try:
            body = json.load(err)
        except Exception:
            body = None
        return err.code, dict(err.headers), body


def check(ok: bool, message: str) -> None:
    print(("PASS  " if ok else "FAIL  ") + message)
    if not ok:
        failures.append(message)


def keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from keys(v)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    base = sys.argv[1].rstrip("/")
    admin, outsider = os.environ.get("ADMIN_TOKEN"), os.environ.get("NONADMIN_TOKEN")

    for path in READ_PATHS:
        status, _, _ = call(base, path)
        check(status in (401, 404), f"no token -> {status} on {path}")
        status, _, _ = call(base, path, "not-a-real-token")
        check(status in (401, 404), f"bad token -> {status} on {path}")

    if outsider:
        for path in READ_PATHS:
            status, _, _ = call(base, path, outsider)
            check(status == 404, f"non-admin token -> {status} on {path} (want 404)")

    if admin:
        status, headers, body = call(base, "/me", admin)
        check(status == 200 and isinstance(body, dict), f"/me with admin token -> {status}")
        role = body.get("role") if isinstance(body, dict) else None
        print(f"      signed in as {role}")
        for path in READ_PATHS[1:]:
            if path.startswith("/users/"):
                continue
            status, headers, body = call(base, path, admin)
            if path == "/audit" and role != "super_admin":
                check(status == 404, f"{path} hidden from plain admins -> {status}")
                continue
            check(status == 200, f"{path} -> {status}")
            check(headers.get("Cache-Control", "").lower() == "no-store", f"{path} is no-store")
            leaked = {k for k in keys(body) if k.lower() in FORBIDDEN_KEYS}
            check(not leaked, f"{path} exposes no storage details {sorted(leaked) or ''}")
        status, _, body = call(base, "/users?page_size=101", admin)
        check(status == 422, f"page size over 100 is rejected -> {status}")
        status, _, body = call(base, "/users?sort=password", admin)
        check(status == 422, f"unknown sort column is rejected -> {status}")
        status, _, body = call(base, "/storage", admin)
        if status == 200 and isinstance(body, dict):
            print(f"      storage: {body.get('used_bytes')} used of {body.get('capacity_bytes')} ({body.get('used_source')})")
    else:
        print("      (set ADMIN_TOKEN to also check the signed-in admin responses)")

    print(f"\n{len(failures)} failure(s)" if failures else "\nAll checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
