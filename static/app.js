// Currents — browser side. Plain ES module, no build step.
// The server owns all data and returns the full view after every change;
// this file just renders it and sends user actions back.

const $ = (sel, root = document) => root.querySelector(sel);

let state = null;
let year = "last";
const ui = new Map(); // goalId -> { tab: "tasks" | "history" | null, showDone, showAll }
let timerTick = null;
let icsGoalId = null;

const DOW = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

// ------------------------------------------------------------------ helpers
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fmt = (n) => Number(n).toLocaleString();
const parseDay = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
const prettyDay = (iso) => { const d = parseDay(iso); return `${DOW[d.getDay()]}, ${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`; };
const shortDay = (iso) => { const d = parseDay(iso); return `${DOW[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`; };
const hm = (mins) => mins < 60 ? `${mins} min` : `${Math.floor(mins / 60)}h${mins % 60 ? ` ${mins % 60}m` : ""}`;
const goalUi = (id) => { if (!ui.has(id)) ui.set(id, { tab: null, showDone: false, showAll: false }); return ui.get(id); };
const goalById = (id) => state.goals.find((g) => g.id === id);

async function api(method, path, body) {
  const sep = path.includes("?") ? "&" : "?";
  const res = await fetch(`${path}${sep}year=${encodeURIComponent(year)}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

// Run a change; re-render from the returned state; celebrate new badges.
async function act(method, path, body) {
  const data = await api(method, path, body);
  if (data.state) { state = data.state; render(); }
  // One toast per track, or one summary per goal when several unlock at once (e.g. after switching albums).
  const byGoal = Map.groupBy(data.new_badges || [], (t) => t.goal_id);
  for (const tracks of byGoal.values()) {
    if (tracks.length < 3) { tracks.forEach(badgeToast); continue; }
    const t = tracks[0];
    toast(`<div class="sub">${esc(t.goal_name)} · ${esc(t.album)}</div>` +
      `<strong>${tracks.length} tracks unlocked</strong>` +
      `<div>${tracks.map((x) => esc(x.title)).join(" · ")}</div>`, "badge-toast", 8000, t.album_id);
  }
  return data;
}

async function tryAct(...args) {
  try { return await act(...args); } catch (e) { toast(e.message, "error"); return null; }
}

async function load() {
  try {
    state = await api("GET", "/api/state");
    render();
  } catch (e) {
    toast(`Can't reach the Currents server: ${e.message}`, "error");
  }
}

// ------------------------------------------------------------------ toasts
function toast(html, kind = "", ms = 4500, theme = null) {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  if (theme) el.dataset.theme = theme;
  el.innerHTML = kind === "error" ? esc(html) : html;
  $("#toasts").append(el);
  setTimeout(() => el.remove(), ms);
}

function badgeToast(t) {
  toast(`<div class="sub">${esc(t.goal_name)} · track ${t.no} of ${t.of} unlocked</div>` +
    `<strong>${esc(t.title)}</strong>` +
    `<div class="sub">${esc(t.band)} · ${esc(t.album)} (${t.year})</div><div>${esc(t.how)}</div>`,
    "badge-toast", 7000, t.album_id);
}

// ------------------------------------------------------------------ render
function render() {
  renderNowPlaying();
  renderTimer();
  renderYears();
  renderGoals();
  renderShelf();
  renderLines();
}

function renderNowPlaying() {
  const np = state.now_playing;
  const line = np.line
    ? `<div class="np-line">“${esc(np.line)}”</div>`
    : `<div class="np-line"><a href="#line-input">Add a line you love ↓</a></div>`;
  const spotify = spotifySearch(np.title, np.band);
  $("#now-playing").innerHTML = `
    <a class="np-play" href="${spotify}" target="_blank" rel="noopener" title="Play “${esc(np.title)}” on Spotify">
      <div class="eq" aria-hidden="true"><span></span><span></span><span></span><span></span></div>
      <span class="np-btn" aria-hidden="true">▶</span>
    </a>
    <div>
      <div class="np-label">Today's track</div>
      <a class="np-song" href="${spotify}" target="_blank" rel="noopener">${esc(np.title)}</a>
      <div class="np-meta">${esc(np.band)} · ${esc(np.album)} (${np.year}) ·
        <a class="np-spotify" href="${spotify}" target="_blank" rel="noopener">Play on Spotify ↗</a></div>
      ${line}
    </div>`;
}

