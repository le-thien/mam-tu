"""Lớp cơ sở dữ liệu quan hệ cho Mầm Từ.

Đảm bảo:
- Kiểm tra quyền sở hữu `user_id` ở mọi truy vấn đọc/ghi.
- Chống ghi trùng / cộng điểm hai lần bằng `operation_id`.
- Tính ngày nghiệp vụ `YYYY-MM-DD` và `dd/mm/yyyy` theo múi giờ tài khoản (mặc định `Asia/Ho_Chi_Minh`).
- Hỗ trợ SQLite ACID cho dev/test tức thì và tương thích lược đồ PostgreSQL (`migrations/001_init_mam_tu.sql`).
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


def normalize_term(raw: str) -> str:
    return " ".join((raw or "").strip().lower().split())


def clean_display_term(raw: str) -> str:
    return " ".join((raw or "").strip().split())


def local_date_for_tz(tz_name: str = "Asia/Ho_Chi_Minh", now_utc: datetime | None = None) -> str:
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(tz_name or "Asia/Ho_Chi_Minh")
    except Exception:
        tz = ZoneInfo("Asia/Ho_Chi_Minh")
    return dt.astimezone(tz).strftime("%Y-%m-%d")


def format_ddmmyyyy(iso_date: str) -> str:
    parts = (iso_date or "").split("-")
    if len(parts) == 3:
        return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return iso_date


def next_day_iso(iso_date: str) -> str:
    dt = datetime.strptime(iso_date, "%Y-%m-%d").date() + timedelta(days=1)
    return dt.strftime("%Y-%m-%d")


SQLITE_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS learners (
  user_id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  timezone TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
  preferred_accent TEXT NOT NULL DEFAULT 'en-US' CHECK (preferred_accent IN ('en-GB', 'en-US')),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_sessions (
  session_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  csrf_token TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS google_oauth_tokens (
  user_id TEXT PRIMARY KEY REFERENCES learners(user_id) ON DELETE CASCADE,
  google_email TEXT NOT NULL,
  access_token TEXT NOT NULL,
  refresh_token TEXT,
  expires_at TEXT,
  scopes TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lessons (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  local_date TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(user_id, local_date)
);

CREATE TABLE IF NOT EXISTS lesson_words (
  id TEXT PRIMARY KEY,
  lesson_id TEXT NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  parent_id TEXT REFERENCES lesson_words(id) ON DELETE CASCADE,
  term TEXT NOT NULL,
  normalized_term TEXT NOT NULL,
  pos TEXT NOT NULL DEFAULT '',
  ipa_gb TEXT NOT NULL DEFAULT '',
  ipa_us TEXT NOT NULL DEFAULT '',
  meaning_vi TEXT NOT NULL DEFAULT '',
  meaning_en TEXT NOT NULL DEFAULT '',
  examples_json TEXT NOT NULL DEFAULT '[]',
  audio_gb_url TEXT NOT NULL DEFAULT '',
  audio_us_url TEXT NOT NULL DEFAULT '',
  source_name TEXT NOT NULL DEFAULT 'manual',
  license_note TEXT NOT NULL DEFAULT '',
  completed_round INTEGER NOT NULL DEFAULT 0,
  wrong_count INTEGER NOT NULL DEFAULT 0,
  next_review_date TEXT,
  sort_order INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS study_attempts (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  lesson_word_id TEXT NOT NULL REFERENCES lesson_words(id) ON DELETE CASCADE,
  round INTEGER NOT NULL CHECK (round BETWEEN 1 AND 3),
  outcome TEXT NOT NULL CHECK (outcome IN ('correct', 'wrong')),
  typed_text TEXT NOT NULL DEFAULT '',
  attempted_at TEXT NOT NULL,
  operation_id TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS pronunciation_attempts (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  lesson_word_id TEXT NOT NULL REFERENCES lesson_words(id) ON DELETE CASCADE,
  mode TEXT NOT NULL CHECK (mode IN ('word', 'sentence')),
  locale TEXT NOT NULL CHECK (locale IN ('en-GB', 'en-US')),
  example_text TEXT NOT NULL DEFAULT '',
  score REAL NOT NULL CHECK (score BETWEEN 0 AND 100),
  score_type TEXT NOT NULL CHECK (score_type IN ('pronunciation', 'transcript_match')),
  feedback_json TEXT NOT NULL DEFAULT '{}',
  operation_id TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shadowing_sets (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  local_date TEXT NOT NULL,
  title_en TEXT NOT NULL,
  topic TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('gemini', 'curated')),
  version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  UNIQUE(user_id, local_date)
);

CREATE TABLE IF NOT EXISTS shadowing_sentences (
  id TEXT PRIMARY KEY,
  set_id TEXT NOT NULL REFERENCES shadowing_sets(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  text_en TEXT NOT NULL,
  chunked_en TEXT NOT NULL DEFAULT '',
  translation_vi TEXT NOT NULL,
  context_note TEXT NOT NULL DEFAULT '',
  review_terms_json TEXT NOT NULL DEFAULT '[]',
  audio_gb_url TEXT NOT NULL DEFAULT '',
  audio_us_url TEXT NOT NULL DEFAULT '',
  typing_status TEXT NOT NULL DEFAULT 'untested' CHECK (typing_status IN ('untested', 'matched', 'mismatch')),
  answer_revealed INTEGER NOT NULL DEFAULT 0,
  UNIQUE(set_id, position)
);

CREATE TABLE IF NOT EXISTS shadowing_attempts (
  id TEXT PRIMARY KEY,
  sentence_id TEXT NOT NULL REFERENCES shadowing_sentences(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  locale TEXT NOT NULL CHECK (locale IN ('en-GB', 'en-US')),
  score_type TEXT NOT NULL CHECK (score_type IN ('pronunciation', 'transcript_match')),
  score REAL NOT NULL CHECK (score BETWEEN 0 AND 100),
  feedback_json TEXT NOT NULL DEFAULT '{}',
  operation_id TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS doc_exports (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  lesson_id TEXT NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
  recipient_email TEXT NOT NULL,
  creator_email TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK (status IN ('pending', 'created_share_failed', 'completed', 'failed')),
  doc_id TEXT NOT NULL DEFAULT '',
  doc_url TEXT NOT NULL DEFAULT '',
  error_code TEXT NOT NULL DEFAULT '',
  error_message TEXT NOT NULL DEFAULT '',
  operation_id TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
  operation_id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES learners(user_id) ON DELETE CASCADE,
  scope TEXT NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
"""


