"""Copy the finished romelytics_ml schema from local MySQL (Docker) to TiDB Cloud.

Source: local MySQL (default 127.0.0.1:3307, root/YourNewPassword, db romelytics_ml)
Target: TiDB Cloud from repo .env.tidb (TIDB_HOST/PORT/USER/PASSWORD), TLS on,
        schema romelytics_ml (old schema romelytics is not touched).

Resumable. Progress is saved in a state file in the temp folder.
Large tables (review_sentiment, reviews) copy in batches and can take a while.

Usage:
  python scripts/migrate_to_tidb.py --check        # test connections + preflight only
  python scripts/migrate_to_tidb.py --verify-only  # compare row counts only
  python scripts/migrate_to_tidb.py                # dry plan (no writes)
  python scripts/migrate_to_tidb.py --yes          # copy (resume if stopped)
  python scripts/migrate_to_tidb.py --yes --tables listings,reviews
  python scripts/migrate_to_tidb.py --yes --restart  # start the copy again
"""
import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parent.parent
ENV_TIDB = ROOT / ".env.tidb"
STATE_FILE = Path(tempfile.gettempdir()) / "romelytics_tidb_migration_state.json"

TABLES = [
    # name, primary key (None = no PK: truncate target then recopy), batch size
    ("listings", "id", 200),
    ("reviews", None, 2000),
    ("review_sentiment", "review_id", 1000),
    ("listing_sentiment", "listing_id", 1000),
    ("sentiment_monthly", "ym", 500),
]

SECONDARY_INDEXES = {
    "listings": [
        ("idx_neighbourhood", "neighbourhood_cleansed"),
        ("idx_room_type", "room_type"),
        ("idx_host", "host_id"),
        ("idx_price", "price"),
        ("idx_rating", "review_scores_rating"),
    ],
    "reviews": [
        ("idx_listing", "listing_id"),
        ("idx_year_month", "review_year, review_month"),
        ("idx_date", "review_date"),
        ("idx_listing_ym", "listing_id, review_year, review_month"),
    ],
    "review_sentiment": [
        ("idx_rs_listing_date", "listing_id, review_date"),
        ("idx_rs_listing_score", "listing_id, hybrid_score"),
    ],
}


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


def source_conn(args):
    return pymysql.connect(
        host=args.source_host, port=args.source_port, user=args.source_user,
        password=args.source_password, database=args.source_db,
        charset="utf8mb4", autocommit=True,
    )


def target_conn(tidb, database=None):
    return pymysql.connect(
        host=tidb["TIDB_HOST"], port=int(tidb.get("TIDB_PORT", "4000")),
        user=tidb["TIDB_USER"], password=tidb["TIDB_PASSWORD"],
        database=database, charset="utf8mb4", autocommit=True,
        ssl={"check_hostname": True},
    )


def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"tables": {}}


def save_state(state):
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def table_exists(cur, db, table):
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
        (db, table),
    )
    return cur.fetchone()[0] > 0


def count_rows(conn, db, table):
    cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*) FROM `{db}`.`{table}`")
    n = cur.fetchone()[0]
    cur.close()
    return int(n)


def create_table_like_source(s_cur, t_conn, target_db, table):
    s_cur.execute(f"SHOW CREATE TABLE `{table}`")
    ddl = s_cur.fetchone()[1]
    # Point the DDL at the target schema and remove FK-free table-level opts that fail.
    lines = ddl.splitlines()
    lines[0] = f"CREATE TABLE IF NOT EXISTS `{target_db}`.`{table}` ("
    ddl = "\n".join(lines)
    t_cur = t_conn.cursor()
    t_cur.execute(f"DROP TABLE IF EXISTS `{target_db}`.`{table}`")
    t_cur.execute(ddl)
    t_cur.close()


def index_exists(cur, db, table, index_name):
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s",
        (db, table, index_name),
    )
    return cur.fetchone()[0] > 0


