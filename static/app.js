const $ = (id) => document.getElementById(id);
const LINK = /https:\/\/(naver\.me|booking\.naver\.com)\/\S+/;
const DAYS = "일월화수목금토";
let current = null;

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = r.status === 204 ? null : await r.json().catch(() => null);
  if (!r.ok) throw new Error(body?.detail && typeof body.detail === "string" ? body.detail : "잠시 뒤 다시 시도해 주세요");
  return body;
}

// 시트: 열려 있는 동안 뒤 화면은 스크롤·터치가 안 되고, 바깥(어두운 곳)을 누르면 닫힌다
let scrollY = 0;
function openSheet(el) {
  scrollY = window.scrollY;
  document.body.classList.add("locked");  // 아이폰은 overflow:hidden 만으로 스크롤이 안 막혀 body 를 고정한다
  document.body.style.top = `-${scrollY}px`;
  el.hidden = false;
  fitSheet();
}
function unlock() {
  if (document.querySelector(".sheet:not([hidden]):not(.closing)")) return;
  document.body.classList.remove("locked");
  document.body.style.top = "";
  window.scrollTo(0, scrollY);
}
// 내려가는 애니메이션이 끝난 뒤에 숨긴다
function closeSheet(el) {
  document.activeElement?.blur();  // 자판 내리기
  if (el.hidden || matchMedia("(prefers-reduced-motion: reduce)").matches) { el.hidden = true; unlock(); return; }
  el.classList.add("closing");
  el.addEventListener("animationend", () => { el.hidden = true; el.classList.remove("closing"); unlock(); }, { once: true });
}
document.querySelectorAll(".sheet").forEach((el) => el.addEventListener("click", (e) => { if (e.target === el) closeSheet(el); }));
// 자판이 올라오면 보이는 영역(visualViewport)에 시트를 맞춰 자판 위에 놓는다
function fitSheet() {
  const vv = window.visualViewport;
  if (!vv) return;
  document.querySelectorAll(".sheet").forEach((el) => { el.style.top = vv.offsetTop + "px"; el.style.height = vv.height + "px"; });
}
window.visualViewport?.addEventListener("resize", fitSheet);
window.visualViewport?.addEventListener("scroll", fitSheet);

function say(text, err = false) { $("msg").textContent = text; $("msg").className = err ? "err" : ""; }

function dayLabel(s) { const d = new Date(s); return `${d.getMonth() + 1}월 ${d.getDate()}일 ${DAYS[d.getDay()]}요일`; }

// 날짜별로 묶은 목록(캘린더 앱의 목록 보기처럼). action(ev) 은 오른쪽 버튼
function agenda(ul, rows, action, empty) {
  const out = [];
  let day = "";
  for (const ev of rows) {
    if (ev.start.slice(0, 10) !== day) {
      day = ev.start.slice(0, 10);
      const h = document.createElement("li"); h.className = "day"; h.textContent = dayLabel(ev.start); out.push(h);
    }
    const li = document.createElement("li"), t = document.createElement("span"), info = document.createElement("span");
    const b = document.createElement("b"), small = document.createElement("small");
    li.className = "ev"; t.className = "time"; info.className = "grow";
    t.innerHTML = `${ev.start.slice(11, 16)}<br><small>${ev.end.slice(11, 16)}</small>`;
    b.textContent = ev.title;
    small.textContent = ev.location || "";
    info.append(b, small);
    li.append(t, info, action(ev));
    out.push(li);
  }
  ul.replaceChildren(...out);
  if (!rows.length) ul.innerHTML = `<li class="empty">${empty}</li>`;
}

function time(s, e) { return s.slice(11, 16) + (e && e !== s ? ` – ${e.slice(0, 10) === s.slice(0, 10) ? e.slice(11, 16) : e.replace("T", " ")}` : ""); }

async function check(text) {
  const m = (text || "").match(LINK);
  if (!m) return say("네이버 예약 공유 링크가 아닙니다", true);
  localStorage.setItem("ec_last", m[0]);
  $("link").value = m[0];  // 같은 클립보드 링크로 반복 조회하지 않는다
  say("예약 내용을 읽는 중…");
  $("preview").hidden = true;
  try {
    show(await api("/api/naver/preview", { method: "POST", body: JSON.stringify({ text }) }));
  } catch (e) { say(e.message, true); }
}