class MamTuDB:
    def __init__(self, sqlite_path: str):
        self.sqlite_path = sqlite_path
        Path(sqlite_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.sqlite_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(SQLITE_SCHEMA)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    # ==================== NGƯỜI HỌC & PHIÊN ====================

    def create_learner(self, email: str, password_hash: str, tz: str = "Asia/Ho_Chi_Minh") -> dict:
        now = self._now_iso()
        user_id = str(uuid.uuid4())
        with self._lock, self._connect() as conn:
            existing = conn.execute("SELECT user_id FROM learners WHERE email = ?", (email,)).fetchone()
            if existing:
                raise ValueError("Email này đã được đăng ký.")
            conn.execute(
                """INSERT INTO learners (user_id, email, password_hash, timezone, preferred_accent, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'en-US', ?, ?)""",
                (user_id, email, password_hash, tz or "Asia/Ho_Chi_Minh", now, now),
            )
            return self._get_learner_row(conn, user_id)

    def get_learner_by_email(self, email: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM learners WHERE email = ?", (email.lower().strip(),)).fetchone()
            return dict(row) if row else None

    def get_learner_public(self, user_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            return self._get_learner_row(conn, user_id)

    def _get_learner_row(self, conn: sqlite3.Connection, user_id: str) -> dict | None:
        row = conn.execute(
            "SELECT user_id, email, timezone, preferred_accent, created_at, updated_at FROM learners WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not row:
            return None
        g_row = conn.execute(
            "SELECT google_email FROM google_oauth_tokens WHERE user_id = ?", (user_id,)
        ).fetchone()
        data = dict(row)
        data["google_connected_email"] = g_row["google_email"] if g_row else None
        return data

    def update_learner_prefs(
        self, user_id: str, preferred_accent: str | None = None, tz: str | None = None
    ) -> dict:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            if preferred_accent in ("en-GB", "en-US"):
                conn.execute(
                    "UPDATE learners SET preferred_accent = ?, updated_at = ? WHERE user_id = ?",
                    (preferred_accent, now, user_id),
                )
            if tz:
                conn.execute(
                    "UPDATE learners SET timezone = ?, updated_at = ? WHERE user_id = ?",
                    (tz, now, user_id),
                )
            res = self._get_learner_row(conn, user_id)
            if not res:
                raise LookupError("Không tìm thấy người học.")
            return res

    def create_session(self, user_id: str, session_id: str, csrf_token: str, expires_at: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO auth_sessions (session_id, user_id, csrf_token, expires_at, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, user_id, csrf_token, expires_at, self._now_iso()),
            )

    def get_session_user(self, session_id: str) -> dict | None:
        if not session_id:
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT session_id, user_id, csrf_token, expires_at FROM auth_sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] < self._now_iso():
                conn.execute("DELETE FROM auth_sessions WHERE session_id = ?", (session_id,))
                return None
            learner = self._get_learner_row(conn, row["user_id"])
            if not learner:
                return None
            return {**learner, "csrf_token": row["csrf_token"], "session_id": row["session_id"]}

    def delete_session(self, session_id: str) -> None:
        if not session_id:
            return
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM auth_sessions WHERE session_id = ?", (session_id,))

    # ==================== GOOGLE OAUTH TOKENS (CHỈ PHÍA SERVER) ====================

    def save_google_token(
        self,
        user_id: str,
        google_email: str,
        access_token: str,
        refresh_token: str | None,
        expires_at: str | None,
        scopes: str,
    ) -> None:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            prev = conn.execute(
                "SELECT refresh_token FROM google_oauth_tokens WHERE user_id = ?", (user_id,)
            ).fetchone()
            final_refresh = refresh_token or (prev["refresh_token"] if prev else None)
            conn.execute(
                """INSERT INTO google_oauth_tokens (user_id, google_email, access_token, refresh_token, expires_at, scopes, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                     google_email = excluded.google_email,
                     access_token = excluded.access_token,
                     refresh_token = excluded.refresh_token,
                     expires_at = excluded.expires_at,
                     scopes = excluded.scopes,
                     updated_at = excluded.updated_at""",
                (user_id, google_email, access_token, final_refresh, expires_at, scopes, now),
            )

    def get_google_token_server_only(self, user_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM google_oauth_tokens WHERE user_id = ?", (user_id,)
            ).fetchone()
            return dict(row) if row else None

    # ==================== BUỔI HỌC & SỔ TỪ VỰNG ====================

    def save_words_to_lesson(
        self,
        user_id: str,
        items: list[dict[str, Any]],
        operation_id: str,
        now_utc: datetime | None = None,
    ) -> dict:
        if not operation_id:
            raise ValueError("Thiếu khóa thao tác operation_id.")

        with self._lock, self._connect() as conn:
            cached = conn.execute(
                "SELECT response_json FROM idempotency_keys WHERE operation_id = ? AND user_id = ?",
                (operation_id, user_id),
            ).fetchone()
            if cached:
                return json.loads(cached["response_json"])

            learner = self._get_learner_row(conn, user_id)
            if not learner:
                raise LookupError("Người học không tồn tại.")

            local_date = local_date_for_tz(learner["timezone"], now_utc=now_utc)
            now = (now_utc or datetime.now(timezone.utc)).isoformat()

            lesson_row = conn.execute(
                "SELECT * FROM lessons WHERE user_id = ? AND local_date = ?",
                (user_id, local_date),
            ).fetchone()
            if lesson_row:
                lesson_id = lesson_row["id"]
                conn.execute("UPDATE lessons SET updated_at = ? WHERE id = ?", (now, lesson_id))
            else:
                lesson_id = str(uuid.uuid4())
                conn.execute(
                    "INSERT INTO lessons (id, user_id, local_date, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (lesson_id, user_id, local_date, now, now),
                )

            max_sort_row = conn.execute(
                "SELECT COALESCE(MAX(sort_order), 0) AS mx FROM lesson_words WHERE lesson_id = ?",
                (lesson_id,),
            ).fetchone()
            sort_counter = int(max_sort_row["mx"]) if max_sort_row else 0

            added_count = 0
            updated_count = 0

            for raw_item in items:
                display_term = clean_display_term(raw_item.get("term", ""))
                norm = normalize_term(display_term)
                if not norm:
                    continue

                pos = (raw_item.get("pos") or "").strip().lower()
                main_id, is_new = self._upsert_lesson_word(
                    conn=conn,
                    lesson_id=lesson_id,
                    user_id=user_id,
                    parent_id=None,
                    display_term=display_term,
                    norm=norm,
                    pos=pos,
                    data=raw_item,
                    sort_order=sort_counter + 1,
                    now=now,
                )
                if is_new:
                    sort_counter += 1
                    added_count += 1
                else:
                    updated_count += 1

                # Lưu các dạng từ liên quan (nếu có) với parent_id = main_id, tiến độ tách riêng
                for wf in raw_item.get("word_forms") or []:
                    wf_term = clean_display_term(wf.get("term", ""))
                    wf_norm = normalize_term(wf_term)
                    wf_pos = (wf.get("pos") or "").strip().lower()
                    if not wf_norm or (wf_norm == norm and wf_pos == pos):
                        continue
                    _, wf_new = self._upsert_lesson_word(
                        conn=conn,
                        lesson_id=lesson_id,
                        user_id=user_id,
                        parent_id=main_id,
                        display_term=wf_term,
                        norm=wf_norm,
                        pos=wf_pos,
                        data=wf,
                        sort_order=sort_counter + 1,
                        now=now,
                    )
                    if wf_new:
                        sort_counter += 1

            lesson_detail = self._build_lesson_detail(conn, user_id, lesson_id)
            result = {
                "lesson": lesson_detail,
                "added_count": added_count,
                "updated_count": updated_count,
                "local_date": local_date,
                "display_date": format_ddmmyyyy(local_date),
            }
            conn.execute(
                "INSERT INTO idempotency_keys (operation_id, user_id, scope, response_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (operation_id, user_id, "save_lesson_words", json.dumps(result), now),
            )
            return result

    def _upsert_lesson_word(
        self,
        conn: sqlite3.Connection,
        lesson_id: str,
        user_id: str,
        parent_id: str | None,
        display_term: str,
        norm: str,
        pos: str,
        data: dict[str, Any],
        sort_order: int,
        now: str,
    ) -> tuple[str, bool]:
        if parent_id is None:
            existing = conn.execute(
                """SELECT * FROM lesson_words
                   WHERE lesson_id = ? AND parent_id IS NULL AND normalized_term = ? AND pos = ?""",
                (lesson_id, norm, pos),
            ).fetchone()
        else:
            existing = conn.execute(
                """SELECT * FROM lesson_words
                   WHERE lesson_id = ? AND parent_id = ? AND normalized_term = ? AND pos = ?""",
                (lesson_id, parent_id, norm, pos),
            ).fetchone()

        examples = data.get("examples")
        if not isinstance(examples, list):
            examples = [data["example"]] if data.get("example") else []
        examples = [str(e).strip() for e in examples if str(e).strip()]

        if existing:
            # KHÔNG xóa tiến độ cũ (completed_round, wrong_count, next_review_date) khi nhập lại!
            new_vi = (data.get("meaning_vi") or "").strip() or existing["meaning_vi"]
            new_en = (data.get("meaning_en") or "").strip() or existing["meaning_en"]
            new_ipa_gb = (data.get("ipa_gb") or "").strip() or existing["ipa_gb"]
            new_ipa_us = (data.get("ipa_us") or "").strip() or existing["ipa_us"]
            old_examples = json.loads(existing["examples_json"] or "[]")
            merged_examples = list(dict.fromkeys(old_examples + examples))
            conn.execute(
                """UPDATE lesson_words
                   SET meaning_vi = ?, meaning_en = ?, ipa_gb = ?, ipa_us = ?,
                       examples_json = ?, updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (
                    new_vi,
                    new_en,
                    new_ipa_gb,
                    new_ipa_us,
                    json.dumps(merged_examples, ensure_ascii=False),
                    now,
                    existing["id"],
                    user_id,
                ),
            )
            return existing["id"], False

        word_id = str(uuid.uuid4())
        conn.execute(
            """INSERT INTO lesson_words (
                 id, lesson_id, user_id, parent_id, term, normalized_term, pos,
                 ipa_gb, ipa_us, meaning_vi, meaning_en, examples_json,
                 audio_gb_url, audio_us_url, source_name, license_note,
                 completed_round, wrong_count, next_review_date, sort_order, created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, NULL, ?, ?, ?)""",
            (
                word_id,
                lesson_id,
                user_id,
                parent_id,
                display_term,
                norm,
                pos,
                (data.get("ipa_gb") or "").strip(),
                (data.get("ipa_us") or "").strip(),
                (data.get("meaning_vi") or "").strip(),
                (data.get("meaning_en") or "").strip(),
                json.dumps(examples, ensure_ascii=False),
                (data.get("audio_gb_url") or "").strip(),
                (data.get("audio_us_url") or "").strip(),
                (data.get("source_name") or "manual").strip(),
                (data.get("license_note") or "").strip(),
                sort_order,
                now,
                now,
            ),
        )
        return word_id, True

    def list_lessons(self, user_id: str) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM lessons WHERE user_id = ? ORDER BY local_date DESC",
                (user_id,),
            ).fetchall()
            return [self._build_lesson_detail(conn, user_id, r["id"]) for r in rows]

    def get_lesson(self, user_id: str, lesson_id: str) -> dict | None:
        with self._lock, self._connect() as conn:
            return self._build_lesson_detail(conn, user_id, lesson_id)

    def update_word_content(
        self,
        user_id: str,
        word_id: str,
        term: str | None = None,
        pos: str | None = None,
        meaning_vi: str | None = None,
        meaning_en: str | None = None,
        ipa_gb: str | None = None,
        ipa_us: str | None = None,
        examples: list[str] | None = None,
        audio_gb_url: str | None = None,
        audio_us_url: str | None = None,
        source_name: str | None = None,
        license_note: str | None = None,
    ) -> dict:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM lesson_words WHERE id = ? AND user_id = ?", (word_id, user_id)
            ).fetchone()
            if not row:
                raise LookupError("Không tìm thấy mục từ hoặc bạn không có quyền truy cập.")

            new_term = clean_display_term(term) if (term is not None and term.strip()) else row["term"]
            new_norm = normalize_term(new_term) or row["normalized_term"]
            new_pos = pos.strip().lower() if pos is not None else row["pos"]
            m_vi = meaning_vi.strip() if meaning_vi is not None else row["meaning_vi"]
            m_en = meaning_en.strip() if meaning_en is not None else row["meaning_en"]
            i_gb = ipa_gb.strip() if ipa_gb is not None else row["ipa_gb"]
            i_us = ipa_us.strip() if ipa_us is not None else row["ipa_us"]
            a_gb = audio_gb_url.strip() if audio_gb_url is not None else row["audio_gb_url"]
            a_us = audio_us_url.strip() if audio_us_url is not None else row["audio_us_url"]
            s_name = source_name.strip() if source_name is not None else (row["source_name"] or "manual")
            l_note = license_note.strip() if license_note is not None else row["license_note"]
            ex_list = (
                [e.strip() for e in examples if e and e.strip()]
                if examples is not None
                else json.loads(row["examples_json"] or "[]")
            )
            conn.execute(
                """UPDATE lesson_words
                   SET term = ?, normalized_term = ?, pos = ?,
                       meaning_vi = ?, meaning_en = ?, ipa_gb = ?, ipa_us = ?,
                       examples_json = ?, audio_gb_url = ?, audio_us_url = ?,
                       source_name = ?, license_note = ?, updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (
                    new_term,
                    new_norm,
                    new_pos,
                    m_vi,
                    m_en,
                    i_gb,
                    i_us,
                    json.dumps(ex_list, ensure_ascii=False),
                    a_gb,
                    a_us,
                    s_name,
                    l_note,
                    now,
                    word_id,
                    user_id,
                ),
            )
            updated = conn.execute("SELECT * FROM lesson_words WHERE id = ?", (word_id,)).fetchone()
            return self._serialize_word_row(conn, updated)

    def delete_word(self, user_id: str, word_id: str) -> list[dict]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT id, lesson_id FROM lesson_words WHERE id = ? AND user_id = ?",
                (word_id, user_id),
            ).fetchone()
            if not row:
                raise LookupError("Không tìm thấy mục từ cần xóa.")
            lesson_id = row["lesson_id"]
            conn.execute(
                "DELETE FROM lesson_words WHERE (id = ? OR parent_id = ?) AND user_id = ?",
                (word_id, word_id, user_id),
            )
            rem = conn.execute(
                "SELECT COUNT(*) AS cnt FROM lesson_words WHERE lesson_id = ? AND user_id = ?",
                (lesson_id, user_id),
            ).fetchone()
            if not rem or int(rem["cnt"]) == 0:
                conn.execute("DELETE FROM lessons WHERE id = ? AND user_id = ?", (lesson_id, user_id))
            rows = conn.execute(
                "SELECT * FROM lessons WHERE user_id = ? ORDER BY local_date DESC",
                (user_id,),
            ).fetchall()
            return [self._build_lesson_detail(conn, user_id, r["id"]) for r in rows]

    def _serialize_word_row(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
        pron_rows = conn.execute(
            """SELECT mode, locale, example_text, score, score_type, feedback_json, created_at
               FROM pronunciation_attempts
               WHERE lesson_word_id = ? AND user_id = ?
               ORDER BY created_at DESC LIMIT 10""",
            (row["id"], row["user_id"]),
        ).fetchall()
        pron_list = [
            {
                "mode": pr["mode"],
                "locale": pr["locale"],
                "example_text": pr["example_text"],
                "score": pr["score"],
                "score_type": pr["score_type"],
                "feedback": json.loads(pr["feedback_json"] or "{}"),
                "created_at": pr["created_at"],
            }
            for pr in pron_rows
        ]
        return {
            "id": row["id"],
            "lesson_id": row["lesson_id"],
            "parent_id": row["parent_id"],
            "term": row["term"],
            "normalized_term": row["normalized_term"],
            "pos": row["pos"],
            "ipa_gb": row["ipa_gb"],
            "ipa_us": row["ipa_us"],
            "meaning_vi": row["meaning_vi"],
            "meaning_en": row["meaning_en"],
            "examples": json.loads(row["examples_json"] or "[]"),
            "audio_gb_url": row["audio_gb_url"],
            "audio_us_url": row["audio_us_url"],
            "source_name": row["source_name"],
            "license_note": row["license_note"],
            "completed_round": int(row["completed_round"] or 0),
            "wrong_count": int(row["wrong_count"] or 0),
            "next_review_date": row["next_review_date"],
            "next_review_display": format_ddmmyyyy(row["next_review_date"]) if row["next_review_date"] else None,
            "pronunciation_history": pron_list,
        }

    def _build_lesson_detail(self, conn: sqlite3.Connection, user_id: str, lesson_id: str) -> dict | None:
        l_row = conn.execute(
            "SELECT * FROM lessons WHERE id = ? AND user_id = ?", (lesson_id, user_id)
        ).fetchone()
        if not l_row:
            return None

        w_rows = conn.execute(
            "SELECT * FROM lesson_words WHERE lesson_id = ? AND user_id = ? ORDER BY sort_order ASC, created_at ASC",
            (lesson_id, user_id),
        ).fetchall()
        serialized = [self._serialize_word_row(conn, r) for r in w_rows]

        roots = [w for w in serialized if w["parent_id"] is None]
        children_by_parent: dict[str, list[dict]] = {}
        for w in serialized:
            if w["parent_id"]:
                children_by_parent.setdefault(w["parent_id"], []).append(w)

        for r in roots:
            r["word_forms"] = children_by_parent.get(r["id"], [])

        return {
            "id": l_row["id"],
            "local_date": l_row["local_date"],
            "display_date": format_ddmmyyyy(l_row["local_date"]),
            "created_at": l_row["created_at"],
            "updated_at": l_row["updated_at"],
            "words": roots,
            "total_items": len(serialized),
            "completed_items": sum(1 for w in serialized if w["completed_round"] >= 3),
        }

    # ==================== LƯỢT HỌC 3 VÒNG (STUDY-01) ====================

    def record_study_attempt(
        self,
        user_id: str,
        lesson_word_id: str,
        round_num: int,
        typed_text: str,
        operation_id: str,
        now_utc: datetime | None = None,
    ) -> dict:
        if not operation_id:
            raise ValueError("Thiếu khóa thao tác operation_id.")
        if round_num not in (1, 2, 3):
            raise ValueError("Lượt học phải thuộc 1, 2 hoặc 3.")

        with self._lock, self._connect() as conn:
            existing_op = conn.execute(
                "SELECT * FROM study_attempts WHERE operation_id = ? AND user_id = ?",
                (operation_id, user_id),
            ).fetchone()
            if existing_op:
                word_row = conn.execute(
                    "SELECT * FROM lesson_words WHERE id = ? AND user_id = ?",
                    (existing_op["lesson_word_id"], user_id),
                ).fetchone()
                return {
                    "idempotent_replay": True,
                    "outcome": existing_op["outcome"],
                    "correct_term": word_row["term"] if word_row else "",
                    "word": self._serialize_word_row(conn, word_row) if word_row else None,
                }

            word_row = conn.execute(
                "SELECT * FROM lesson_words WHERE id = ? AND user_id = ?",
                (lesson_word_id, user_id),
            ).fetchone()
            if not word_row:
                raise LookupError("Mục từ không tồn tại hoặc không thuộc tài khoản này.")

            learner = self._get_learner_row(conn, user_id)
            tz_name = learner["timezone"] if learner else "Asia/Ho_Chi_Minh"
            today_local = local_date_for_tz(tz_name, now_utc=now_utc)

            norm_typed = normalize_term(typed_text)
            norm_target = word_row["normalized_term"]

            if not norm_typed:
                raise ValueError("EMPTY_ANSWER:Vui lòng nhập từ hoặc cụm từ trước khi kiểm tra.")

            # Phát hiện gõ lặp từ (ví dụ gõ "robust robust" khi từ mục tiêu là "robust")
            target_tokens = norm_target.split()
            typed_tokens = norm_typed.split()
            if (
                len(typed_tokens) >= 2
                and len(typed_tokens) == len(target_tokens) * 2
                and typed_tokens[: len(target_tokens)] == typed_tokens[len(target_tokens) :]
            ):
                raise ValueError("DUPLICATE_TYPING:Bạn vừa gõ lặp lại từ hai lần. Chỉ cần nhập một lần.")

            is_correct = norm_typed == norm_target
            outcome = "correct" if is_correct else "wrong"
            now_iso = (now_utc or datetime.now(timezone.utc)).isoformat()

            conn.execute(
                """INSERT INTO study_attempts (id, user_id, lesson_word_id, round, outcome, typed_text, attempted_at, operation_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), user_id, lesson_word_id, round_num, outcome, typed_text.strip(), now_iso, operation_id),
            )

            completed_round = int(word_row["completed_round"] or 0)
            wrong_count = int(word_row["wrong_count"] or 0)
            next_review_date = word_row["next_review_date"]

            if is_correct:
                if round_num == completed_round + 1:
                    completed_round = round_num
                elif round_num > completed_round:
                    completed_round = round_num
                if completed_round >= 3:
                    next_review_date = next_day_iso(today_local)
            else:
                # Sai không tính lượt và KHÔNG xóa lượt đã hoàn thành
                wrong_count += 1

            conn.execute(
                """UPDATE lesson_words
                   SET completed_round = ?, wrong_count = ?, next_review_date = ?, updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (completed_round, wrong_count, next_review_date, now_iso, lesson_word_id, user_id),
            )
            conn.execute("UPDATE lessons SET updated_at = ? WHERE id = ?", (now_iso, word_row["lesson_id"]))

            fresh_row = conn.execute("SELECT * FROM lesson_words WHERE id = ?", (lesson_word_id,)).fetchone()
            return {
                "idempotent_replay": False,
                "outcome": outcome,
                "correct_term": fresh_row["term"],
                "word": self._serialize_word_row(conn, fresh_row),
            }

    # ==================== LƯỢT ĐỌC BE/AE (VOICE-01) ====================

    def record_pronunciation_attempt(
        self,
        user_id: str,
        lesson_word_id: str,
        mode: str,
        locale: str,
        example_text: str,
        score: float,
        score_type: str,
        feedback: dict,
        operation_id: str,
    ) -> dict:
        if not operation_id:
            raise ValueError("Thiếu khóa thao tác operation_id.")
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM pronunciation_attempts WHERE operation_id = ? AND user_id = ?",
                (operation_id, user_id),
            ).fetchone()
            if existing:
                return {
                    "idempotent_replay": True,
                    "attempt_id": existing["id"],
                    "score": existing["score"],
                    "score_type": existing["score_type"],
                    "feedback": json.loads(existing["feedback_json"] or "{}"),
                }

            w_row = conn.execute(
                "SELECT id FROM lesson_words WHERE id = ? AND user_id = ?",
                (lesson_word_id, user_id),
            ).fetchone()
            if not w_row:
                raise LookupError("Mục từ không tồn tại hoặc không thuộc tài khoản này.")

            attempt_id = str(uuid.uuid4())
            now = self._now_iso()
            bounded_score = round(max(0.0, min(100.0, float(score))), 1)
            conn.execute(
                """INSERT INTO pronunciation_attempts (
                     id, user_id, lesson_word_id, mode, locale, example_text, score, score_type, feedback_json, operation_id, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    attempt_id,
                    user_id,
                    lesson_word_id,
                    mode,
                    locale,
                    example_text or "",
                    bounded_score,
                    score_type,
                    json.dumps(feedback, ensure_ascii=False),
                    operation_id,
                    now,
                ),
            )
            return {
                "idempotent_replay": False,
                "attempt_id": attempt_id,
                "score": bounded_score,
                "score_type": score_type,
                "feedback": feedback,
            }

    # ==================== SHADOWING HẰNG NGÀY (SHAD-01 / SHAD-02) ====================

    def get_recent_learned_terms(self, user_id: str, limit: int = 20) -> list[str]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """SELECT DISTINCT term FROM lesson_words
                   WHERE user_id = ?
                   ORDER BY updated_at DESC LIMIT ?""",
                (user_id, limit),
            ).fetchall()
            return [r["term"] for r in rows]

    def get_shadowing_set_by_date(self, user_id: str, local_date: str) -> dict | None:
        with self._lock, self._connect() as conn:
            s_row = conn.execute(
                "SELECT * FROM shadowing_sets WHERE user_id = ? AND local_date = ?",
                (user_id, local_date),
            ).fetchone()
            if not s_row:
                return None
            return self._build_shadowing_detail(conn, user_id, s_row)

    def list_shadowing_history(self, user_id: str, limit: int = 14) -> list[dict]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM shadowing_sets WHERE user_id = ? ORDER BY local_date DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "local_date": r["local_date"],
                    "display_date": format_ddmmyyyy(r["local_date"]),
                    "title_en": r["title_en"],
                    "topic": r["topic"],
                    "source": r["source"],
                }
                for r in rows
            ]

    def create_locked_shadowing_set(
        self,
        user_id: str,
        local_date: str,
        title_en: str,
        topic: str,
        source: str,
        sentences: list[dict],
    ) -> dict:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            # Kiểm tra lần nữa trong khóa để tránh race condition khi mở cùng lúc trên Mac & iPhone
            existing = conn.execute(
                "SELECT * FROM shadowing_sets WHERE user_id = ? AND local_date = ?",
                (user_id, local_date),
            ).fetchone()
            if existing:
                return self._build_shadowing_detail(conn, user_id, existing)

            set_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO shadowing_sets (id, user_id, local_date, title_en, topic, source, version, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?)""",
                (set_id, user_id, local_date, title_en, topic, source, now),
            )
            for idx, s in enumerate(sentences, start=1):
                conn.execute(
                    """INSERT INTO shadowing_sentences (
                         id, set_id, position, text_en, chunked_en, translation_vi,
                         context_note, review_terms_json, audio_gb_url, audio_us_url,
                         typing_status, answer_revealed
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'untested', 0)""",
                    (
                        str(uuid.uuid4()),
                        set_id,
                        idx,
                        s["text_en"],
                        s.get("chunked_en", s["text_en"]),
                        s["translation_vi"],
                        s.get("context_note", ""),
                        json.dumps(s.get("review_terms", []), ensure_ascii=False),
                        s.get("audio_gb_url", ""),
                        s.get("audio_us_url", ""),
                    ),
                )
            s_row = conn.execute("SELECT * FROM shadowing_sets WHERE id = ?", (set_id,)).fetchone()
            return self._build_shadowing_detail(conn, user_id, s_row)

    def update_shadowing_sentence_progress(
        self,
        user_id: str,
        sentence_id: str,
        typing_status: str | None = None,
        answer_revealed: bool | None = None,
    ) -> dict:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """SELECT ss.*, st.user_id, st.id AS parent_set_id
                   FROM shadowing_sentences ss
                   JOIN shadowing_sets st ON st.id = ss.set_id
                   WHERE ss.id = ? AND st.user_id = ?""",
                (sentence_id, user_id),
            ).fetchone()
            if not row:
                raise LookupError("Không tìm thấy câu Shadowing.")

            new_status = typing_status if typing_status in ("untested", "matched", "mismatch") else row["typing_status"]
            new_rev = 1 if answer_revealed else int(row["answer_revealed"])
            conn.execute(
                "UPDATE shadowing_sentences SET typing_status = ?, answer_revealed = ? WHERE id = ?",
                (new_status, new_rev, sentence_id),
            )
            s_row = conn.execute("SELECT * FROM shadowing_sets WHERE id = ?", (row["parent_set_id"],)).fetchone()
            return self._build_shadowing_detail(conn, user_id, s_row)

    def record_shadowing_attempt(
        self,
        user_id: str,
        sentence_id: str,
        locale: str,
        score_type: str,
        score: float,
        feedback: dict,
        operation_id: str,
    ) -> dict:
        if not operation_id:
            raise ValueError("Thiếu khóa thao tác operation_id.")
        with self._lock, self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM shadowing_attempts WHERE operation_id = ? AND user_id = ?",
                (operation_id, user_id),
            ).fetchone()
            row = conn.execute(
                """SELECT ss.*, st.user_id, st.id AS parent_set_id
                   FROM shadowing_sentences ss
                   JOIN shadowing_sets st ON st.id = ss.set_id
                   WHERE ss.id = ? AND st.user_id = ?""",
                (sentence_id, user_id),
            ).fetchone()
            if not row:
                raise LookupError("Câu Shadowing không tồn tại hoặc không thuộc tài khoản này.")

            if not existing:
                bounded = round(max(0.0, min(100.0, float(score))), 1)
                conn.execute(
                    """INSERT INTO shadowing_attempts (
                         id, sentence_id, user_id, locale, score_type, score, feedback_json, operation_id, created_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        str(uuid.uuid4()),
                        sentence_id,
                        user_id,
                        locale,
                        score_type,
                        bounded,
                        json.dumps(feedback, ensure_ascii=False),
                        operation_id,
                        self._now_iso(),
                    ),
                )
            s_row = conn.execute("SELECT * FROM shadowing_sets WHERE id = ?", (row["parent_set_id"],)).fetchone()
            return self._build_shadowing_detail(conn, user_id, s_row)

    def _build_shadowing_detail(self, conn: sqlite3.Connection, user_id: str, s_row: sqlite3.Row) -> dict:
        sent_rows = conn.execute(
            "SELECT * FROM shadowing_sentences WHERE set_id = ? ORDER BY position ASC",
            (s_row["id"],),
        ).fetchall()

        sentences = []
        spoken_completed = 0

        for sr in sent_rows:
            att_rows = conn.execute(
                """SELECT locale, score_type, score, feedback_json, created_at
                   FROM shadowing_attempts
                   WHERE sentence_id = ? AND user_id = ?
                   ORDER BY created_at DESC""",
                (sr["id"], user_id),
            ).fetchall()

            if att_rows:
                spoken_completed += 1

            latest_attempt = None
            best_pronunciation = None
            best_transcript_match = None

            for ar in att_rows:
                item = {
                    "locale": ar["locale"],
                    "score_type": ar["score_type"],
                    "score": ar["score"],
                    "feedback": json.loads(ar["feedback_json"] or "{}"),
                    "created_at": ar["created_at"],
                }
                if latest_attempt is None:
                    latest_attempt = item
                if ar["score_type"] == "pronunciation":
                    if best_pronunciation is None or ar["score"] > best_pronunciation:
                        best_pronunciation = ar["score"]
                elif ar["score_type"] == "transcript_match":
                    if best_transcript_match is None or ar["score"] > best_transcript_match:
                        best_transcript_match = ar["score"]

            revealed = bool(sr["answer_revealed"])
            sentences.append(
                {
                    "id": sr["id"],
                    "position": int(sr["position"]),
                    "text_en": sr["text_en"],
                    "chunked_en": sr["chunked_en"] or sr["text_en"],
                    "translation_vi": sr["translation_vi"],
                    "context_note": sr["context_note"],
                    # Chỉ trả nhãn Từ ôn lại sau khi người học đã mở đáp án (Mục 4A)
                    "review_terms": json.loads(sr["review_terms_json"] or "[]") if revealed else [],
                    "typing_status": sr["typing_status"],
                    "answer_revealed": revealed,
                    "spoken_done": bool(att_rows),
                    "latest_attempt": latest_attempt,
                    "best_pronunciation_score": best_pronunciation,
                    "best_transcript_match_score": best_transcript_match,
                }
            )

        return {
            "id": s_row["id"],
            "local_date": s_row["local_date"],
            "display_date": format_ddmmyyyy(s_row["local_date"]),
            "title_en": s_row["title_en"],
            "topic": s_row["topic"],
            "source": s_row["source"],
            "total_sentences": len(sentences),
            "spoken_completed_count": spoken_completed,
            "sentences": sentences,
        }

    # ==================== XUẤT GOOGLE DOCS (DOCS-01) ====================

    def get_or_init_doc_export(
        self,
        user_id: str,
        lesson_id: str,
        recipient_email: str,
        creator_email: str,
        operation_id: str,
    ) -> dict:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            l_row = conn.execute(
                "SELECT id FROM lessons WHERE id = ? AND user_id = ?", (lesson_id, user_id)
            ).fetchone()
            if not l_row:
                raise LookupError("Buổi học không tồn tại hoặc không thuộc tài khoản này.")

            by_op = conn.execute(
                "SELECT * FROM doc_exports WHERE operation_id = ? AND user_id = ?",
                (operation_id, user_id),
            ).fetchone()
            if by_op:
                return dict(by_op)

            # Nếu trước đó đã tạo Google Doc thành công nhưng bước chia sẻ bị lỗi cho cùng buổi học -> tái sử dụng doc_id để không tạo file trùng!
            partial = conn.execute(
                """SELECT * FROM doc_exports
                   WHERE user_id = ? AND lesson_id = ? AND status = 'created_share_failed' AND doc_id != ''
                   ORDER BY updated_at DESC LIMIT 1""",
                (user_id, lesson_id),
            ).fetchone()
            if partial:
                conn.execute(
                    "UPDATE doc_exports SET recipient_email = ?, updated_at = ? WHERE id = ?",
                    (recipient_email, now, partial["id"]),
                )
                refreshed = conn.execute("SELECT * FROM doc_exports WHERE id = ?", (partial["id"],)).fetchone()
                return dict(refreshed)

            exp_id = str(uuid.uuid4())
            conn.execute(
                """INSERT INTO doc_exports (
                     id, user_id, lesson_id, recipient_email, creator_email, status, doc_id, doc_url, error_code, error_message, operation_id, created_at, updated_at
                   ) VALUES (?, ?, ?, ?, ?, 'pending', '', '', '', '', ?, ?, ?)""",
                (exp_id, user_id, lesson_id, recipient_email, creator_email, operation_id, now, now),
            )
            created = conn.execute("SELECT * FROM doc_exports WHERE id = ?", (exp_id,)).fetchone()
            return dict(created)

    def update_doc_export(
        self,
        export_id: str,
        user_id: str,
        status: str,
        doc_id: str = "",
        doc_url: str = "",
        error_code: str = "",
        error_message: str = "",
    ) -> dict:
        now = self._now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """UPDATE doc_exports
                   SET status = ?, doc_id = ?, doc_url = ?, error_code = ?, error_message = ?, updated_at = ?
                   WHERE id = ? AND user_id = ?""",
                (status, doc_id, doc_url, error_code, error_message, now, export_id, user_id),
            )
            row = conn.execute(
                "SELECT * FROM doc_exports WHERE id = ? AND user_id = ?", (export_id, user_id)
            ).fetchone()
            return dict(row)
