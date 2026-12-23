"""Keep the local multilingual rebuild alive.

The rebuild scores reviews in chunks and saves progress after each chunk
(%TEMP%\\romelytics_ml_work\\progress.json). It stops when Docker Desktop
closes. This wrapper then:
  1. starts Docker Desktop again (if needed) and waits for the engine,
  2. starts the MySQL container romelytics-mysql-1 and waits until it answers,
  3. runs backend/rebuild_multilingual.py again; it resumes from the last saved chunk,
  4. repeats if the rebuild stops again.

It stops when the rebuild prints "Done in ...".

Run it hidden (it has no window):
  powershell -NoProfile -Command "Start-Process -WindowStyle Hidden -FilePath pythonw -ArgumentList 'C:\\Users\\Eklavya\\Downloads\\romelytics\\scripts\\rebuild_watchdog.py'"
Logs:
  %TEMP%\\romelytics_watchdog.log      wrapper messages
  %TEMP%\\ml_build_watchdog.log        rebuild output
To stop the watchdog: taskkill /F /IM pythonw.exe
"""
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(REPO, "backend")
TEMP = tempfile.gettempdir()
WATCH_LOG = os.path.join(TEMP, "romelytics_watchdog.log")
BUILD_LOG = os.path.join(TEMP, "ml_build_watchdog.log")
PROGRESS = os.path.join(TEMP, "romelytics_ml_work", "progress.json")

CONTAINER = "romelytics-mysql-1"
MYSQL_USER = os.environ.get("ROMELYTICS_DB_USER", "root")
MYSQL_PASSWORD = os.environ.get("ROMELYTICS_DB_PASSWORD", "YourNewPassword")
DOCKER_DESKTOP = r"C:\Program Files\Docker\Docker\Docker Desktop.exe"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

POLL_SECONDS = 20
STALL_SECONDS = 45 * 60  # no new rebuild output for this long -> restart it