function show(ev) {
  current = ev;
  $("p-title").textContent = ev.title;
  $("p-when").textContent = `${dayLabel(ev.start)} ${time(ev.start, ev.end)}`;
  $("p-where").textContent = ev.location || "-";
  $("p-memo").textContent = ev.memo;
  $("p-warn").hidden = !ev.warning;
  $("p-warn").textContent = ev.warning || "";
  $("save").disabled = ev.duplicate;
  $("save").textContent = ev.duplicate ? "추가됨" : "추가";
  say(ev.duplicate ? "이미 추가된 예약입니다" : "내용을 확인하고 추가해 주세요");
  $("preview").hidden = false;
  $("preview").scrollIntoView({ behavior: "smooth" });
}

async function load() {
  const now = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);  // 한국 시각 문자열과 비교
  const all = await api("/api/events");
  const del = (ev) => {
    const b = document.createElement("button");
    b.className = "bar-btn danger"; b.textContent = "삭제"; b.setAttribute("aria-label", ev.title + " 삭제");
    b.onclick = async () => { if (confirm("이 일정을 삭제할까요?")) { await api(`/api/events/${ev.id}`, { method: "DELETE" }); load(); } };
    return b;
  };
  agenda($("list"), all.filter((e) => e.end >= now), del, "예정된 일정이 없습니다");
  agenda($("past"), all.filter((e) => e.end < now).reverse(), del, "없음");
}

// 권한을 이미 받은 브라우저(안드로이드 크롬)만 자동으로 읽는다. 아이폰 사파리는 읽을 때마다 '붙여넣기' 확인이 떠서 자동으로 읽지 않는다
async function clipState() {
  try { return (await navigator.permissions.query({ name: "clipboard-read" })).state; } catch { return "unsupported"; }
}

async function readClipboard(manual) {
  if (!manual && (await clipState()) !== "granted") return;
  try {
    const text = await navigator.clipboard.readText();
    const m = text.match(LINK);
    if (m && (manual || m[0] !== localStorage.getItem("ec_last"))) return check(text);
    if (manual) say(m ? "" : "클립보드에 네이버 예약 링크가 없습니다", !m);
    showAuto();
  } catch {
    // 아이폰 등은 버튼을 눌러야만 읽을 수 있다
    if (manual) say("클립보드를 읽지 못했습니다. 아래 칸에 직접 붙여넣어 주세요", true);
  }
}

$("paste").onclick = () => readClipboard(true);
$("form").onsubmit = (e) => { e.preventDefault(); check($("link").value); };
$("cancel").onclick = () => { $("preview").hidden = true; say(""); };
$("save").onclick = async () => {
  $("save").disabled = true;
  try {
    const { warning, status_code, duplicate, ...ev } = current;
    await api("/api/events", { method: "POST", body: JSON.stringify(ev) });
    $("preview").hidden = true;
    $("link").value = "";
    say("추가했습니다");
    load();
  } catch (e) { say(e.message, true); $("save").disabled = false; }
};
// 코레일: 로그인 -> 승차권 목록 -> 하나씩 추가
$("korail-open").onclick = () => { openSheet($("korail-sheet")); $("k-id").focus(); };
$("korail-cancel").onclick = () => { closeSheet($("korail-sheet")); };
$("korail-close").onclick = () => { $("korail-result").hidden = true; };
$("korail-form").onsubmit = async (e) => {
  e.preventDefault();
  $("korail-go").disabled = true;
  $("korail-go").textContent = "가져오는 중…";
  try {
    const evs = await api("/api/korail/tickets", { method: "POST", body: JSON.stringify({ id: $("k-id").value.trim(), pw: $("k-pw").value }) });
    closeSheet($("korail-sheet"));
    say(evs.length ? "추가할 승차권을 골라 주세요" : "예매한 승차권이 없습니다");
    agenda($("korail-list"), evs, (ev) => {
      const add = document.createElement("button");
      add.className = "bar-btn strong";
      const done = () => { add.disabled = true; add.textContent = "추가됨"; };
      add.textContent = "추가";
      if (ev.duplicate) done();
      add.onclick = async () => {
        add.disabled = true;
        try { const { duplicate, ...body } = ev; await api("/api/events", { method: "POST", body: JSON.stringify(body) }); done(); load(); }
        catch (err) { say(err.message, true); add.disabled = false; }
      };
      return add;
    }, "");
    $("korail-result").hidden = !evs.length;
    if (evs.length) $("korail-result").scrollIntoView({ behavior: "smooth" });
  } catch (err) { alert(err.message); }
  finally { $("k-pw").value = ""; $("korail-go").disabled = false; $("korail-go").textContent = "가져오기"; }
};
$("sc-open").onclick = (e) => { e.preventDefault(); openSheet($("sc-sheet")); };
$("sc-close").onclick = () => { closeSheet($("sc-sheet")); };
$("sc-copy").onclick = async () => {
  try { await navigator.clipboard.writeText($("sc-key").textContent); $("sc-copy").textContent = "복사됨"; }
  catch { prompt("아래 키를 복사하세요", $("sc-key").textContent); }
};
$("copy-ical").onclick = async () => {
  try { await navigator.clipboard.writeText($("copy-ical").dataset.url); alert("주소를 복사했습니다"); }
  catch { prompt("아래 주소를 복사하세요", $("copy-ical").dataset.url); }
};