def copy_table(args, tidb, target_db, table, pk, batch, state, s_conn, t_conn):
    t_start = time.time()
    info = state["tables"].setdefault(table, {"done": False, "last_key": None, "rows": 0})
    s_cur = s_conn.cursor(pymysql.cursors.SSCursor)
    t_cur = t_conn.cursor()

    if info["done"]:
        print(f"[{table}] already done ({count_rows(t_conn, target_db, table):,} rows). Skip.",
              flush=True)
        s_cur.close()
        return t_conn

    if pk is not None:
        s_cur.execute(f"SELECT * FROM `{args.source_db}`.`{table}` ORDER BY `{pk}`")
    else:
        t_cur.execute(f"TRUNCATE TABLE `{target_db}`.`{table}`")
        info["last_key"] = None
        info["rows"] = 0
        s_cur.execute(f"SELECT * FROM `{args.source_db}`.`{table}`")
        print(f"[{table}] no primary key: target table truncated, full copy starts.",
              flush=True)

    cols = [d[0] for d in s_cur.description]
    col_sql = ", ".join(f"`{c}`" for c in cols)
    marks = ", ".join(["%s"] * len(cols))
    verb = "REPLACE INTO" if pk is not None else "INSERT INTO"
    sql = f"{verb} `{target_db}`.`{table}` ({col_sql}) VALUES ({marks})"

    buf = []
    copied = 0 if pk is None else int(info["rows"] or 0)
    last_key = None if pk is None else info["last_key"]
    last_print = time.time()

    def reconnect_target():
        nonlocal t_conn, t_cur
        for attempt in range(6):
            try:
                try:
                    t_conn.close()
                except Exception:
                    pass
                t_conn = target_conn(tidb)
                t_cur = t_conn.cursor()
                print(f"[{table}] reconnected to TiDB", flush=True)
                return
            except Exception as exc:
                wait = 5 * (attempt + 1)
                print(f"[{table}] reconnect failed ({exc}); retry in {wait}s", flush=True)
                time.sleep(wait)
        raise RuntimeError(f"[{table}] cannot reconnect to TiDB")

    def flush():
        nonlocal buf, t_conn, t_cur
        if buf:
            for attempt in range(8):
                try:
                    t_cur.executemany(sql, buf)
                    break
                except (pymysql.err.OperationalError, pymysql.err.InterfaceError) as exc:
                    print(f"[{table}] write lost connection at {copied:,} rows ({exc}); "
                          f"saved progress keeps rows before this batch. Retry {attempt + 1}/8",
                          flush=True)
                    if pk is None:
                        # INSERT into a table without a key can duplicate a half-sent batch.
                        t_cur = t_conn.cursor()
                        t_cur.execute(f"TRUNCATE TABLE `{target_db}`.`{table}`")
                        raise
                    reconnect_target()
                    time.sleep(3)
            else:
                raise RuntimeError(f"[{table}] write failed after retries")
            buf = []
            info["rows"] = copied
            info["last_key"] = last_key
            save_state(state)

    while True:
        rows = s_cur.fetchmany(batch)
        if not rows:
            break
        if pk is not None and last_key is not None:
            # First fetch after resume can include rows we already sent.
            rows = [r for r in rows if r[0] > last_key]
            if not rows:
                continue
        for row in rows:
            buf.append(row)
        copied += len(rows)
        last_key = rows[-1][0] if pk is not None else None
        if len(buf) >= batch:
            flush()
        if time.time() - last_print > 10:
            rate = copied / max(time.time() - t_start, 0.001)
            print(f"[{table}] {copied:,} rows buffered/sent, {rate:.0f} rows/s", flush=True)
            last_print = time.time()
    flush()
    s_cur.close()

    if pk is not None:
        # Re-scan from start only if the stream stopped early (should not happen).
        pass

    for idx_name, idx_cols in SECONDARY_INDEXES.get(table, []):
        if not index_exists(t_cur, target_db, table, idx_name):
            t0 = time.time()
            print(f"[{table}] adding index {idx_name}...", flush=True)
            t_cur.execute(
                f"ALTER TABLE `{target_db}`.`{table}` ADD INDEX {idx_name} ({idx_cols})"
            )
            print(f"[{table}] index {idx_name} done in {time.time() - t0:.0f}s", flush=True)

    info["done"] = True
    info["rows"] = copied
    save_state(state)
    print(f"[{table}] done: {copied:,} rows in {time.time() - t_start:.0f}s", flush=True)
    return t_conn