def log(message):
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {message}"
    print(line, flush=True)
    with open(WATCH_LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run(cmd, timeout=30):
    try:
        return subprocess.run(
            cmd, capture_output=True, text=True, timeout=30 if timeout is None else timeout
        )
    except (subprocess.TimeoutExpired, OSError):
        return None


def docker_ok():
    result = run(["docker", "version", "--format", "{{.Server.Version}}"], timeout=20)
    return bool(result and result.returncode == 0 and result.stdout.strip())


def docker_desktop_running():
    result = run(["tasklist", "/FI", "IMAGENAME eq Docker Desktop.exe"], timeout=20)
    return bool(result and "Docker Desktop.exe" in result.stdout)


def wait_for_docker():
    """Start Docker Desktop if needed. Wait until the Docker engine answers."""
    told = False
    while not docker_ok():
        if not docker_desktop_running():
            if not os.path.exists(DOCKER_DESKTOP):
                log(f"Docker Desktop not found at {DOCKER_DESKTOP}")
            else:
                log("Docker Desktop is not running. Starting it...")
                try:
                    subprocess.Popen([DOCKER_DESKTOP])
                except OSError as exc:
                    log(f"Could not start Docker Desktop: {exc}")
            told = False
        elif not told:
            log("Docker Desktop is open. Waiting for the Docker engine...")
            told = True
        time.sleep(10)
    log("Docker engine is ready.")


def mysql_ready():
    result = run(
        ["docker", "exec", CONTAINER, "mysql", f"-u{MYSQL_USER}", f"-p{MYSQL_PASSWORD}",
         "-e", "SELECT 1"],
        timeout=25,
    )
    return bool(result and result.returncode == 0)


def wait_for_mysql():
    """Start the MySQL container if needed. Wait until it answers and local_infile is ON."""
    told = False
    while True:
        wait_for_docker()
        run(["docker", "start", CONTAINER], timeout=90)
        deadline = time.time() + 120
        while time.time() < deadline and docker_ok() and not mysql_ready():
            if not told:
                log(f"Waiting for MySQL container {CONTAINER}...")
                told = True
            time.sleep(5)
        if docker_ok() and mysql_ready():
            break
        log("Docker or MySQL stopped again. Going back to waiting.")
        time.sleep(10)
    # Make sure bulk load still works (reviews load with LOAD DATA LOCAL INFILE).
    run(["docker", "exec", CONTAINER, "mysql", f"-u{MYSQL_USER}", f"-p{MYSQL_PASSWORD}",
         "-e", "SET GLOBAL local_infile=1"], timeout=25)
    check = run(["docker", "exec", CONTAINER, "mysql", f"-u{MYSQL_USER}", f"-p{MYSQL_PASSWORD}",
                 "-e", "SHOW GLOBAL VARIABLES LIKE 'local_infile'"], timeout=25)
    state = "ON" if check and "ON" in check.stdout else "UNKNOWN"
    log(f"MySQL is ready. local_infile={state}.")


def log_size():
    try:
        return os.path.getsize(BUILD_LOG)
    except OSError:
        return 0


def scored_rows():
    try:
        with open(PROGRESS, "r", encoding="utf-8") as fh:
            text = fh.read()
        key = '"rows_scored": '
        pos = text.find(key)
        if pos < 0:
            return "?"
        end = pos + len(key)
        while end < len(text) and text[end].isdigit():
            end += 1
        return text[pos + len(key):end]
    except OSError:
        return "?"


def kill_tree(pid):
    run(["taskkill", "/F", "/T", "/PID", str(pid)], timeout=30)


def run_rebuild():
    """Run the rebuild and watch it. Returns True when it reports 'Done in ...'."""
    env = os.environ.copy()
    env.update({
        "ROMELYTICS_DB_PORT": "3307",
        "PYTHONUNBUFFERED": "1",
        "ML_MODEL_SESSIONS": "3",
        "ML_MODEL_THREADS": "2",
        "ML_MODEL_INTER": "1",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    })
    python = sys.executable
    if python.lower().endswith("pythonw.exe"):
        alternative = python[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(alternative):
            python = alternative
    log(f"Starting rebuild. rows_scored={scored_rows()}.")
    with open(BUILD_LOG, "ab") as out:
        out.write(f"\n===== {datetime.now().isoformat(timespec='seconds')} =====\n".encode())
        out.flush()
        proc = subprocess.Popen(
            [python, "rebuild_multilingual.py"],
            cwd=BACKEND, env=env, stdin=subprocess.DEVNULL,
            stdout=out, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
        )
        last_size = log_size()
        last_change = time.time()
        while True:
            time.sleep(POLL_SECONDS)
            code = proc.poll()
            size = log_size()
            if size != last_size:
                last_size = size
                last_change = time.time()
            if code is not None:
                log(f"Rebuild stopped with exit code {code}. rows_scored={scored_rows()}.")
                break
            if not docker_ok():
                log("Docker engine closed. Stopping the rebuild and waiting for Docker...")
                kill_tree(proc.pid)
                proc.wait()
                log(f"Rebuild stopped. rows_scored={scored_rows()}.")
                break
            if time.time() - last_change > STALL_SECONDS:
                log(f"No rebuild output for {STALL_SECONDS // 60} min. Restarting it.")
                kill_tree(proc.pid)
                proc.wait()
                log(f"Rebuild stopped. rows_scored={scored_rows()}.")
                break
    with open(BUILD_LOG, "rb") as fh:
        fh.seek(max(0, os.path.getsize(BUILD_LOG) - 4000))
        tail = fh.read().decode("utf-8", "replace")
    return "Done in " in tail and tail.rstrip().splitlines()[-1].startswith("Done in ")


def main():
    log("Watchdog started.")
    restarts = 0
    while True:
        wait_for_mysql()
        if run_rebuild():
            log(f"Rebuild finished. rows_scored={scored_rows()}.")
            return
        restarts += 1
        log(f"Restart number {restarts} in {POLL_SECONDS} s.")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
