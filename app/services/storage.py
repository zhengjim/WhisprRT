"""
本地 SQLite 会话与转写记录持久化服务
"""
import atexit
import json
import os
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from app.core.logging import logger

VALID_SUMMARY_PRESETS = ("meeting", "brief", "polish")


def _parse_summaries(raw_summaries, legacy_summary=""):
    """将数据库中的 summaries JSON 解析为 {preset: text} 字典，并兼容老版本单列 summary。"""
    result = {}
    if isinstance(raw_summaries, dict):
        parsed = raw_summaries
    elif isinstance(raw_summaries, str) and raw_summaries.strip():
        try:
            parsed = json.loads(raw_summaries)
        except json.JSONDecodeError:
            parsed = {}
    else:
        parsed = {}

    if isinstance(parsed, dict):
        for key, val in parsed.items():
            if key in VALID_SUMMARY_PRESETS and isinstance(val, str) and val.strip():
                result[key] = val.strip()

    if not result and isinstance(legacy_summary, str) and legacy_summary.strip():
        result["meeting"] = legacy_summary.strip()
    return result


def _default_db_path():
    env_path = os.getenv("WHISPRRT_DB_PATH")
    if env_path:
        return env_path
    base_dir = Path.home() / ".whisprrt"
    base_dir.mkdir(parents=True, exist_ok=True)
    return str(base_dir / "whisprrt.db")


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


