# Currents

A personal, local-first tracker for the time you put into your goals — with a
GitHub-style contribution grid per goal, and a Tame Impala / The Strokes soul.

## Run it

Needs only Python 3.10+ (standard library, nothing to install).

```bash
python3 run.py
```

It opens <http://127.0.0.1:4321>. Options: `--port 4322`, `--data path/to/file.json`, `--no-browser`.

Your data lives in `data/currents.json` (ignored by git). The previous version is
kept as `data/currents.json.bak` on every save.

## What it does

- **Goals** — Exercise, Language, Study, anything. Each has a daily target in minutes.
- **One grid per goal** on the home screen, last 12 months or any calendar year.
  A square's shade = how much of that day's target you hit:
  under half · under target · target met · 1.5× target.
  Click a square to log time for that day.
- **Daily or weekly targets** — "30 min per day", or "9 h per week" for things you
  do in blocks (one long day, or a few shorter ones). Weekly goals shade each day by
  its share of the week and add a **Week** row under the grid; streaks count weeks.
  Weeks run Monday–Sunday.
- **Timer** — ▶ Start on a goal or a task, ■ Stop logs the minutes. It survives page reloads.
- **Log time by hand** for anything you forgot to time.
- **Tasks** per goal, with optional date, time and planned minutes.
- **Import .ics** — on any goal (made for Study): calendar events from the last 7 days
  through the next 12 months become tasks. Re-importing the same file skips events
  already imported. Supports recurring events (RRULE), exceptions and time zones.
- **Every goal wears an album** — Currents, The Slow Rush, Lonerism, Innerspeaker,
  Is This It, Room on Fire or The New Abnormal. The goal's card takes that album's
  palette in its cover proportions (Currents: mostly violet and blue, thin red and
  yellow streaks), its type and backdrop. The home screen itself keeps a neutral theme.
  No artwork is bundled.
- **Badges are the album's tracks.** Each goal plays through its own album: track 1
  unlocks with your first session, the last track at 100× your daily target, with
  streaks and on-target days in between. Shorter albums spread over the same ladder,
  so every album is equally hard to finish. Switch a goal's album any time — what
  you earned on the old one is kept. The **Album shelf** on the home screen shows
  every goal's progress.
- **Today's track** — a different Tame Impala or Strokes song each day, plus one of
  *your* saved lines (add your favourite lyrics yourself; they stay in your data file).

## Develop

```bash
python3 -m unittest
```

```
run.py               start the server
currents/
  server.py          HTTP API + static files (localhost only)
  core.py            all data operations + the view sent to the browser
  store.py           JSON file storage (atomic writes, .bak)
  stats.py           minutes per day, grid levels, streaks
  badges.py          album-tracklist badges (the milestone ladder)
  ics.py             .ics parser with recurrence expansion
  music.py           albums, tracklists and the song catalogue
static/              index.html, app.js, styles.css, themes.css
tests/
```

Timestamps are stored as local time. When sync between devices comes, the JSON
store is the one place to swap for a server-backed one.
