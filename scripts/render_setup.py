"""Create or update the RomeLytics service on Render and set its env vars.

Env vars come from repo .env.tidb (TIDB_HOST, TIDB_PORT, TIDB_USER, TIDB_PASSWORD).
The Render API key must be in the environment variable RENDER_API_KEY.
The password is never printed.

Usage:
  python scripts/render_setup.py --dry-run     # show the plan, no API calls
  python scripts/render_setup.py --apply       # create service (if missing) and set env vars
  python scripts/render_setup.py --apply --trigger-deploy
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_TIDB = ROOT / ".env.tidb"
API = "https://api.render.com/v1"


def read_env_file(path):
    data = {}
    if not path.exists():
        return data
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def api(method, path, key, body=None):
    url = API + path
    data = None
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:1000]
        raise RuntimeError(f"Render API {method} {path} failed: {exc.code} {detail}") from None


def main():
    ap = argparse.ArgumentParser(description="Set up RomeLytics on Render.")
    ap.add_argument("--dry-run", action="store_true", help="Print the plan only (default).")
    ap.add_argument("--apply", action="store_true", help="Call the Render API.")
    ap.add_argument("--trigger-deploy", action="store_true", help="Start a deploy after setup.")
    ap.add_argument("--name", default="romelytics")
    ap.add_argument("--repo", default="https://github.com/eklavyasinghijs-rgb/romelytics.git")
    ap.add_argument("--branch", default="main")
    ap.add_argument("--plan", default="free")
    ap.add_argument("--region", default="singapore")
    ap.add_argument("--db-name", default="romelytics_ml")
    args = ap.parse_args()

    apply = args.apply and not args.dry_run
    tidb = read_env_file(ENV_TIDB)
    for key in ("TIDB_HOST", "TIDB_USER", "TIDB_PASSWORD"):
        if not tidb.get(key):
            print(f"STOP: {key} is missing in {ENV_TIDB}")
            return 1

    env_vars = [
        {"key": "ROMELYTICS_DB_HOST", "value": tidb["TIDB_HOST"]},
        {"key": "ROMELYTICS_DB_PORT", "value": str(tidb.get("TIDB_PORT", "4000"))},
        {"key": "ROMELYTICS_DB_USER", "value": tidb["TIDB_USER"]},
        {"key": "ROMELYTICS_DB_PASSWORD", "value": tidb["TIDB_PASSWORD"]},
        {"key": "ROMELYTICS_DB_NAME", "value": args.db_name},
        {"key": "ROMELYTICS_DB_SSL", "value": "true"},
    ]
    shown = [
        {"key": v["key"], "value": "***" if "PASSWORD" in v["key"] else v["value"]}
        for v in env_vars
    ]
    service_body = {
        "type": "web_service",
        "name": args.name,
        "repo": args.repo,
        "branch": args.branch,
        "autoDeployTrigger": "off",
        "envVars": env_vars,
        "serviceDetails": {
            "runtime": "docker",
            "plan": args.plan,
            "region": args.region,
            "healthCheckPath": "/api/health",
            "envSpecificDetails": {
                "dockerfilePath": "./Dockerfile",
                "dockerContext": ".",
            },
        },
    }
    print(f"Service: {args.name} ({args.repo}, branch {args.branch}, {args.plan}, {args.region})")
    print("Env vars:")
    for v in shown:
        print(f"  {v['key']}={v['value']}")
    print("autoDeployTrigger=off (a push to main will not deploy by itself)")

    key = os.environ.get("RENDER_API_KEY", "").strip()
    if not apply:
        if not key:
            print("\nRENDER_API_KEY is not set. Showing the plan only.")
        else:
            print("\nDry run. Add --apply to call the Render API.")
        return 0
    if not key:
        print("STOP: set RENDER_API_KEY in the environment first.")
        return 1

    owners = api("GET", "/owners?limit=1", key)
    if not owners:
        print("STOP: no Render owner found for this API key.")
        return 1
    first = owners[0]
    owner_id = (first.get("owner") or first).get("id")
    print(f"Owner id: {owner_id}")

    q = urllib.parse.urlencode({"name": args.name, "limit": 20})
    services = api("GET", f"/services?{q}", key) or []
    found = None
    for item in services:
        svc = item.get("service", item)
        if svc.get("name") == args.name:
            found = svc
            break

    if found:
        sid = found["id"]
        print(f"Service exists: {sid}. Updating env vars...")
        api("PUT", f"/services/{sid}/env-vars", key, env_vars)
        print("Env vars updated.")
        if args.plan and found.get("serviceDetails", {}).get("plan") != args.plan:
            try:
                api("PATCH", f"/services/{sid}", key, {"serviceDetails": {"plan": args.plan}})
                print(f"Plan set to {args.plan}.")
            except Exception as exc:
                print(f"Note: could not change plan: {exc}")
    else:
        print("Service not found. Creating it...")
        body = dict(service_body, ownerId=owner_id)
        created = api("POST", "/services", key, body)
        svc = (created or {}).get("service", created) if isinstance(created, dict) else {}
        sid = svc.get("id") if isinstance(svc, dict) else None
        print(f"Service created: {sid}")

    if args.trigger_deploy and sid:
        api("POST", f"/services/{sid}/deploys", key, {})
        print("Deploy triggered.")
    elif sid:
        print("No deploy started. Add --trigger-deploy to start one, or deploy from the Render dashboard.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
