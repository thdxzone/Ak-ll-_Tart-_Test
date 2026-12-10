import json
import sqlite3
from contextlib import closing
from pathlib import Path


class Store:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS predictions (
                    request_id TEXT PRIMARY KEY, labels TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS feedback (
                    request_id TEXT NOT NULL REFERENCES predictions(request_id),
                    label_key_true TEXT NOT NULL, PRIMARY KEY(request_id, label_key_true)
                );
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def save(self, result):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO predictions VALUES (?, ?)",
                       (str(result.request_id), json.dumps([item.label_key for item in result.items])))

    def correct(self, feedback):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO feedback VALUES (?, ?) ON CONFLICT DO NOTHING",
                       (str(feedback.request_id), feedback.label_key_true))
