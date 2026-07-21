"""SQLite-backed clipboard history.

One row per distinct clipboard entry. `hash` is UNIQUE, so re-copying something
you already have updates the existing row instead of creating a duplicate —
this is the "collapse duplicates" behaviour.
"""

import hashlib
import json
import sqlite3
import time

from .config import DB_FILE, ensure_dirs

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT    NOT NULL,          -- text | link | color | uris | image
    text        TEXT,                      -- text body, or newline-joined URIs
    blob        BLOB,                      -- PNG bytes for images
    meta        TEXT,                      -- JSON sidecar (width/height/bytes)
    hash        TEXT    NOT NULL UNIQUE,
    source_app  TEXT,
    pinned      INTEGER NOT NULL DEFAULT 0,
    created_at  REAL    NOT NULL,
    used_at     REAL    NOT NULL,
    use_count   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_order ON items(pinned DESC, used_at DESC);
CREATE INDEX IF NOT EXISTS idx_kind  ON items(kind);
"""


def digest(kind, payload):
    h = hashlib.sha256()
    h.update(kind.encode())
    h.update(b"\x00")
    h.update(payload if isinstance(payload, bytes) else payload.encode("utf-8", "replace"))
    return h.hexdigest()


class Store:
    def __init__(self, path=None):
        ensure_dirs()
        self.path = str(path or DB_FILE)
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    # ---------- writes ----------

    def add(self, kind, text=None, blob=None, meta=None, source_app=None):
        """Insert or bump an entry. Returns its row id."""
        payload = blob if blob is not None else (text or "")
        h = digest(kind, payload)
        now = time.time()

        cur = self.db.execute("SELECT id FROM items WHERE hash = ?", (h,))
        row = cur.fetchone()
        if row:
            self.db.execute(
                "UPDATE items SET used_at = ?, use_count = use_count + 1 WHERE id = ?",
                (now, row["id"]),
            )
            self.db.commit()
            return row["id"]

        cur = self.db.execute(
            """INSERT INTO items (kind, text, blob, meta, hash, source_app,
                                  created_at, used_at, use_count)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            (kind, text, blob, json.dumps(meta) if meta else None, h,
             source_app, now, now),
        )
        self.db.commit()
        return cur.lastrowid

    def touch(self, item_id):
        self.db.execute(
            "UPDATE items SET used_at = ?, use_count = use_count + 1 WHERE id = ?",
            (time.time(), item_id),
        )
        self.db.commit()

    def set_pinned(self, item_id, pinned):
        self.db.execute("UPDATE items SET pinned = ? WHERE id = ?", (1 if pinned else 0, item_id))
        self.db.commit()

    def delete(self, item_id):
        self.db.execute("DELETE FROM items WHERE id = ?", (item_id,))
        self.db.commit()

    def clear(self, keep_pinned=True):
        self.db.execute("DELETE FROM items WHERE pinned = 0" if keep_pinned else "DELETE FROM items")
        self.db.commit()

    def trim(self, max_items):
        """Drop the oldest unpinned rows beyond the cap. 0 means keep everything."""
        if not max_items or max_items <= 0:
            return
        self.db.execute(
            """DELETE FROM items
               WHERE pinned = 0 AND id NOT IN (
                   SELECT id FROM items WHERE pinned = 0
                   ORDER BY used_at DESC LIMIT ?
               )""",
            (max_items,),
        )
        self.db.commit()

    # ---------- reads ----------

    @staticmethod
    def _filter(query, kind):
        """Shared WHERE fragment so list() and count_matching() can't drift apart."""
        sql, args = "", []
        if query:
            sql += " AND text LIKE ?"
            args.append(f"%{query}%")
        if kind and kind != "all":
            if kind == "text":                       # text-ish bucket
                sql += " AND kind IN ('text','link','color')"
            else:
                sql += " AND kind = ?"
                args.append(kind)
        return sql, args

    def list(self, query=None, kind=None, sort="recent", limit=None, offset=0):
        where, args = self._filter(query, kind)
        order = "use_count DESC, used_at DESC" if sort == "frequent" else "used_at DESC"
        sql = f"SELECT * FROM items WHERE 1=1{where} ORDER BY pinned DESC, {order}"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            args += [limit, offset]
        return self.db.execute(sql, args).fetchall()

    def count_matching(self, query=None, kind=None):
        """Total rows matching the current search/filter — drives the page count."""
        where, args = self._filter(query, kind)
        return self.db.execute(
            f"SELECT COUNT(*) AS n FROM items WHERE 1=1{where}", args
        ).fetchone()["n"]

    def get(self, item_id):
        return self.db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()

    def count(self):
        return self.db.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"]

    def close(self):
        self.db.close()
