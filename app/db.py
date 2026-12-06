import os
import sqlite3
from contextlib import contextmanager

SCHEMA = """
-- 사람 = 기기 쿠키의 무작위 열쇠(id). ical 은 폰 캘린더 구독 주소용 별도 비밀 값
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, ical TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  source_uid TEXT, title TEXT NOT NULL, start TEXT NOT NULL, "end" TEXT NOT NULL,
  location TEXT NOT NULL DEFAULT '', lat REAL, lng REAL, memo TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS events_source ON events(user_id, source_uid) WHERE source_uid IS NOT NULL;
CREATE INDEX IF NOT EXISTS events_start ON events(user_id, start);
-- 아이폰 단축어용 비밀 키(사람마다 하나). 일정 추가 권한이 있어 구독 주소(ical)와 따로 둔다
CREATE TABLE IF NOT EXISTS shortcut_keys(user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE, key TEXT NOT NULL UNIQUE);
"""


def db_path():
    # 호출 때마다 읽는다: 테스트가 환경변수로 임시 파일을 지정하기 때문
    return os.environ.get("EASYCAL_DB", "data/easycal.db")


@contextmanager
def connect():
    path = db_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(SCHEMA)
