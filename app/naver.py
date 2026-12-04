"""네이버 예약 공유 링크 -> 일정 미리보기.

공유 페이지 HTML 속 window.__APOLLO_STATE__ JSON 을 읽는다(로그인·쿠키 없음, 링크 1건씩만 조회).
token 은 예약 열람 열쇠라 저장·출력하지 않는다(로그에는 앞 6자만).
비공식 내부 구조라 네이버가 바꾸면 깨질 수 있다.
"""
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx

log = logging.getLogger(__name__)
KST = timezone(timedelta(hours=9))
TOKEN = r"[A-Za-z0-9_\-]{20,400}"
SHARE_LOC = re.compile(rf"https://booking\.naver\.com/my/share/\d+/({TOKEN})")
SHARE_PATH = re.compile(rf"/my/share/(?:\d+|bookings)/({TOKEN})")
NAVER_ME_PATH = re.compile(r"/[A-Za-z0-9]{1,20}")
STATE = re.compile(r"window\.__APOLLO_STATE__\s*=\s*")
MAX_BYTES = 3 * 1024 * 1024
TIMEOUT = 10
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Mobile Safari/537.36"

NOT_LINK = "네이버 예약 공유 링크가 아닙니다"
CHANGED = "네이버 화면 구조가 바뀌었거나 열 수 없는 링크입니다. 예약 문자를 직접 입력해 주세요"


class BookingError(Exception):
    pass


def _get(url: str) -> httpx.Response:
    """리다이렉트를 따르지 않는 GET, 본문은 MAX_BYTES 까지만. 테스트는 이 함수를 바꿔 끼운다."""
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": UA}) as c:
        with c.stream("GET", url) as r:
            body = b""
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:
                    raise BookingError("응답이 너무 큽니다")
            # iter_bytes 는 이미 압축을 푼 값이다: 압축 헤더를 남기면 .text 에서 다시 풀다 실패한다
            headers = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length")}
            return httpx.Response(r.status_code, headers=headers, content=body)


def _fetch(url: str) -> httpx.Response:
    try:
        return _get(url)
    except httpx.TimeoutException:
        raise BookingError("네이버 응답이 늦습니다. 잠시 뒤 다시 시도해 주세요")
    except httpx.HTTPError as e:
        log.warning("네이버 요청 실패 %s: %s", type(e).__name__, e)  # url 에 token 이 있어 주소는 남기지 않는다
        raise BookingError("네이버에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요")


def resolve_token(raw: str) -> str:
    """허용 목록 검증 후 token 만 꺼낸다. 입력 URL 은 naver.me 1회 요청 외에는 그대로 요청하지 않는다."""
    m = re.search(r"https?://\S+", raw or "")  # 공유 문구 속 링크도 받는다
    if not m:
        raise BookingError(NOT_LINK)
    u = urlsplit(m.group(0).rstrip(").,]>'\""))
    if u.scheme != "https" or u.port or u.username or u.password:
        raise BookingError(NOT_LINK)
    host = (u.hostname or "").lower()
    if host == "booking.naver.com":
        t = SHARE_PATH.fullmatch(u.path)
        if not t:
            raise BookingError(NOT_LINK)
        return t.group(1)
    if host == "naver.me" and NAVER_ME_PATH.fullmatch(u.path):
        r = _fetch(f"https://naver.me{u.path}")  # 주소는 검증한 경로로 직접 만든다(SSRF 방지)
        t = SHARE_LOC.fullmatch(r.headers.get("location", "")) if r.status_code in (301, 302, 303, 307, 308) else None
        if not t:
            raise BookingError(NOT_LINK)
        return t.group(1)
    raise BookingError(NOT_LINK)


