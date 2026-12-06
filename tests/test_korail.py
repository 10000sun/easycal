from types import SimpleNamespace

import pytest
import requests
from fastapi.testclient import TestClient

from app import korail


def ticket(**kw):
    t = dict(train_type_name="KTX", train_no="00101", dep_name="서울", arr_name="부산", dep_date="20261210",
             dep_time="083000", arr_date="20261210", arr_time="111500", car_no="0003", seat_no="5A", seat_no_end=None,
             seat_no_count=1, price=59800, sale_info1="11111", sale_info2="20261206", sale_info3="00001", sale_info4="SECRET")
    t.update(kw)
    return SimpleNamespace(**t)


def fake(login=True, tickets=(), exc=None):
    class Client:
        def __init__(self, kid, pw, auto_login=True):
            assert auto_login is False
            self._session = requests.Session()
            self.out = False

        def login(self):
            if exc:
                raise exc
            return login

        def tickets(self):
            return list(tickets)

        def logout(self):
            self.out = True
    return Client


def test_to_event():
    ev = korail.fetch("1", "pw", fake(tickets=[ticket()]))[0]
    assert ev["title"] == "KTX 101 서울→부산"
    assert (ev["start"], ev["end"]) == ("2026-12-10T08:30", "2026-12-10T11:15")
    assert ev["source_uid"] == "korail:11111-20261206-00001" and "SECRET" not in str(ev)
    assert "좌석 3호차 5A" in ev["memo"] and "59,800원" in ev["memo"] and ev["location"] == "서울역"


def test_overnight_and_group():
    ev = korail.fetch("1", "pw", fake(tickets=[ticket(arr_date="20261211", arr_time="003000", seat_no_count=2, seat_no_end="5B")]))[0]
    assert ev["end"] == "2026-12-11T00:30" and "5A~5B (2명)" in ev["memo"]


@pytest.mark.parametrize("client,msg", [
    (fake(login=False), "로그인에 실패"),
    (fake(exc=requests.ConnectionError()), "연결하지 못했습니다"),
    (fake(exc=KeyError("x")), "형식이 바뀌었습니다"),
])
def test_errors(client, msg):
    with pytest.raises(korail.KorailError, match=msg):
        korail.fetch("1", "pw", client)


def test_api(tmp_path, monkeypatch):
    monkeypatch.setenv("EASYCAL_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("EASYCAL_SECURE", "0")
    monkeypatch.setattr(korail, "fetch", lambda i, p: [korail.to_event(ticket())])
    from app.main import app
    with TestClient(app) as c:
        evs = c.post("/api/korail/tickets", json={"id": "1", "pw": "pw"}).json()
        assert evs[0]["duplicate"] is False
        assert c.post("/api/events", json=evs[0]).status_code == 201
        assert c.post("/api/korail/tickets", json={"id": "1", "pw": "pw"}).json()[0]["duplicate"] is True
