# 이지캘

예약 링크를 복사하면 일정으로 바꿔 주는 모바일 웹앱(PWA). 현재 지원: 네이버 예약 공유 링크.

- 클립보드 자동 확인(안드로이드 크롬), 붙여넣기 버튼(아이폰), 네이버 앱 '공유' → 이지캘(설치한 안드로이드 PWA)
- 미리보기 확인 후 저장, 같은 예약(`naver-booking:{예약번호}`)은 중복 저장하지 않음
- 폰 캘린더에는 iCal 구독 주소(`/ical/{비밀값}.ics`)로 연결
- 로그인 없음: 기기 쿠키의 무작위 열쇠로 사람을 구분(쿠키를 지우면 일정에 다시 접근 불가)

```bash
pip install -r requirements.txt
EASYCAL_SECURE=0 uvicorn app.main:app --reload   # 로컬(http)에서는 EASYCAL_SECURE=0
python -m pytest -q
```

환경변수: `EASYCAL_DB`(기본 data/easycal.db), `PUBLIC_URL`(구독 주소 앞부분), `EASYCAL_SECURE`(기본 1, 쿠키 Secure).

네이버 공유 페이지의 비공식 내부 데이터(`__APOLLO_STATE__`)를 읽으므로 약관·구조 변경 위험이 있다. 공유 링크 token 은 저장·출력하지 않는다.