def fetch_html(token: str) -> str:
    url = f"https://booking.naver.com/my/share/bookings/{token}"
    for _ in range(3):  # 처음 1회 + 같은 호스트 리다이렉트 최대 2회
        r = _fetch(url)
        if r.status_code in (301, 302, 303, 307, 308):
            nxt = urlsplit(str(httpx.URL(url).join(r.headers.get("location", ""))))
            if nxt.scheme != "https" or nxt.hostname != "booking.naver.com" or nxt.port:
                raise BookingError("허용하지 않은 주소로 이동하려 해 중단했습니다")
            url = f"https://booking.naver.com{nxt.path}" + (f"?{nxt.query}" if nxt.query else "")
            continue
        if r.status_code != 200:
            log.info("네이버 예약 조회 실패 %s token=%s…", r.status_code, token[:6])
            raise BookingError(f"네이버가 오류를 돌려줬습니다(HTTP {r.status_code}). 잠시 뒤 다시 시도해 주세요")
        return r.text
    raise BookingError("리다이렉트가 너무 많습니다")


def extract_state(html: str) -> dict:
    m = STATE.search(html)
    if not m:
        raise BookingError(CHANGED)
    try:
        obj, _ = json.JSONDecoder().raw_decode(html[m.end():])  # 첫 JSON 값만 읽는다(문자열 속 </script>, 중괄호 안전)
    except ValueError:
        raise BookingError(CHANGED)
    if not isinstance(obj, dict):
        raise BookingError(CHANGED)
    return obj


def to_kst(iso: str) -> str:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(KST).strftime("%Y-%m-%dT%H:%M")


def to_event(state: dict) -> dict:
    key = next((k for k in state if k.startswith("BookingDetails:")), None)
    if not key:
        raise BookingError(CHANGED)
    try:
        b = state[key]
        snap = b["snapshotJson"]
        start_iso = snap["startDateTime"]
    except (KeyError, TypeError):
        raise BookingError("예약 시각을 찾지 못했습니다. 이 업종의 예약은 아직 지원하지 않습니다")
    biz = state.get((b.get("business") or {}).get("__ref", ""), {}) or {}
    addr = biz.get("addressJson") or {}
    opts = snap.get("bookingOptionJson") or []
    memo = [f"예약번호 {b['bookingId']}"]
    memo += [f"- {o.get('name')} x{o.get('bookingCount') or 1} ({o.get('sumPrice') or 0:,}원)" for o in opts]
    if opts:
        memo.append(f"합계 {sum(o.get('sumPrice') or 0 for o in opts):,}원")
    if addr.get("roadAddr"):
        memo.append("주소: " + addr["roadAddr"])
    phone = (biz.get("phoneInformationJson") or {}).get("reprPhone")
    if phone:
        memo.append("전화: " + phone)
    memo += [p["desc"] for p in snap.get("bookingPrecautionJson") or [] if p.get("desc")]
    if (biz.get("refundPolicy") or {}).get("desc"):
        memo.append("취소 규정: " + biz["refundPolicy"]["desc"])
    sub = next((v for k, v in (state.get("ROOT_QUERY") or {}).items() if k.startswith("nearSubway") and v), None)
    if sub and sub.get("displayName"):
        exit_no = f" {sub['nearestExitNo']}번 출구" if sub.get("nearestExitNo") else ""
        dist = f" 도보 {sub['walkingDistance']}m" if sub.get("walkingDistance") else ""
        memo.append(f"지하철: {sub['displayName']}{exit_no}{dist}")
    start = to_kst(start_iso)
    end = to_kst(snap["endDateTime"]) if snap.get("endDateTime") else \
        (datetime.fromisoformat(start) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
    status = b.get("bookingStatusCode")
    return {
        "source_uid": f"naver-booking:{b['bookingId']}",
        "title": f"{snap.get('serviceName') or biz.get('serviceName') or b.get('businessDisplayName')} - {snap.get('bizItemName')}",
        "start": start, "end": end,
        "location": addr.get("roadAddr") or "", "lat": addr.get("posLat"), "lng": addr.get("posLong"),
        "memo": "\n".join(memo), "status_code": status,
        "warning": None if status == "RC03" else f"예약 상태 코드가 {status}입니다(취소·변경됐을 수 있습니다)",
    }


def preview(raw: str) -> dict:
    return to_event(extract_state(fetch_html(resolve_token(raw))))