// Spotify search with the song as the top result. (Opening straight into playback
// needs each track's Spotify ID, which needs Spotify API keys — a later upgrade.)
function spotifySearch(title, band) {
  return `https://open.spotify.com/search/${encodeURIComponent(`${title} ${band}`)}`;
}

function renderYears() {
  const opts = [["last", "Last 12 months"], ...state.years.map((y) => [String(y), String(y)])];
  $("#year-tabs").innerHTML = opts
    .map(([v, label]) => `<button type="button" data-year="${v}" aria-pressed="${v === state.year}">${label}</button>`)
    .join("");
}

function rangeLabel() {
  return state.year === "last" ? "in the last year" : `in ${state.year}`;
}

function renderGoals() {
  const root = $("#goals");
  if (!state.goals.length) {
    root.innerHTML = `
      <div class="goal welcome">
        <h2>Nothing's flowing yet</h2>
        <p class="muted">Create a goal, set how many minutes a day you're aiming for, and every minute you log fills in its grid.</p>
        <div class="starter">
          <button class="btn" data-starter="Exercise|30">+ Exercise · 30 min/day</button>
          <button class="btn" data-starter="Language|20">+ Language · 20 min/day</button>
          <button class="btn" data-starter="Study|60">+ Study · 60 min/day</button>
          <button class="btn primary" data-action="new-goal">+ Something else</button>
        </div>
      </div>`;
    return;
  }
  root.innerHTML = state.goals.map(goalCard).join("");
  // On narrow screens, show the most recent weeks first.
  root.querySelectorAll(".grid-wrap").forEach((w) => { w.scrollLeft = w.scrollWidth; });
}

function goalCard(g) {
  const u = goalUi(g.id);
  const timer = state.timer;
  const running = timer && timer.goal_id === g.id;
  const weekly = g.target_period === "week";
  const unit = weekly ? "week" : "day";
  const pct = Math.min(100, Math.round((g.period_minutes / g.target_minutes) * 100));
  const met = g.period_minutes >= g.target_minutes;
  const progressLabel = weekly
    ? `This week ${hm(g.period_minutes)} / ${hm(g.target_minutes)}${met ? " ✓" : ` · ${hm(g.target_minutes - g.period_minutes)} to go`}` +
      (g.today_minutes ? ` <span class="muted">(today ${hm(g.today_minutes)})</span>` : "")
    : `Today ${g.today_minutes} / ${g.target_minutes} min${met ? " ✓" : ""}`;
  const openTasks = g.tasks.filter((t) => !t.done).length;

  const startBtn = running
    ? `<button class="btn primary" data-action="stop-timer">■ Stop</button>`
    : `<button class="btn primary" data-action="start" data-goal="${g.id}" ${timer ? 'disabled title="Another timer is running"' : ""}>▶ Start</button>`;

  const streak = g.current_streak
    ? `<span>🔥 <strong>${g.current_streak}</strong>-${unit} streak</span>`
    : `<span>${weekly ? "No weekly streak yet" : "No streak yet today"}</span>`;

  return `
  <article class="goal" id="goal-${g.id}" data-goal-id="${g.id}" data-theme="${g.album}">
    <div class="goal-head">
      <div>
        <div class="goal-title">
          <h3>${esc(g.name)}</h3>
          <span class="muted small">${hm(g.target_minutes)} / ${unit}</span>
        </div>
        <button class="album-tag" data-action="edit-goal" data-goal="${g.id}" title="Change album">
          <span class="vinyl" aria-hidden="true"></span>${esc(g.album_info.album)} · ${esc(g.album_info.band)}
        </button>
      </div>
      <div class="goal-actions">
        ${startBtn}
        <button class="btn" data-action="log" data-goal="${g.id}">+ Log time</button>
        <button class="btn" data-action="import" data-goal="${g.id}" title="Add events from a calendar file as tasks">Import .ics</button>
        <button class="btn ghost" data-action="edit-goal" data-goal="${g.id}" aria-label="Edit ${esc(g.name)}">⋯</button>
      </div>
    </div>
    <div class="goal-stats">
      <span><strong>${fmt(g.range_minutes)}</strong> minutes ${rangeLabel()}</span>
      <span><strong>${g.range_active_days}</strong> active days · <strong>${g.range_target_hits}</strong> ${unit}s on target</span>
      ${streak}
      <span>best ${g.longest_streak} ${unit}${g.longest_streak === 1 ? "" : "s"}</span>
    </div>
    <div class="today ${met ? "met" : ""}">
      <span class="today-label">${progressLabel}</span>
      <div class="today-bar" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><span style="width:${pct}%"></span></div>
    </div>
    <div class="grid-wrap">${gridHTML(g)}</div>
    <div class="legend">Less ${[0, 1, 2, 3, 4].map((l) => `<span class="cell l${l}"></span>`).join("")} More</div>
    <div class="goal-tabs" role="tablist">
      <button class="tab" role="tab" data-action="tab" data-tab="tasks" data-goal="${g.id}" aria-selected="${u.tab === "tasks"}">Tasks${openTasks ? ` (${openTasks})` : ""}</button>
      <button class="tab" role="tab" data-action="tab" data-tab="history" data-goal="${g.id}" aria-selected="${u.tab === "history"}">History</button>
      <button class="tab" role="tab" data-action="tab" data-tab="tracks" data-goal="${g.id}" aria-selected="${u.tab === "tracks"}">Tracklist (${unlockedCount(g)}/${g.tracklist.length})</button>
    </div>
    ${u.tab === "tasks" ? tasksHTML(g, u) : ""}
    ${u.tab === "history" ? historyHTML(g) : ""}
    ${u.tab === "tracks" ? tracklistHTML(g) : ""}
  </article>`;
}