// 앱으로 돌아올 때마다 클립보드를 확인한다(안드로이드 크롬은 한 번 허용하면 자동)
// 앱으로 돌아와 화면이 포커스를 받을 때 읽는다(포커스 전에는 크롬도 읽기를 거절한다)
addEventListener("focus", () => { if (!$("app").hidden) readClipboard(false); });

async function showAuto() { $("auto").hidden = (await clipState()) !== "prompt"; }
$("auto").onclick = () => readClipboard(true);  // 첫 읽기 때 크롬이 권한을 묻는다. 허용하면 다음부터 자동

// 처음에는 폰 캘린더 연결 화면부터 보여 준다. 연결했다고 누르면 이 기기에 기억한다
let pending = "";
function screen(setup) {
  $("setup").hidden = !setup;
  $("app").hidden = setup;
  $("settings").hidden = setup;
  if (!setup) { showAuto(); if (pending) { check(pending); pending = ""; } else readClipboard(false); }
}
// 홈 화면 앱이 아니면(그냥 링크로 열었으면) 설치 안내를 띄운다. 안드로이드는 설치 창을 바로, 아이폰은 방법 안내(웹에서 직접 설치 불가)
const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
const ios = /iPhone|iPad|iPod/.test(navigator.userAgent);
let installEvt = null;
if (!standalone && ios) $("install").hidden = false;
addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installEvt = e; if (!standalone) $("install").hidden = false; });
addEventListener("appinstalled", () => { $("install").hidden = true; });
$("install-btn").onclick = async () => {
  if (installEvt) { installEvt.prompt(); if ((await installEvt.userChoice).outcome === "accepted") $("install").hidden = true; installEvt = null; }
  else openSheet($("ios-guide"));
};
$("ios-close").onclick = () => { closeSheet($("ios-guide")); };

$("start").onclick = () => { localStorage.setItem("ec_linked", "1"); screen(false); };
$("relink").onclick = (e) => { e.preventDefault(); screen(true); scrollTo(0, 0); };

(async () => {
  const { ical, shortcut_key } = await api("/api/me");
  $("sc-key").textContent = shortcut_key;
  $("sc-url").textContent = location.origin + "/api/shortcut";
  const webcal = ical.replace(/^https?:/, "webcal:");
  $("webcal").href = webcal;
  $("gcal").href = "https://calendar.google.com/calendar/r?cid=" + encodeURIComponent(webcal);
  $("copy-ical").dataset.url = ical;
  load();
  const q = new URLSearchParams(location.search);  // 네이버 앱 '공유' → 이지캘(설치한 안드로이드 PWA)
  const shared = [q.get("url"), q.get("text"), q.get("title")].filter(Boolean).join(" ");
  if (shared) { history.replaceState(null, "", "/"); pending = shared; }
  screen(!localStorage.getItem("ec_linked"));
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js");
})();
