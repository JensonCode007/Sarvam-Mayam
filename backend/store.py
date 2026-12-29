"""Video jobs in SQLite, so the queue and ownership survive a restart."""
import json
import sqlite3
import time
from threading import RLock

DONE = ("ready", "failed")
MAX_ATTEMPTS = 3
TABLE = """CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, mode TEXT NOT NULL, language TEXT NOT NULL,
  instruction TEXT NOT NULL, key TEXT, title TEXT NOT NULL, created REAL NOT NULL,
  stage TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT, scenes TEXT,
  deleted INTEGER NOT NULL DEFAULT 0, stored INTEGER NOT NULL DEFAULT 0)"""


class Store:
    def __init__(self, root):
        root.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self.db = sqlite3.connect(root / "mayam.db", check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(TABLE)
        if "stored" not in [row["name"] for row in self.db.execute("PRAGMA table_info(jobs)")]:
            self.db.execute("ALTER TABLE jobs ADD COLUMN stored INTEGER NOT NULL DEFAULT 0")

    def close(self):
        with self.lock:
            self.db.close()

    def query(self, sql, *values):
        with self.lock:
            return [dict(row) for row in self.db.execute(sql, values).fetchall()]

    def add(self, uid, owner, mode, language, instruction, key, title, created=None,
            stage="queued", error=None, scenes=None):
        self.query("INSERT OR IGNORE INTO jobs (id,owner,mode,language,instruction,key,title,created,"
                   "stage,error,scenes) VALUES (?,?,?,?,?,?,?,?,?,?,?)", uid, owner, mode, language,
                   instruction, key, title, created or time.time(), stage, error,
                   json.dumps(scenes, ensure_ascii=False) if scenes else None)

    def get(self, uid, owner):
        """Another user's video looks the same as one that does not exist."""
        rows = self.query("SELECT * FROM jobs WHERE id=? AND owner=? AND deleted=0", uid, owner)
        return rows[0] if rows else None

    def list(self, owner):
        return self.query("SELECT id,title,language,mode,stage,created,error FROM jobs "
                          "WHERE owner=? AND deleted=0 ORDER BY created DESC LIMIT 100", owner)

    def stage(self, uid, stage, error=None, scenes=None):
        self.query("UPDATE jobs SET stage=?, error=?, scenes=? WHERE id=?", stage, error,
                   json.dumps(scenes, ensure_ascii=False) if scenes else None, uid)

    def claim(self):
        rows = self.query("UPDATE jobs SET stage='extract', attempts=attempts+1 WHERE id=(SELECT id "
                          "FROM jobs WHERE stage='queued' AND deleted=0 ORDER BY created LIMIT 1) RETURNING *")
        return rows[0] if rows else None

    def resume(self):
        """Put jobs that a shutdown interrupted back in the queue, unless they keep stopping it."""
        self.query("UPDATE jobs SET stage='failed', error='Processing was interrupted too many times' "
                   "WHERE stage NOT IN ('queued','ready','failed') AND attempts>=?", MAX_ATTEMPTS)
        self.query("UPDATE jobs SET stage='queued' WHERE stage NOT IN ('queued','ready','failed')")

    def active(self, owner):
        return self.query("SELECT COUNT(*) AS n FROM jobs WHERE owner=? AND deleted=0 "
                          "AND stage NOT IN ('ready','failed')", owner)[0]["n"]

    def recent_live(self, owner):
        """Start times of videos that use Sarvam in the last day. Deleted ones still count."""
        return [r["created"] for r in self.query(
            "SELECT created FROM jobs WHERE owner=? AND mode!='preview' AND created>? ORDER BY created",
            owner, time.time() - 86400)]

    def expired(self, days):
        return [r["id"] for r in self.query(
            "SELECT id FROM jobs WHERE deleted=0 AND stage IN ('ready','failed') AND created<?",
            time.time() - days * 86400)]

    def unsynced(self):
        """Finished videos that are not in the bucket yet, and deleted ones that still are."""
        return self.query("SELECT id, deleted FROM jobs WHERE (deleted=0 AND stage='ready' AND stored=0) "
                          "OR (deleted=1 AND stored=1) ORDER BY created DESC")

    def mark(self, uid, stored):
        self.query("UPDATE jobs SET stored=? WHERE id=?", int(stored), uid)

    def delete(self, uid):
        """Keep the row for the daily count, without what the user wrote or read."""
        self.query("UPDATE jobs SET deleted=1, title='', instruction='', key=NULL, error=NULL, "
                   "scenes=NULL WHERE id=?", uid)