function gridHTML(g) {
  const weeks = g.grid;
  const parts = [];
  // Rows: 1 = month labels, 2–8 = Mon…Sun, (weekly goals) 9 = spacer, 10 = week totals.
  [[0, "Mon"], [2, "Wed"], [4, "Fri"]].forEach(([dow, label]) =>
    parts.push(`<span class="day-label" style="grid-row:${dow + 2}">${label}</span>`));

  // Month labels: on the week containing the 1st; the first column only if there's room.
  const monthCols = [];
  weeks.forEach((week, i) => {
    const firstOfMonth = week.find((c) => c && c.date.endsWith("-01"));
    if (firstOfMonth) monthCols.push([i, parseDay(firstOfMonth.date).getMonth()]);
  });
  const firstCell = weeks[0].find((c) => c);
  if (firstCell && (!monthCols.length || monthCols[0][0] >= 3) && !firstCell.date.endsWith("-01")) {
    monthCols.unshift([0, parseDay(firstCell.date).getMonth()]);
  }
  monthCols.forEach(([i, m]) => parts.push(`<span class="month" style="grid-column:${i + 2}">${MONTHS[m]}</span>`));

  weeks.forEach((week, i) => {
    week.forEach((c, dow) => {
      if (!c) return;
      const cls = ["cell", `l${c.level}`];
      if (c.future) cls.push("future");
      if (c.date === state.today) cls.push("today");
      parts.push(`<span class="${cls.join(" ")}" style="grid-column:${i + 2};grid-row:${dow + 2}" data-date="${c.date}" data-min="${c.minutes}" data-goal="${g.id}"></span>`);
    });
  });
  let rows = "";
  if (g.week_row) {
    parts.push(`<span class="day-label" style="grid-row:10">Week</span>`);
    g.week_row.forEach((w, i) => {
      const cls = ["cell", "week", `l${w.level}`, w.future ? "future" : ""].join(" ");
      parts.push(`<span class="${cls}" style="grid-column:${i + 2};grid-row:10" data-week="${w.start}" data-min="${w.minutes}" data-goal="${g.id}"></span>`);
    });
    rows = "grid-template-rows:16px repeat(7, var(--cell)) 4px var(--cell);";
  }
  return `<div class="grid" style="${rows}grid-template-columns:30px repeat(${weeks.length}, var(--cell))">${parts.join("")}</div>`;
}

function taskWhen(t) {
  if (!t.date) return "";
  const label = t.date === state.today ? "Today" : shortDay(t.date);
  return `${label}${t.time ? ` ${t.time}` : ""}`;
}