class StorageService:
    """线程安全的本地 SQLite 存储服务，管理转写历史会话与段落。"""

    def __init__(self, db_path=None):
        self.db_path = db_path or _default_db_path()
        self._lock = threading.Lock()
        self._conn = self._connect()
        self._init_schema()

    def _connect(self):
        if self.db_path != ":memory:":
            parent = Path(self.db_path).parent
            parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        if self.db_path != ":memory:":
            try:
                conn.execute("PRAGMA journal_mode = WAL")
            except sqlite3.OperationalError:
                pass
        return conn

    def _init_schema(self):
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'live',
                    model TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'zh',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    duration_seconds REAL NOT NULL DEFAULT 0,
                    segment_count INTEGER NOT NULL DEFAULT 0,
                    char_count INTEGER NOT NULL DEFAULT 0,
                    summary TEXT NOT NULL DEFAULT '',
                    summaries TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL,
                    segment_id INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    start_seconds REAL NOT NULL DEFAULT 0,
                    end_seconds REAL NOT NULL DEFAULT 0,
                    speaker TEXT NOT NULL DEFAULT '',
                    text TEXT NOT NULL,
                    utterance INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_segments_session
                    ON segments(session_id, segment_id);
                """
            )
            # 平滑迁移老版本数据库：如果缺少 summary 列则自动补齐
            cols = {
                row["name"]
                for row in self._conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if "summary" not in cols:
                self._conn.execute("ALTER TABLE sessions ADD COLUMN summary TEXT NOT NULL DEFAULT ''")
            if "summaries" not in cols:
                self._conn.execute("ALTER TABLE sessions ADD COLUMN summaries TEXT NOT NULL DEFAULT '{}'")
            self._conn.commit()

    def close(self):
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def create_session(self, title=None, source="live", model="", language="zh"):
        now = _now_iso()
        if not title:
            prefix = "文件转写" if source == "file" else "语音记录"
            title = f"{prefix} {datetime.now().strftime('%m-%d %H:%M')}"
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO sessions (title, source, model, language, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (title, source, model, language, now, now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def save_segments(self, session_id, segments, duration_seconds=None):
        """用最新段落快照同步指定会话。"""
        now = _now_iso()
        char_count = sum(len(item.get("text", "")) for item in segments)
        segment_count = len(segments)
        with self._lock:
            row = self._conn.execute(
                "SELECT duration_seconds FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return False
            final_duration = float(row["duration_seconds"]) if duration_seconds is None else max(0.0, float(duration_seconds))
            self._conn.execute("DELETE FROM segments WHERE session_id = ?", (session_id,))
            self._conn.executemany(
                """
                INSERT INTO segments (
                    session_id, segment_id, timestamp, start_seconds, end_seconds,
                    speaker, text, utterance
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        session_id,
                        int(item.get("segment_id", idx)),
                        str(item.get("timestamp", "00:00:00")),
                        float(item.get("start_seconds", 0.0)),
                        float(item.get("end_seconds", 0.0)),
                        str(item.get("speaker", "") or ""),
                        str(item.get("text", "")),
                        int(item.get("utterance", 0)),
                    )
                    for idx, item in enumerate(segments)
                ],
            )
            self._conn.execute(
                """
                UPDATE sessions
                SET updated_at = ?, duration_seconds = ?, segment_count = ?, char_count = ?
                WHERE id = ?
                """,
                (now, final_duration, segment_count, char_count, session_id),
            )
            self._conn.commit()
            return True

    def list_sessions(self, query="", limit=50):
        q = (query or "").strip()
        limit = max(1, min(int(limit), 200))
        with self._lock:
            if q:
                like = f"%{q}%"
                rows = self._conn.execute(
                    """
                    SELECT DISTINCT s.*
                    FROM sessions s
                    LEFT JOIN segments seg ON seg.session_id = s.id
                    WHERE s.title LIKE ? OR seg.text LIKE ? OR s.summary LIKE ? OR s.summaries LIKE ?
                    ORDER BY s.updated_at DESC, s.id DESC
                    LIMIT ?
                    """,
                    (like, like, like, like, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM sessions
                    ORDER BY updated_at DESC, id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()

            results = []
            for row in rows:
                preview_row = self._conn.execute(
                    """
                    SELECT text FROM segments
                    WHERE session_id = ?
                    ORDER BY segment_id ASC
                    LIMIT 2
                    """,
                    (row["id"],),
                ).fetchall()
                preview = " ".join(r["text"] for r in preview_row)[:90]
                item = dict(row)
                summaries_map = _parse_summaries(item.get("summaries"), item.get("summary", ""))
                item["preview"] = preview
                item["summaries"] = summaries_map
                item["summary_presets"] = list(summaries_map.keys())
                item["has_summary"] = bool(summaries_map)
                results.append(item)
            return results

    def get_session(self, session_id):
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if row is None:
                return None
            seg_rows = self._conn.execute(
                """
                SELECT segment_id, timestamp, start_seconds, end_seconds, speaker, text, utterance
                FROM segments
                WHERE session_id = ?
                ORDER BY segment_id ASC, id ASC
                """,
                (session_id,),
            ).fetchall()
            data = dict(row)
            summaries_map = _parse_summaries(data.get("summaries"), data.get("summary", ""))
            data["summaries"] = summaries_map
            if not (data.get("summary") or "").strip() and summaries_map:
                data["summary"] = next(iter(summaries_map.values()))
            data["segments"] = [dict(r) for r in seg_rows]
            return data

    def update_session_title(self, session_id, title):
        clean_title = (title or "").strip()
        if not clean_title:
            return False
        with self._lock:
            cur = self._conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (clean_title[:120], _now_iso(), session_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def update_segment_text(self, session_id, segment_id, text):
        clean_text = (text or "").strip()
        with self._lock:
            cur = self._conn.execute(
                """
                UPDATE segments SET text = ?
                WHERE session_id = ? AND segment_id = ?
                """,
                (clean_text, session_id, int(segment_id)),
            )
            if cur.rowcount == 0:
                return False
            totals = self._conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(LENGTH(text)), 0) AS chars FROM segments WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            self._conn.execute(
                "UPDATE sessions SET updated_at = ?, segment_count = ?, char_count = ? WHERE id = ?",
                (_now_iso(), int(totals["cnt"]), int(totals["chars"]), session_id),
            )
            self._conn.commit()
            return True

    def update_session_summary(self, session_id, summary, preset="meeting"):
        """按模板独立保存或更新指定历史会话的 AI 会议纪要，互不覆盖其它模板。"""
        target_preset = preset if preset in VALID_SUMMARY_PRESETS else "meeting"
        clean_summary = str(summary or "").strip()
        with self._lock:
            row = self._conn.execute(
                "SELECT summary, summaries FROM sessions WHERE id = ?",
                (int(session_id),),
            ).fetchone()
            if row is None:
                return False
            summaries_map = _parse_summaries(row["summaries"], row["summary"])
            if clean_summary:
                summaries_map[target_preset] = clean_summary
            else:
                summaries_map.pop(target_preset, None)
            primary_summary = clean_summary or next(iter(summaries_map.values()), "")
            cur = self._conn.execute(
                "UPDATE sessions SET summary = ?, summaries = ?, updated_at = ? WHERE id = ?",
                (
                    primary_summary,
                    json.dumps(summaries_map, ensure_ascii=False),
                    _now_iso(),
                    int(session_id),
                ),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def delete_session(self, session_id):
        with self._lock:
            cur = self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._conn.commit()
            return cur.rowcount > 0


def _create_default_storage():
    try:
        return StorageService()
    except Exception as exc:
        logger.warning("初始化持久化数据库失败，回退至内存数据库: %s", exc)
        return StorageService(db_path=":memory:")


storage_service = _create_default_storage()
atexit.register(storage_service.close)
