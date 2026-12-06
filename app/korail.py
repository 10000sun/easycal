"""코레일톡 로그인으로 내 승차권 목록 가져오기(비공식 앱 API, korail2-ncard 라이브러리).

비밀번호는 이 요청 안에서 로그인에만 쓰고 저장·로그하지 않는다. 코레일이 앱을 바꾸면 예고 없이 멈출 수 있다.
"""
import functools
import logging

import requests
from korail2 import Korail
from korail2.korail2 import KorailError as _LibError

log = logging.getLogger(__name__)


class KorailError(Exception):
    pass


def _dt(date, time):
    return f"{date[:4]}-{date[4:6]}-{date[6:8]}T{time[:2]}:{time[2:4]}"


def to_event(t) -> dict:
    count = int(t.seat_no_count or 1)
    seat = f"{int(t.car_no)}호차 {t.seat_no}" + (f"~{t.seat_no_end}" if count > 1 and t.seat_no_end else "")
    # 승차권 번호는 앞 세 칸만: 네 번째(h_orgtk_ret_pwd)는 반환용 비밀번호라 쓰지 않는다
    ticket_no = f"{t.sale_info1}-{t.sale_info2}-{t.sale_info3}"
    memo = [f"좌석 {seat}" + (f" ({count}명)" if count > 1 else ""), f"{t.dep_name} {t.dep_time[:2]}:{t.dep_time[2:4]} 출발 → {t.arr_name} {t.arr_time[:2]}:{t.arr_time[2:4]} 도착"]
    if t.price:
        memo.append(f"금액 {int(t.price):,}원")
    memo.append(f"승차권 번호 {ticket_no}")
    return {
        "source_uid": f"korail:{ticket_no}",
        "title": f"{t.train_type_name} {int(t.train_no)} {t.dep_name}→{t.arr_name}",
        "start": _dt(t.dep_date, t.dep_time), "end": _dt(t.arr_date or t.dep_date, t.arr_time),
        "location": f"{t.dep_name}역", "lat": None, "lng": None, "memo": "\n".join(memo),
    }


def fetch(korail_id: str, korail_pw: str, client=Korail) -> list[dict]:
    """로그인 -> 승차권 목록 -> 로그아웃. client 는 테스트가 바꿔 끼운다."""
    k = client(korail_id, korail_pw, auto_login=False)
    k._session.request = functools.partial(k._session.request, timeout=15)  # 라이브러리에 타임아웃이 없다
    try:
        if not k.login():
            raise KorailError("코레일 로그인에 실패했습니다. 아이디(회원번호·전화번호·이메일)와 비밀번호를 확인해 주세요")
        try:
            tickets = k.tickets() or []
        except _LibError as e:
            raise KorailError(f"코레일이 오류를 돌려줬습니다({e}). 잠시 뒤 다시 시도해 주세요")
        return [to_event(t) for t in tickets]
    except requests.RequestException:
        raise KorailError("코레일에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요")
    except (KeyError, IndexError, TypeError, ValueError) as e:
        log.warning("코레일 응답 해석 실패 %s", type(e).__name__)
        raise KorailError("코레일 응답 형식이 바뀌었습니다. 이 기능을 고쳐야 합니다")
    finally:
        try:
            k.logout()
        except Exception:
            pass