function tasksHTML(g, u) {
  const visible = g.tasks.filter((t) => u.showDone || !t.done);
  const doneCount = g.tasks.filter((t) => t.done).length;
  const limit = u.showAll ? visible.length : 25;
  const running = state.timer;
  const items = visible.slice(0, limit).map((t) => {
    const cls = [t.done ? "done" : "", !t.done && t.date && t.date < state.today ? "overdue" : "", t.date === state.today ? "is-today" : ""].join(" ");
    const meta = [
      t.date ? `<span class="when">${esc(taskWhen(t))}</span>` : "",
      t.planned_minutes ? hm(t.planned_minutes) : "",
      t.location ? esc(t.location) : "",
    ].filter(Boolean).join(" · ");
    const tag = t.source === "ics" ? `<span class="tag">calendar</span>` : "";
    return `
      <li class="${cls}">
        <input type="checkbox" data-action="toggle-task" data-task="${t.id}" ${t.done ? "checked" : ""} aria-label="Done: ${esc(t.title)}">
        <div class="grow">
          <div class="title">${esc(t.title)}</div>
          ${meta || tag ? `<div class="meta">${meta}${tag}</div>` : ""}
        </div>
        ${t.done ? "" : `<button class="icon-btn" data-action="start-task" data-goal="${g.id}" data-task="${t.id}" title="Start timer on this task" ${running ? "disabled" : ""}>▶</button>`}
        <button class="icon-btn" data-action="delete-task" data-task="${t.id}" title="Delete task">✕</button>
      </li>`;
  }).join("");

  const foot = [];
  if (visible.length > limit) foot.push(`<button class="linklike" data-action="show-all" data-goal="${g.id}">Show all ${visible.length}</button>`);
  if (doneCount) foot.push(`<button class="linklike" data-action="show-done" data-goal="${g.id}">${u.showDone ? "Hide" : "Show"} done (${doneCount})</button>`);

  return `
  <div class="tab-body">
    <form class="task-add" data-goal="${g.id}">
      <input type="text" name="title" placeholder="New task…" maxlength="200" required aria-label="Task title">
      <input type="date" name="date" aria-label="Date">
      <input type="time" name="time" aria-label="Time">
      <input type="number" name="planned_minutes" min="1" max="1440" placeholder="min" aria-label="Planned minutes">
      <button class="btn" type="submit">Add</button>
    </form>
    ${items ? `<ul class="list">${items}</ul>` : `<p class="empty-note">No open tasks. Add one above${g.name.toLowerCase().includes("study") ? ", or import your calendar (.ics)" : ""}.</p>`}
    ${foot.length ? `<div class="list-foot">${foot.join("")}</div>` : ""}
  </div>`;
}

function historyHTML(g) {
  if (!g.recent_sessions.length) return `<div class="tab-body"><p class="empty-note">No sessions yet. Hit ▶ Start or + Log time.</p></div>`;
  const taskTitle = (id) => g.tasks.find((t) => t.id === id)?.title;
  const items = g.recent_sessions.map((s) => {
    const day = s.start.slice(0, 10);
    const what = [taskTitle(s.task_id), s.note].filter(Boolean).map(esc).join(" — ");
    return `
      <li>
        <div class="grow">
          <div class="title"><strong>${hm(s.minutes)}</strong> ${what ? `· ${what}` : ""}</div>
          <div class="meta">${esc(shortDay(day))} at ${s.start.slice(11, 16)} · ${s.source === "timer" ? "timer" : "logged by hand"}</div>
        </div>
        <button class="icon-btn" data-action="delete-session" data-session="${s.id}" title="Delete this session">✕</button>
      </li>`;
  }).join("");
  return `<div class="tab-body"><ul class="list">${items}</ul></div>`;
}

const unlockedCount = (g) => g.tracklist.filter((t) => t.unlocked_at).length;

function trackProgress(t) {
  return t.unit === "min" ? `${hm(t.progress)} / ${hm(t.needed)}` : `${t.progress} / ${t.needed}`;
}

