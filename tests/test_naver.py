import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import naver

TOKEN = "FAKE_" + "a1B2-c3_D4" * 17  # 가짜 토큰(175자)
SHARE = f"https://booking.naver.com/my/share/123456/{TOKEN}"


def state(start="2026-12-05T14:00:00+09:00", end="2026-12-05T14:30:00+09:00", status="RC03", **snap):
    return {
        "Business:123456": {
            "serviceName": "가짜 네일", "addressJson": {"roadAddr": "부산 서구 도로 1", "posLat": 35.22, "posLong": 129.0},
            "phoneInformationJson": {"reprPhone": "051-000-0000"}, "refundPolicy": {"desc": "전날까지 취소 가능 }</script>"},
        },
        "BookingDetails:9999": {
            "bookingId": "9999", "bookingStatusCode": status, "business": {"__ref": "Business:123456"},
            "snapshotJson": {"startDateTime": start, "endDateTime": end, "bizItemName": "젤 네일", "serviceName": "가짜 네일",
                             "bookingOptionJson": [{"name": "제거", "price": 10000, "bookingCount": 1, "sumPrice": 10000},
                                                   {"name": "아트", "price": 5000, "bookingCount": 2, "sumPrice": 10000}],
                             "bookingPrecautionJson": [{"title": None, "desc": "10분 전 도착 {중괄호}"}], **snap},
        },
        "ROOT_QUERY": {"account": None, 'nearSubway({"x":1})': {"displayName": "수정역", "nearestExitNo": "2", "walkingDistance": 67}},
    }


def html(st, indent=None):
    return f"<html><head><meta property='og:title' content='예약'></head><body><script>window.__APOLLO_STATE__ = {json.dumps(st, ensure_ascii=False, indent=indent)};window.x={{}}</script></body></html>"


@pytest.fixture
def fake(monkeypatch):
    """naver._get 를 가짜로: {url: Response} 표. 실제 네이버에 접속하지 않는다."""
    table, seen = {}, []

    def get(url):
        seen.append(url)
        if url not in table:
            raise AssertionError(f"예상 밖 요청 {url}")
        r = table[url]
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(naver, "_get", get)
    return table, seen


def ok(text):
    return httpx.Response(200, text=text)


def redirect(loc, code=307):
    return httpx.Response(code, headers={"location": loc})


DATA = f"https://booking.naver.com/my/share/bookings/{TOKEN}"


@pytest.mark.parametrize("indent", [None, 2])
def test_normal(fake, indent):
    fake[0][DATA] = ok(html(state(), indent))
    ev = naver.preview(SHARE)
    assert ev["source_uid"] == "naver-booking:9999"
    assert ev["title"] == "가짜 네일 - 젤 네일"
    assert (ev["start"], ev["end"]) == ("2026-12-05T14:00", "2026-12-05T14:30")
    assert ev["location"] == "부산 서구 도로 1" and ev["lat"] == 35.22
    assert "합계 20,000원" in ev["memo"] and "- 아트 x2 (10,000원)" in ev["memo"]
    assert "10분 전 도착 {중괄호}" in ev["memo"] and "</script>" in ev["memo"]
    assert "수정역 2번 출구 도보 67m" in ev["memo"] and "051-000-0000" in ev["memo"]
    assert TOKEN not in json.dumps(ev) and ev["warning"] is None


def test_timezone_z_and_missing_end(fake):
    fake[0][DATA] = ok(html(state(start="2026-12-05T05:00:00Z", end=None)))
    ev = naver.preview(SHARE)
    assert (ev["start"], ev["end"]) == ("2026-12-05T14:00", "2026-12-05T15:00")


def test_naver_me(fake):
    t, seen = fake
    t["https://naver.me/AbC12"] = redirect(SHARE)
    t[DATA] = ok(html(state()))
    assert naver.preview("[네이버 예약] 확인하세요 https://naver.me/AbC12")["source_uid"] == "naver-booking:9999"
    assert seen == ["https://naver.me/AbC12", DATA]


def test_bookings_path_and_status_warning(fake):
    fake[0][DATA] = ok(html(state(status="RC04")))
    assert "RC04" in naver.preview(DATA)["warning"]


@pytest.mark.parametrize("url", [
    "http://booking.naver.com/my/share/1/" + TOKEN,          # https 아님
    "https://evil.com/my/share/1/" + TOKEN,                   # 다른 호스트
    "https://booking.naver.com.evil.com/my/share/1/" + TOKEN,
    "https://booking.naver.com/my/share/1/../../admin/" + TOKEN,  # 경로 이탈
    "https://booking.naver.com/my/share/1/short",             # token 형식 위반
    "https://booking.naver.com/my/share/1/" + TOKEN + "%2F..",
    "https://booking.naver.com:8443/my/share/1/" + TOKEN,
    "https://naver.me/../x", "그냥 글자",
])
def test_rejects_without_request(fake, url):
    with pytest.raises(naver.BookingError, match=naver.NOT_LINK):
        naver.preview(url)
    assert fake[1] == []


