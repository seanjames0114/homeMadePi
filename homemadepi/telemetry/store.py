"""The SQLite table behind Insights. Events are queued, then saved by a background thread."""
import atexit
import queue
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

COLUMNS = ("ts", "kind", "name", "service", "ok", "status", "ms", "message", "detail",
           "page", "role", "visitor", "tokens_in", "tokens_out", "cost")
FLUSH_SECS = 5
CLEANUP_SECS = 3600

_queue: queue.Queue = queue.Queue(maxsize=20000)
_db_lock = threading.Lock()
_db_path: Path | None = None
_retention_days = 30
_writer: threading.Thread | None = None


def open_database(path: str | Path, retention_days: int) -> None:
    """Create the table if needed, and start saving to it."""
    global _db_path, _retention_days, _writer
    _db_path, _retention_days = Path(path), retention_days
    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(f"CREATE TABLE IF NOT EXISTS events ({', '.join(COLUMNS)})")
        db.execute("CREATE INDEX IF NOT EXISTS events_kind_ts ON events (kind, ts)")
    if _writer is None:
        _writer = threading.Thread(target=_write_forever, name="insights", daemon=True)
        _writer.start()
        atexit.register(flush)


def retention_days() -> int:
    return _retention_days


@contextmanager
def connect():
    db = sqlite3.connect(_db_path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def enqueue(row: dict) -> None:
    try:
        _queue.put_nowait(tuple(row[column] for column in COLUMNS))
    except queue.Full:
        pass  # never let tracking slow down or break the dashboard


def flush() -> None:
    """Save everything that is waiting in the queue."""
    with _db_lock:
        rows = []
        while True:
            try:
                rows.append(_queue.get_nowait())
            except queue.Empty:
                break
        if rows:
            with connect() as db:
                db.executemany(f"INSERT INTO events VALUES ({','.join('?' * len(COLUMNS))})", rows)


def _delete_old_events() -> None:
    with _db_lock, connect() as db:
        db.execute("DELETE FROM events WHERE ts < ?", (time.time() - _retention_days * 86400,))


def _write_forever() -> None:
    next_cleanup = 0.0
    while True:
        try:
            flush()
            if time.time() > next_cleanup:
                next_cleanup = time.time() + CLEANUP_SECS
                _delete_old_events()
        except Exception as exc:
            print(f"Insights could not save: {exc}")
        time.sleep(FLUSH_SECS)