function tracklistHTML(g) {
  const next = g.tracklist.find((t) => !t.unlocked_at);
  const items = g.tracklist.map((t) => {
    const pct = Math.round((t.progress / t.needed) * 100);
    const body = t.unlocked_at
      ? `<span class="how">${esc(t.how)} · unlocked ${esc(shortDay(t.unlocked_at.slice(0, 10)))}</span>`
      : `<span class="how">${esc(t.how)} <b>${trackProgress(t)}</b></span>
         <span class="prog" title="${pct}%"><span style="width:${pct}%"></span></span>`;
    return `
      <li class="track ${t.unlocked_at ? "unlocked" : "locked"} ${next && t.no === next.no ? "next" : ""}">
        <span class="no">${t.no}</span>
        <span class="name">${esc(t.title)}</span>
        ${body}
      </li>`;
  }).join("");
  const a = g.album_info;
  return `
  <div class="tab-body">
    <p class="muted small" style="margin:0 0 10px">${esc(a.album)} · ${esc(a.band)} (${a.year}). ${
      next ? `Next up: <strong>${esc(next.title)}</strong>.` : "You've played the whole album. 🎉"}</p>
    <ol class="tracks">${items}</ol>
  </div>`;
}

function renderShelf() {
  const panel = $("#shelf-panel");
  panel.hidden = !state.goals.length;
  const total = state.goals.reduce((n, g) => n + g.tracklist.length, 0);
  const got = state.goals.reduce((n, g) => n + unlockedCount(g), 0);
  $("#badge-count").textContent = `${got} / ${total} tracks unlocked`;
  $("#shelf").innerHTML = state.goals.map((g) => `
    <div class="shelf-row" data-theme="${g.album}" data-action="open-tracks" data-goal="${g.id}" role="button" tabindex="0" title="Open ${esc(g.name)}'s tracklist">
      <div><strong>${esc(g.name)}</strong><span class="by">${esc(g.album_info.album)} · ${esc(g.album_info.band)} (${g.album_info.year})</span></div>
      <div class="pips">${g.tracklist.map((t) => `<i class="${t.unlocked_at ? "on" : ""}" title="${t.no}. ${esc(t.title)}"></i>`).join("")}</div>
      <span class="count">${unlockedCount(g)} / ${g.tracklist.length}</span>
    </div>`).join("");
}

function renderLines() {
  const lines = state.settings.lines;
  $("#lines").innerHTML = lines.length
    ? lines.map((l, i) => `<li><span>“${esc(l)}”</span><button class="icon-btn" data-action="delete-line" data-index="${i}" title="Remove">✕</button></li>`).join("")
    : `<li class="muted" style="font-style:normal">No lines yet.</li>`;
}

