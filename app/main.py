import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from icalendar import Calendar, Event
from pydantic import BaseModel, Field, field_validator

from . import db, korail, naver

COOKIE = "ec_key"
KST = naver.KST


@asynccontextmanager
async def lifespan(_):
    db.init()
    yield


app = FastAPI(lifespan=lifespan)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def current_user(request: Request, response: Response) -> str:
    """기기 쿠키 열쇠로 사람을 가린다. 없으면 새로 만든다.
    shortcut: 쿠키를 지우면 일정에 다시 접근할 수 없다, 여러 기기 동기화가 필요해지면 calmonis 의 소셜 로그인을 붙인다."""
    key = request.cookies.get(COOKIE, "")
    with db.connect() as con:
        if key and con.execute("SELECT 1 FROM users WHERE id=?", (key,)).fetchone():
            return key
        key = secrets.token_urlsafe(32)
        con.execute("INSERT INTO users(id,ical,created_at) VALUES(?,?,?)", (key, secrets.token_urlsafe(32), now()))
    response.set_cookie(COOKIE, key, max_age=10 * 365 * 86400, httponly=True, samesite="lax",
                        secure=os.environ.get("EASYCAL_SECURE", "1") == "1")
    return key


class EventIn(BaseModel):
    source_uid: str | None = Field(default=None, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    start: str
    end: str
    location: str = Field(default="", max_length=300)
    lat: float | None = None
    lng: float | None = None
    memo: str = Field(default="", max_length=5000)

    @field_validator("start", "end")
    @classmethod
    def _dt(cls, v):
        datetime.strptime(v, "%Y-%m-%dT%H:%M")
        return v


class LinkIn(BaseModel):
    text: str = Field(max_length=2000)


def _exists(con, uid, source_uid):
    return source_uid and con.execute("SELECT 1 FROM events WHERE user_id=? AND source_uid=?", (uid, source_uid)).fetchone()


@app.get("/api/me")
def me(request: Request, uid=Depends(current_user)):
    base = os.environ.get("PUBLIC_URL", "").rstrip("/") or str(request.base_url).rstrip("/")
    with db.connect() as con:
        tok = con.execute("SELECT ical FROM users WHERE id=?", (uid,)).fetchone()["ical"]
        row = con.execute("SELECT key FROM shortcut_keys WHERE user_id=?", (uid,)).fetchone()
        if not row:
            con.execute("INSERT INTO shortcut_keys(user_id,key) VALUES(?,?)", (uid, secrets.token_urlsafe(24)))
            row = con.execute("SELECT key FROM shortcut_keys WHERE user_id=?", (uid,)).fetchone()
    return {"ical": f"{base}/ical/{tok}.ics", "shortcut_key": row["key"]}


@app.post("/api/naver/preview")
async def naver_preview(body: LinkIn, uid=Depends(current_user)):
    try:
        ev = await run_in_threadpool(naver.preview, body.text)
    except naver.BookingError as e:
        raise HTTPException(422, str(e))
    with db.connect() as con:
        ev["duplicate"] = bool(_exists(con, uid, ev["source_uid"]))
    return ev


class KorailIn(BaseModel):
    id: str = Field(min_length=1, max_length=100)
    pw: str = Field(min_length=1, max_length=100)


@app.post("/api/korail/tickets")
async def korail_tickets(body: KorailIn, uid=Depends(current_user)):
    """코레일 승차권 목록 -> 일정 미리보기 목록. 비밀번호는 이 요청에서만 쓰고 버린다."""
    try:
        evs = await run_in_threadpool(korail.fetch, body.id, body.pw)
    except korail.KorailError as e:
        raise HTTPException(422, str(e))
    with db.connect() as con:
        for ev in evs:
            ev["duplicate"] = bool(_exists(con, uid, ev["source_uid"]))
    return evs


@app.get("/api/events")
def list_events(uid=Depends(current_user)):
    with db.connect() as con:
        return [dict(r) for r in con.execute(
            'SELECT id,source_uid,title,start,"end",location,lat,lng,memo FROM events WHERE user_id=? ORDER BY start', (uid,))]


@app.post("/api/events", status_code=201)
def add_event(e: EventIn, uid=Depends(current_user)):
    with db.connect() as con:
        if _exists(con, uid, e.source_uid):
            raise HTTPException(409, "이미 추가된 예약입니다")
        return {"id": _insert(con, uid, e)}


def _insert(con, uid, e: EventIn):
    return con.execute(
        'INSERT INTO events(user_id,source_uid,title,start,"end",location,lat,lng,memo,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',
        (uid, e.source_uid, e.title, e.start, max(e.start, e.end), e.location, e.lat, e.lng, e.memo, now())).lastrowid


class ShortcutIn(BaseModel):
    key: str = Field(max_length=100)
    text: str = Field(max_length=2000)
    save: bool = False


def _when(s, e):
    d = datetime.fromisoformat(s)
    end = e[11:] if e[:10] == s[:10] else e.replace("T", " ")
    return f"{d.month}월 {d.day}일({'월화수목금토일'[d.weekday()]}) {s[11:]}–{end}"


@app.post("/api/shortcut")
async def shortcut(body: ShortcutIn):
    """아이폰 단축어(공유 메뉴)용: save=false 면 확인 문구, true 면 저장. 단축어가 그대로 보여 주도록 늘 message 로 답한다.
    키는 주소가 아니라 본문으로 받는다(접속 로그에 남지 않게)."""
    with db.connect() as con:
        row = con.execute("SELECT user_id FROM shortcut_keys WHERE key=?", (body.key,)).fetchone()
    if not row:
        return {"ok": False, "message": "단축어 키가 맞지 않습니다. 이지캘 앱에서 키를 다시 복사해 주세요"}
    try:
        ev = await run_in_threadpool(naver.preview, body.text)
    except naver.BookingError as e:
        return {"ok": False, "message": str(e)}
    with db.connect() as con:
        if _exists(con, row["user_id"], ev["source_uid"]):
            return {"ok": False, "message": "이미 추가된 예약입니다"}
        if body.save:
            _insert(con, row["user_id"], EventIn(**ev))
            return {"ok": True, "message": f"✅ 추가했습니다\n{ev['title']}"}
    lines = [ev["title"], _when(ev["start"], ev["end"]), ev["location"], ev["warning"] or "", "캘린더에 추가할까요?"]
    return {"ok": True, "message": "\n".join(x for x in lines if x)}


@app.delete("/api/events/{eid}", status_code=204)
def del_event(eid: int, uid=Depends(current_user)):
    with db.connect() as con:
        if not con.execute("DELETE FROM events WHERE id=? AND user_id=?", (eid, uid)).rowcount:
            raise HTTPException(404)


def _utc(v):
    return datetime.fromisoformat(v).replace(tzinfo=KST).astimezone(timezone.utc)


@app.get("/ical/{token}.ics")
def feed(token: str):
    """폰 캘린더(구글·아이폰)에 '구독 캘린더'로 넣는 주소. 캘린더 앱은 쿠키를 못 보내 주소 자체가 열쇠다."""
    with db.connect() as con:
        row = con.execute("SELECT id FROM users WHERE ical=?", (token,)).fetchone()
        if not row:
            raise HTTPException(404)
        rows = con.execute('SELECT * FROM events WHERE user_id=? ORDER BY start LIMIT 5000', (row["id"],)).fetchall()
    cal = Calendar()
    cal.add("prodid", "-//easycal//KR")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", "이지캘 예약")
    cal.add("refresh-interval", timedelta(hours=1), parameters={"VALUE": "DURATION"})  # 캘린더 앱에 1시간마다 새로 받으라고 알린다(앱이 따를 때만)
    cal.add("x-published-ttl", "PT1H")
    for r in rows:
        ev = Event()
        ev.add("uid", f"easycal-{r['id']}@easycal")
        ev.add("dtstamp", datetime.now(timezone.utc))
        ev.add("summary", r["title"])
        ev.add("dtstart", _utc(r["start"]))
        ev.add("dtend", _utc(r["end"]) if r["end"] > r["start"] else _utc(r["start"]) + timedelta(hours=1))
        if r["location"]:
            ev.add("location", r["location"])
        if r["lat"] is not None and r["lng"] is not None:
            ev.add("geo", (r["lat"], r["lng"]))
        if r["memo"]:
            ev.add("description", r["memo"])
        cal.add_component(ev)
    return Response(cal.to_ical(), media_type="text/calendar; charset=utf-8")


app.mount("/", StaticFiles(directory="static", html=True), name="static")
