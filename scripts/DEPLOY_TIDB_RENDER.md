# Deploy RomeLytics on TiDB Cloud + Render

This guide prepares the new multilingual database (`romelytics_ml`) and a free Render web service.
The live Railway site is not changed by these steps.
Do not push to GitHub `main` until the data is ready and you approve the switch.

## What is ready

- `backend/config.py` reads `ROMELYTICS_DB_SSL` (true/false) and `ROMELYTICS_DB_SSL_CA`.
  TLS turns on by itself when the host ends with `tidbcloud.com`.
- `backend/app.py` and `backend/rebuild_multilingual.py` pass TLS to MySQL when `MYSQL_SSL` is on.
- `requirements.txt` includes `langdetect`.
- `render.yaml` is the Render Blueprint for the service.
- `scripts/migrate_to_tidb.py` copies `romelytics_ml` from local MySQL to TiDB Cloud.
- `scripts/render_setup.py` creates or updates the Render service and its env vars.

## Before you start

1. Wait until the local rebuild finishes.
   The log must show the final report and `Done in ... h`.
2. Check the local database. Docker MySQL must be running on port 3307.
3. Keep `.env.tidb` private. It holds the TiDB password.
   Set `RENDER_API_KEY` in your shell only. Do not save it in the repo.

## Step 1: Check connections and data

```
python scripts/migrate_to_tidb.py --check
```

You should see both versions and `PREFLIGHT: READY`.
If it says `NOT READY`, the rebuild aggregates are not finished yet. Wait and run again.

## Step 2: Test the copy plan

```
python scripts/migrate_to_tidb.py
```

This shows the tables and batch sizes. It writes nothing.

## Step 3: Copy data to TiDB Cloud

```
python scripts/migrate_to_tidb.py --yes
```

- The script creates schema `romelytics_ml` in TiDB. The old schema `romelytics` stays as it is.
- It copies in batches and saves progress in `%TEMP%\romelytics_tidb_migration_state.json`.
- If it stops, run the same command again. It continues from the saved point.
- The `reviews` table has no primary key. That table is cut and copied again from the start
  if it stops partway.
- Indexes are added after each table is loaded.
- `review_sentiment` has about 2.5 million rows. This step can take a long time.

When it finishes, it compares row counts. Run the check again any time:

```
python scripts/migrate_to_tidb.py --verify-only
```

TiDB Cloud Starter storage can be tight when the old schema and the new schema are both loaded.
If the copy fails on storage, delete the old `romelytics` schema in TiDB only after you approve it.

## Step 4: Preview the Render plan

```
python scripts/render_setup.py --dry-run
```

This prints the service settings and env var keys. The password is masked.

## Step 5: Create the Render service (later, after you approve)

Set the API key for this shell only:

```
export RENDER_API_KEY=...   # Git Bash on Windows
```

Then run:

```
python scripts/render_setup.py --apply
```

- If a service named `romelytics` exists, the script updates its env vars.
- If not, it creates a free Docker web service in Singapore.
- `autoDeployTrigger` is `off`. A push to `main` does not deploy by itself.
- The service needs `main` to hold the new code (`backend/app.py`, `sentiment_engine_v2.py`,
  `language_detect.py`, `model_sentiment.py`, `frontend/app.js`, the lexicon CSV).
  That push will deploy Railway too. Do it only when you are ready to switch.

Start the first deploy:

```
python scripts/render_setup.py --apply --trigger-deploy
```

Or use the Render dashboard: select the service and click **Manual Deploy**.

## Notes

- Render free services spin down after about 15 minutes without traffic.
  The first request after that is slow.
- TiDB Cloud needs TLS. The app turns it on for `tidbcloud.com` hosts.
- Do not commit `.env.tidb`, `.env`, or any password.
- Railway stays live and untouched until you decide to switch.