// ------------------------------------------------------------------ timer
function renderTimer() {
  const bar = $("#timer-bar");
  clearInterval(timerTick);
  const t = state.timer;
  if (!t) {
    bar.hidden = true;
    document.title = "Currents";
    return;
  }
  const g = goalById(t.goal_id);
  const task = g?.tasks.find((x) => x.id === t.task_id);
  bar.hidden = false;
  bar.innerHTML = `
    <span class="timer-dot" aria-hidden="true"></span>
    <span><strong>${esc(g?.name ?? "")}</strong>${task ? ` · ${esc(task.title)}` : ""}</span>
    <span class="timer-clock" id="timer-clock">0:00:00</span>
    <button class="btn" data-action="stop-timer">■ Stop &amp; log</button>
    <button class="link" data-action="discard-timer">discard</button>`;
  const started = new Date(t.started_at); // naive local ISO → parsed as local time
  const tick = () => {
    const s = Math.max(0, Math.floor((Date.now() - started.getTime()) / 1000));
    const text = `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
    const clock = $("#timer-clock");
    if (clock) clock.textContent = text;
    document.title = `${text} · ${g?.name ?? ""} — Currents`;
  };
  tick();
  timerTick = setInterval(tick, 1000);
}

async function stopTimer(discard = false) {
  const data = await tryAct("POST", "/api/timer/stop", discard ? { discard: true } : {});
  if (!data) return;
  if (discard) toast("Timer discarded.");
  else if (data.session) toast(`Logged <strong>${hm(data.session.minutes)}</strong> to ${esc(goalById(data.session.goal_id)?.name ?? "your goal")}.`);
  else toast("Under a minute, so nothing was logged.");
}

// ------------------------------------------------------------------ dialogs
function openDialog({ title, body, submit = "Save", extra = "", onSubmit, onOpen, theme = "home" }) {
  const dlg = $("#dialog");
  dlg.dataset.theme = theme;
  dlg.innerHTML = `
    <form>
      <h2>${esc(title)}</h2>
      ${body}
      <p class="error" role="alert"></p>
      <div class="actions">${extra}<span class="spacer"></span>
        <button type="button" class="btn ghost" data-close>Cancel</button>
        <button type="submit" class="btn primary">${esc(submit)}</button>
      </div>
    </form>`;
  const form = $("form", dlg);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await onSubmit(Object.fromEntries(new FormData(form)), form);
      dlg.close();
    } catch (err) {
      $(".error", form).textContent = err.message;
    }
  });
  $("[data-close]", form).addEventListener("click", () => dlg.close());
  dlg.showModal();
  onOpen?.(form, dlg);
  $("input:not([type=hidden]), select", form)?.focus();
}

// Hours + minutes inputs that together make one duration (e.g. 7 h 30 min).
function durationHTML(name, label, total) {
  const h = total ? Math.floor(total / 60) : "";
  const m = total ? total % 60 : "";
  return `
    <div class="duration">
      <span class="duration-label">${esc(label)}</span>
      <div class="duration-fields">
        <label><input name="${name}_h" type="number" min="0" max="168" inputmode="numeric" placeholder="0" value="${h}" aria-label="${esc(label)}: hours"> hours</label>
        <label><input name="${name}_m" type="number" min="0" inputmode="numeric" placeholder="0" value="${m}" aria-label="${esc(label)}: minutes"> minutes</label>
      </div>
    </div>`;
}

function setDuration(form, name, total) {
  form[`${name}_h`].value = Math.floor(total / 60) || "";
  form[`${name}_m`].value = total % 60 || (total >= 60 ? 0 : "");
}

// Folds the two fields into one minutes value (minutes over 59 are fine: 1 h 90 min = 150 min).
function takeDuration(v, name) {
  const total = (Number(v[`${name}_h`]) || 0) * 60 + (Number(v[`${name}_m`]) || 0);
  delete v[`${name}_h`];
  delete v[`${name}_m`];
  if (total < 1) throw new Error("Enter at least 1 minute.");
  v[name] = total;
  return v;
}

function goalDialog(goal) {
  const editing = !!goal;
  const selectedAlbum = goal?.album ?? state.albums[state.goals.length % state.albums.length].id;
  const period = goal?.target_period ?? "day";
  const CHIPS = { day: [15, 20, 30, 45, 60, 90, 120], week: [180, 300, 480, 540, 600, 900, 1200] };
  const HINTS = {
    day: "Squares get darker as you approach and pass the daily target: under half · under target · target met · 1.5× target.",
    week: "For goals you work on in blocks (e.g. 9 h a week, in one long day or a few shorter ones). Each day's square shows its share of the week, and a Week row under the grid fills as the week reaches its target. Weeks run Monday–Sunday.",
  };
  openDialog({
    theme: selectedAlbum,
    title: editing ? `Edit ${goal.name}` : "New goal",
    submit: editing ? "Save" : "Create goal",
    body: `
      <label>Name <input name="name" type="text" maxlength="60" required value="${esc(goal?.name ?? "")}" placeholder="Exercise, Language, Study…"></label>
      <div class="target-line">
        ${durationHTML("target_minutes", "Target", goal?.target_minutes ?? 30)}
        <label class="per">per
          <select name="target_period" aria-label="Target period">
            <option value="day" ${period === "day" ? "selected" : ""}>day</option>
            <option value="week" ${period === "week" ? "selected" : ""}>week</option>
          </select>
        </label>
      </div>
      <div class="chips" data-chips></div>
      <p class="muted small" style="margin:0" data-hint></p>
      <fieldset class="album-picker">
        <legend>Album: sets this goal's colours, and its tracks become the goal's badges</legend>
        ${state.albums.map((a) => `
          <label class="album-option" data-theme="${a.id}">
            <input type="radio" name="album" value="${a.id}" ${a.id === selectedAlbum ? "checked" : ""}>
            <span class="card"><strong>${esc(a.album)}</strong><span class="by">${esc(a.band)} · ${a.year} · ${a.tracks} tracks</span></span>
          </label>`).join("")}
      </fieldset>`,
    extra: editing ? `
      <button type="button" class="btn small" data-move="-1" title="Move up">↑</button>
      <button type="button" class="btn small" data-move="1" title="Move down">↓</button>
      <button type="button" class="btn danger small" data-delete>Delete</button>` : "",
    onOpen(form, dlg) {
      const syncPeriod = () => {
        const p = form.target_period.value;
        $("[data-hint]", form).textContent = HINTS[p];
        $("[data-chips]", form).innerHTML = CHIPS[p]
          .map((m) => `<button type="button" class="btn small" data-chip="${m}">${hm(m)}</button>`).join("");
        form.querySelectorAll("[data-chip]").forEach((b) =>
          b.addEventListener("click", () => setDuration(form, "target_minutes", Number(b.dataset.chip))));
      };
      form.target_period.addEventListener("change", syncPeriod);
      syncPeriod();
      // Preview the album on the dialog itself as you pick.
      form.querySelectorAll("input[name=album]").forEach((r) =>
        r.addEventListener("change", () => { dlg.dataset.theme = r.value; }));
      form.querySelectorAll("[data-move]").forEach((b) =>
        b.addEventListener("click", () => act("POST", `/api/goals/${goal.id}/move`, { direction: Number(b.dataset.move) })));
      form.querySelector("[data-delete]")?.addEventListener("click", async () => {
        if (!confirm(`Delete "${goal.name}" with all its tasks and logged time? This can't be undone.`)) return;
        await tryAct("DELETE", `/api/goals/${goal.id}`);
        dlg.close();
      });
    },
    async onSubmit(v) {
      takeDuration(v, "target_minutes");
      if (editing) await act("PATCH", `/api/goals/${goal.id}`, v);
      else await act("POST", "/api/goals", v);
    },
  });
}

