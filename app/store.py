"""대화와 강의안을 SQLite에 둔다. 서버를 껐다 켜도 이어진다."""

import json
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

from app.lesson import Lesson

SCHEMA = """CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, messages BLOB, log TEXT NOT NULL DEFAULT '[]',
  found TEXT NOT NULL DEFAULT '[]', lesson TEXT, revision INTEGER NOT NULL DEFAULT 0, saved TEXT, owner TEXT)"""


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(self._open()) as db, db:
            db.execute(SCHEMA)
            if "owner" not in [c["name"] for c in db.execute("PRAGMA table_info(sessions)")]:
                db.execute("ALTER TABLE sessions ADD COLUMN owner TEXT")  # 로그인이 없던 판에서 만든 파일

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def create(self, owner: str) -> str:
        sid = uuid.uuid4().hex
        with closing(self._open()) as db, db:
            db.execute("INSERT INTO sessions (id, owner) VALUES (?, ?)", (sid, owner))
        return sid

    def claim(self, owner: str) -> None:
        """로그인이 생기기 전의 대화는 처음 로그인한 계정의 것으로 한다."""
        with closing(self._open()) as db, db:
            db.execute("UPDATE sessions SET owner = ? WHERE owner IS NULL", (owner,))

    def latest(self, owner: str) -> str | None:
        with closing(self._open()) as db:
            row = db.execute("SELECT id FROM sessions WHERE owner = ? ORDER BY rowid DESC", (owner,)).fetchone()
        return row["id"] if row else None

    def get(self, sid: str, owner: str) -> dict | None:
        """남의 대화는 없는 것과 똑같이 답한다."""
        with closing(self._open()) as db:
            row = db.execute("SELECT * FROM sessions WHERE id = ? AND owner = ?", (sid, owner)).fetchone()
        if row is None:
            return None
        return dict(row) | {
            "log": json.loads(row["log"]),
            "found": set(json.loads(row["found"])),
            "lesson": Lesson.model_validate_json(row["lesson"]) if row["lesson"] else None,
        }

    def finish(self, sid: str, messages: bytes, log: list, found: set[str], lesson: Lesson | None) -> None:
        """한 번의 대화를 적는다. 새 강의안이 나오면 판 번호가 오르고 저장 상태가 풀린다."""
        with closing(self._open()) as db, db:
            db.execute("UPDATE sessions SET messages = ?, log = ?, found = ? WHERE id = ?",
                       (messages, json.dumps(log, ensure_ascii=False), json.dumps(sorted(found), ensure_ascii=False), sid))
            if lesson:
                db.execute("UPDATE sessions SET lesson = ?, revision = revision + 1, saved = NULL WHERE id = ?",
                           (lesson.model_dump_json(), sid))

    def mark_saved(self, sid: str, name: str) -> None:
        with closing(self._open()) as db, db:
            db.execute("UPDATE sessions SET saved = ? WHERE id = ?", (name, sid))
