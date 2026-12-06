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

function say(text, err = false) { $("msg").textContent = text; $("msg").className = err ? "err" : ""; }

function dateBlock(s) {
  const d = new Date(s), el = document.createElement("div");
  el.className = "date";
  el.append(...[`${d.getMonth() + 1}월`, d.getDate(), DAYS[d.getDay()] + "요일"].map((v, i) => {
    const x = document.createElement(i === 1 ? "b" : "small"); x.textContent = v; return x;
  }));
  return el;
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
  const blk = dateBlock(ev.start).children;
  [$("p-mon").textContent, $("p-day").textContent, $("p-dow").textContent] = [...blk].map((x) => x.textContent);
  $("p-when").textContent = time(ev.start, ev.end);
  $("p-where").textContent = ev.location || "";
  $("p-memo").textContent = ev.memo;
  $("p-warn").hidden = !ev.warning;
  $("p-warn").textContent = ev.warning || "";
  $("save").disabled = ev.duplicate;
  $("save").textContent = ev.duplicate ? "이미 추가된 예약입니다" : "캘린더에 추가";
  say(ev.duplicate ? "이미 추가된 예약입니다" : "내용을 확인하고 추가해 주세요");
  $("preview").hidden = false;
  $("preview").scrollIntoView({ behavior: "smooth" });
}

async function load() {
  const now = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 16);  // 한국 시각 문자열과 비교
  const all = await api("/api/events");
  const fill = (ul, rows) => {
    ul.replaceChildren(...rows.map((ev) => {
      const li = document.createElement("li"), div = document.createElement("div");
      div.className = "info";
      const b = document.createElement("b"), small = document.createElement("small"), del = document.createElement("button");
      b.className = "t"; small.className = "s";
      b.textContent = ev.title;
      small.textContent = time(ev.start, ev.end) + (ev.location ? " · " + ev.location : "");
      del.textContent = "✕";
      del.setAttribute("aria-label", ev.title + " 삭제");
      del.onclick = async () => { if (confirm("이 일정을 삭제할까요?")) { await api(`/api/events/${ev.id}`, { method: "DELETE" }); load(); } };
      div.append(b, small);
      li.append(dateBlock(ev.start), div, del);
      return li;
    }));
    if (!rows.length) ul.innerHTML = `<li class="empty">${ul.id === "list" ? "아직 추가한 예약이 없어요" : "없음"}</li>`;
  };
  fill($("list"), all.filter((e) => e.end >= now));
  fill($("past"), all.filter((e) => e.end < now).reverse());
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
    say("✅ 캘린더에 추가했습니다");
    load();
  } catch (e) { say(e.message, true); $("save").disabled = false; }
};
// 코레일: 로그인 -> 승차권 목록 -> 하나씩 추가
$("korail-open").onclick = () => { $("korail-sheet").hidden = false; $("k-id").focus(); };
$("korail-cancel").onclick = () => { $("korail-sheet").hidden = true; };
$("korail-close").onclick = () => { $("korail-result").hidden = true; };
$("korail-form").onsubmit = async (e) => {
  e.preventDefault();
  $("korail-go").disabled = true;
  $("korail-go").textContent = "가져오는 중…";
  try {
    const evs = await api("/api/korail/tickets", { method: "POST", body: JSON.stringify({ id: $("k-id").value.trim(), pw: $("k-pw").value }) });
    $("korail-sheet").hidden = true;
    say(evs.length ? "추가할 승차권을 골라 주세요" : "예매한 승차권이 없습니다");
    $("korail-list").replaceChildren(...evs.map((ev) => {
      const li = document.createElement("li"), div = document.createElement("div"), b = document.createElement("b"), small = document.createElement("small"), add = document.createElement("button");
      div.className = "info"; b.className = "t"; small.className = "s"; add.className = "add";
      b.textContent = ev.title;
      small.textContent = time(ev.start, ev.end) + " · " + ev.memo.split("\n")[0];
      const done = () => { add.disabled = true; add.textContent = "추가됨"; };
      add.textContent = "추가";
      if (ev.duplicate) done();
      add.onclick = async () => {
        add.disabled = true;
        try { const { duplicate, ...body } = ev; await api("/api/events", { method: "POST", body: JSON.stringify(body) }); done(); load(); }
        catch (err) { say(err.message, true); add.disabled = false; }
      };
      div.append(b, small);
      li.append(dateBlock(ev.start), div, add);
      return li;
    }));
    $("korail-result").hidden = !evs.length;
    if (evs.length) $("korail-result").scrollIntoView({ behavior: "smooth" });
  } catch (err) { alert(err.message); }
  finally { $("k-pw").value = ""; $("korail-go").disabled = false; $("korail-go").textContent = "가져오기"; }
};
$("sc-open").onclick = (e) => { e.preventDefault(); $("sc-sheet").hidden = false; };
$("sc-close").onclick = () => { $("sc-sheet").hidden = true; };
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
  $("relink").hidden = setup;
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
  else $("ios-guide").hidden = false;
};
$("ios-close").onclick = () => { $("ios-guide").hidden = true; };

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