function logDialog(goalId, date) {
  const g = goalById(goalId);
  const tasks = g.tasks.filter((t) => !t.done);
  openDialog({
    theme: g.album,
    title: `Log time · ${g.name}`,
    submit: "Log it",
    body: `
      <label>Day <input name="date" type="date" required max="${state.today}" value="${date ?? state.today}"></label>
      ${durationHTML("minutes", "Time spent", null)}
      <div class="chips">${[10, 15, 25, 30, 45, 60, 90].map((m) => `<button type="button" class="btn small" data-chip="${m}">${hm(m)}</button>`).join("")}</div>
      <label>Started at (optional) <input name="time" type="time"></label>
      ${tasks.length ? `<label>Task (optional) <select name="task_id"><option value="">—</option>${tasks.map((t) => `<option value="${t.id}">${esc(t.title)}${t.date ? ` · ${esc(taskWhen(t))}` : ""}</option>`).join("")}</select></label>` : ""}
      <label>Note (optional) <input name="note" type="text" maxlength="300" placeholder="What did you do?"></label>`,
    onOpen(form) {
      form.querySelectorAll("[data-chip]").forEach((b) =>
        b.addEventListener("click", () => setDuration(form, "minutes", Number(b.dataset.chip))));
    },
    async onSubmit(v) {
      takeDuration(v, "minutes");
      const data = await act("POST", "/api/sessions", { ...v, goal_id: goalId });
      toast(`Logged <strong>${hm(data.session.minutes)}</strong> to ${esc(g.name)}.`);
    },
  });
}