@pytest.mark.parametrize("loc", ["https://evil.com/my/share/1/" + TOKEN, "https://booking.naver.com/other/" + TOKEN,
                                 "http://booking.naver.com/my/share/1/" + TOKEN])
def test_naver_me_bad_location(fake, loc):
    fake[0]["https://naver.me/AbC12"] = redirect(loc)
    with pytest.raises(naver.BookingError, match=naver.NOT_LINK):
        naver.preview("https://naver.me/AbC12")
    assert fake[1] == ["https://naver.me/AbC12"]


def test_redirect_other_host(fake):
    fake[0][DATA] = redirect("https://evil.com/x")
    with pytest.raises(naver.BookingError, match="허용하지 않은"):
        naver.preview(SHARE)


def test_redirect_loop(fake):
    fake[0][DATA] = redirect(DATA)
    with pytest.raises(naver.BookingError, match="너무 많"):
        naver.preview(SHARE)
    assert len(fake[1]) == 3


def test_errors(fake):
    fake[0][DATA] = httpx.Response(500)
    with pytest.raises(naver.BookingError, match="HTTP 500"):
        naver.preview(SHARE)
    fake[0][DATA] = httpx.ConnectTimeout("t")
    with pytest.raises(naver.BookingError, match="잠시 뒤"):
        naver.preview(SHARE)
    for body in ("<html>로그인</html>", html({"ROOT_QUERY": {}})):
        fake[0][DATA] = ok(body)
        with pytest.raises(naver.BookingError, match="구조가 바뀌"):
            naver.preview(SHARE)


def test_size_limit(monkeypatch):
    """실제 _get 의 크기 상한: 네트워크 대신 httpx MockTransport."""
    big = b"x" * (naver.MAX_BYTES + 1)
    real = httpx.Client
    monkeypatch.setattr(naver.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=big)), **kw))
    with pytest.raises(naver.BookingError, match="너무 큽니다"):
        naver._get(DATA)


def test_gzip_response(monkeypatch):
    """실제 _get 이 gzip 응답을 한 번만 푼다(서버에서 '연결하지 못했습니다'로 실패했던 경우)."""
    import gzip
    body = gzip.compress(html(state()).encode())
    real = httpx.Client
    monkeypatch.setattr(naver.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, content=body, headers={"content-encoding": "gzip"})), **kw))
    assert "__APOLLO_STATE__" in naver._get(DATA).text


def test_api_flow(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("EASYCAL_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("EASYCAL_SECURE", "0")
    from app.main import app
    fake[0][DATA] = ok(html(state()))
    with TestClient(app) as c:
        ev = c.post("/api/naver/preview", json={"text": SHARE}).json()
        assert ev["duplicate"] is False
        assert c.post("/api/events", json=ev).status_code == 201
        assert c.post("/api/naver/preview", json={"text": SHARE}).json()["duplicate"] is True
        r = c.post("/api/events", json=ev)
        assert r.status_code == 409 and r.json()["detail"] == "이미 추가된 예약입니다"
        assert c.post("/api/naver/preview", json={"text": "https://evil.com"}).status_code == 422
        ics = c.get(c.get("/api/me").json()["ical"].split("testserver")[1]).text
        assert "가짜 네일 - 젤 네일" in ics and "DTSTART:20261205T050000Z" in ics and TOKEN not in ics
        with TestClient(app) as other:  # 다른 기기(쿠키)에는 안 보인다
            assert other.get("/api/events").json() == []
        eid = c.get("/api/events").json()[0]["id"]
        assert c.delete(f"/api/events/{eid}").status_code == 204


def test_shortcut(fake, tmp_path, monkeypatch):
    monkeypatch.setenv("EASYCAL_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("EASYCAL_SECURE", "0")
    from app.main import app
    fake[0][DATA] = ok(html(state()))
    with TestClient(app) as c:
        key = c.get("/api/me").json()["shortcut_key"]
        assert c.get("/api/me").json()["shortcut_key"] == key
        assert c.post("/api/shortcut", json={"key": "x", "text": SHARE}).json()["ok"] is False
        r = c.post("/api/shortcut", json={"key": key, "text": SHARE}).json()
        assert r["ok"] and "12월 5일(토) 14:00–14:30" in r["message"] and "추가할까요" in r["message"]
        assert c.get("/api/events").json() == []
        assert c.post("/api/shortcut", json={"key": key, "text": SHARE, "save": True}).json()["ok"]
        assert len(c.get("/api/events").json()) == 1
        assert c.post("/api/shortcut", json={"key": key, "text": SHARE, "save": True}).json()["message"] == "이미 추가된 예약입니다"
        assert "공유 링크가 아닙니다" in c.post("/api/shortcut", json={"key": key, "text": "hi"}).json()["message"]