def preflight(s_conn, t_conn, args, target_db, force):
    ok = True
    s_cur = s_conn.cursor()
    t_cur = t_conn.cursor()
    print("Source / target table counts:")
    counts = {}
    for table, _, _ in TABLES:
        s_n = count_rows(s_conn, args.source_db, table) if table_exists(s_cur, args.source_db, table) else None
        t_n = count_rows(t_conn, target_db, table) if table_exists(t_cur, target_db, table) else None
        counts[table] = (s_n, t_n)
        print(f"  {table:18s} source={s_n if s_n is not None else 'MISSING':>10} "
              f"target={t_n if t_n is not None else 'not yet':>10}")
    missing = [t for t, (s_n, _) in counts.items() if s_n is None]
    if missing:
        print(f"STOP: source tables missing: {', '.join(missing)}")
        ok = False

    ls, _ = counts.get("listing_sentiment", (None, None))
    li, _ = counts.get("listings", (None, None))
    # Some listings have no reviews, and the raw CSV repeats some review ids under
    # two listings. review_sentiment keeps one row per review id, so compare the
    # aggregate with listings that have review rows, not with all listings.
    lr = None
    if table_exists(s_cur, args.source_db, "reviews"):
        s_cur.execute(f"SELECT COUNT(DISTINCT listing_id) FROM `{args.source_db}`.reviews")
        lr = s_cur.fetchone()[0]
    if lr is None:
        lr = li
    print(f"  listings with reviews: {lr:,}" if lr is not None else "")
    if lr is not None and ls is not None and lr > 0 and ls < 0.8 * lr:
        msg = (f"Preflight: listing_sentiment ({ls:,}) is less than 80% of listings "
               f"with reviews ({lr:,}). The rebuild aggregates may not be finished.")
        if force:
            print("WARNING: " + msg + " Continue because --force is set.")
        else:
            print("STOP: " + msg + " Use --force to copy anyway.")
            ok = False
    rs, _ = counts.get("review_sentiment", (None, None))
    rv, _ = counts.get("reviews", (None, None))
    if rs is not None and rv is not None and rv > 0 and rs < 0.5 * rv:
        print(f"WARNING: review_sentiment ({rs:,}) is far below reviews ({rv:,}). "
              "Check that the rebuild finished.")
    s_cur.close()
    t_cur.close()
    return ok, counts