// ------------------------------------------------------------------ events
document.addEventListener("click", async (e) => {
  const yearBtn = e.target.closest("[data-year]");
  if (yearBtn) { year = yearBtn.dataset.year; load(); return; }

  const starter = e.target.closest("[data-starter]");
  if (starter) {
    const [name, target] = starter.dataset.starter.split("|");
    tryAct("POST", "/api/goals", { name, target_minutes: Number(target) });
    return;
  }

  const cell = e.target.closest(".grid .cell");
  if (cell && cell.dataset.week) return;
  if (cell && !cell.classList.contains("future")) { logDialog(cell.dataset.goal, cell.dataset.date); return; }

  const el = e.target.closest("[data-action]");
  if (!el) return;
  const { action, goal, task } = el.dataset;
  switch (action) {
    case "new-goal": goalDialog(); break;
    case "edit-goal": goalDialog(goalById(goal)); break;
    case "log": logDialog(goal); break;
    case "start": tryAct("POST", "/api/timer/start", { goal_id: goal }); break;
    case "start-task": tryAct("POST", "/api/timer/start", { goal_id: goal, task_id: task }); break;
    case "stop-timer": stopTimer(false); break;
    case "discard-timer": if (confirm("Discard this timer without logging it?")) stopTimer(true); break;
    case "import": icsGoalId = goal; $("#ics-input").value = ""; $("#ics-input").click(); break;
    case "tab": { const u = goalUi(goal); u.tab = u.tab === el.dataset.tab ? null : el.dataset.tab; renderGoals(); break; }
    case "show-done": { const u = goalUi(goal); u.showDone = !u.showDone; renderGoals(); break; }
    case "show-all": { goalUi(goal).showAll = true; renderGoals(); break; }
    case "toggle-task": tryAct("PATCH", `/api/tasks/${task}`, { done: el.checked }); break;
    case "delete-task": tryAct("DELETE", `/api/tasks/${task}`); break;
    case "delete-session": if (confirm("Delete this session? Its minutes will disappear from the grid.")) tryAct("DELETE", `/api/sessions/${el.dataset.session}`); break;
    case "open-tracks": {
      goalUi(goal).tab = "tracks";
      renderGoals();
      document.getElementById(`goal-${goal}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
      break;
    }
    case "delete-line": {
      const lines = state.settings.lines.filter((_, i) => i !== Number(el.dataset.index));
      tryAct("PATCH", "/api/settings", { lines });
      break;
    }
  }
});

$("#new-goal-btn").addEventListener("click", () => goalDialog());
document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.('[role="button"][data-action]')) {
    e.preventDefault();
    e.target.click();
  }
});

document.addEventListener("submit", async (e) => {
  const form = e.target.closest(".task-add");
  if (!form) return;
  e.preventDefault();
  const v = Object.fromEntries(new FormData(form));
  const res = await tryAct("POST", "/api/tasks", { ...v, goal_id: form.dataset.goal });
  if (res) $(`.task-add[data-goal="${form.dataset.goal}"] input[name=title]`)?.focus();
});

$("#line-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = $("#line-input");
  const line = input.value.trim();
  if (!line) return;
  if (await tryAct("PATCH", "/api/settings", { lines: [...state.settings.lines, line] })) input.value = "";
});

$("#ics-input").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file || !icsGoalId) return;
  const g = goalById(icsGoalId);
  const data = await tryAct("POST", "/api/import-ics", { goal_id: icsGoalId, ics: await file.text() });
  if (!data) return;
  const r = data.import;
  goalUi(icsGoalId).tab = "tasks";
  renderGoals();
  toast(`Imported <strong>${r.added}</strong> event${r.added === 1 ? "" : "s"} into ${esc(g.name)}` +
    (r.already_imported ? ` (${r.already_imported} already there)` : "") +
    `.<div class="sub">Covers ${esc(shortDay(r.window[0]))} → ${esc(shortDay(r.window[1]))}.</div>`, "", 7000);
});

// Hover tooltip for grid cells.
const tip = $("#tooltip");
document.addEventListener("mouseover", (e) => {
  const cell = e.target.closest(".grid .cell");
  if (!cell) { tip.hidden = true; return; }
  const g = goalById(cell.dataset.goal);
  const mins = Number(cell.dataset.min);
  const pct = g ? Math.round((mins / g.target_minutes) * 100) : 0;
  const of = g?.target_period === "week" ? "of the weekly target" : "of target";
  if (cell.dataset.week) {
    tip.textContent = mins
      ? `Week of ${shortDay(cell.dataset.week)}: ${hm(mins)} · ${pct}% of the weekly target`
      : `Nothing logged in the week of ${shortDay(cell.dataset.week)}`;
  } else {
    tip.textContent = mins
      ? `${hm(mins)} on ${prettyDay(cell.dataset.date)} · ${pct}% ${of}`
      : `Nothing logged on ${prettyDay(cell.dataset.date)}`;
  }
  const r = cell.getBoundingClientRect();
  tip.style.left = `${Math.min(window.innerWidth - 140, Math.max(140, r.left + r.width / 2))}px`;
  tip.style.top = `${r.top}px`;
  tip.hidden = false;
});
window.addEventListener("scroll", () => { tip.hidden = true; }, { passive: true });

// When the tab comes back into focus (or the day rolls over), refresh.
document.addEventListener("visibilitychange", () => { if (!document.hidden) load(); });

load();