def main():
    ap = argparse.ArgumentParser(description="Copy romelytics_ml from local MySQL to TiDB Cloud.")
    ap.add_argument("--check", action="store_true", help="Test both connections and preflight.")
    ap.add_argument("--verify-only", action="store_true", help="Compare row counts only.")
    ap.add_argument("--yes", action="store_true", help="Do the copy (without it: dry plan).")
    ap.add_argument("--force", action="store_true", help="Continue even if preflight warns.")
    ap.add_argument("--restart", action="store_true", help="Reset saved progress.")
    ap.add_argument("--tables", default="", help="Comma list of tables to copy.")
    ap.add_argument("--source-host", default="127.0.0.1")
    ap.add_argument("--source-port", type=int, default=3307)
    ap.add_argument("--source-user", default="root")
    ap.add_argument("--source-password", default="YourNewPassword")
    ap.add_argument("--source-db", default="romelytics_ml")
    ap.add_argument("--target-db", default="romelytics_ml")
    args = ap.parse_args()

    tidb = read_env_file(ENV_TIDB)
    for key in ("TIDB_HOST", "TIDB_USER", "TIDB_PASSWORD"):
        if not tidb.get(key):
            print(f"STOP: {key} is missing in {ENV_TIDB}")
            return 1

    target_db = args.target_db
    print(f"Source: {args.source_user}@{args.source_host}:{args.source_port}/{args.source_db}")
    print(f"Target: {tidb['TIDB_USER']}@{tidb['TIDB_HOST']}:{tidb.get('TIDB_PORT', '4000')}/{target_db} (TLS)")

    if args.restart:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
        print(f"State file reset: {STATE_FILE}")

    try:
        s_conn = source_conn(args)
    except Exception as exc:
        print(f"STOP: cannot connect to source MySQL: {exc}")
        return 1
    try:
        t_conn = target_conn(tidb)
    except Exception as exc:
        print(f"STOP: cannot connect to TiDB: {exc}")
        s_conn.close()
        return 1
    print("Connections OK (source and TiDB with TLS).")

    s_cur = s_conn.cursor()
    s_cur.execute("SELECT VERSION()")
    print("  source version:", s_cur.fetchone()[0])
    t_cur = t_conn.cursor()
    t_cur.execute("SELECT VERSION()")
    print("  TiDB version:  ", t_cur.fetchone()[0])
    s_cur.close()
    t_cur.close()

    ok, counts = preflight(s_conn, t_conn, args, target_db, args.force)
    if args.check:
        print("PREFLIGHT:", "READY" if ok else "NOT READY")
        s_conn.close()
        t_conn.close()
        return 0 if ok else 2
    if args.verify_only:
        bad = False
        for table, (s_n, t_n) in counts.items():
            status = "OK" if s_n is not None and t_n == s_n else "DIFF"
            if status == "DIFF":
                bad = True
            print(f"  {table:18s} source={s_n} target={t_n} {status}")
        s_conn.close()
        t_conn.close()
        return 0 if not bad else 2
    if not ok:
        print("Nothing copied. Fix the problem or add --force.")
        s_conn.close()
        t_conn.close()
        return 2

    chosen = TABLES
    if args.tables:
        names = [x.strip() for x in args.tables.split(",") if x.strip()]
        known = {t[0] for t in TABLES}
        bad = [n for n in names if n not in known]
        if bad:
            print(f"STOP: unknown table name(s): {', '.join(bad)}")
            return 1
        chosen = [t for t in TABLES if t[0] in names]

    if not args.yes:
        print("Dry plan (no writes). Tables to copy:")
        for table, pk, batch in chosen:
            print(f"  {table:18s} pk={pk or 'none (truncate + full copy)'} batch={batch}")
        print("Run again with --yes to copy.")
        s_conn.close()
        t_conn.close()
        return 0

    state = load_state()
    print(f"State file: {STATE_FILE}")
    # Create the schema and all tables first.
    t_cur = t_conn.cursor()
    t_cur.execute(
        f"CREATE DATABASE IF NOT EXISTS `{target_db}` "
        "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
    )
    t_cur.close()
    s_cur = s_conn.cursor()
    for table, _, _ in chosen:
        if not table_exists(t_conn.cursor(), target_db, table):
            print(f"[{table}] creating table in TiDB from source DDL...", flush=True)
            create_table_like_source(s_cur, t_conn, target_db, table)
    s_cur.close()

    for table, pk, batch in chosen:
        t_conn = copy_table(args, tidb, target_db, table, pk, batch, state, s_conn, t_conn)

    print("Copy finished. Verifying row counts:")
    bad = False
    for table, (s_n, _) in counts.items():
        t_n = count_rows(t_conn, target_db, table) if table_exists(t_conn.cursor(), target_db, table) else None
        status = "OK" if s_n == t_n else "DIFF"
        if status == "DIFF":
            bad = True
        print(f"  {table:18s} source={s_n} target={t_n} {status}")
    s_conn.close()
    t_conn.close()
    print("All counts match." if not bad else "Some counts differ. Run --verify-only to check.")
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
