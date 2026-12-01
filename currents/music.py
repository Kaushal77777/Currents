"""Album themes and the song catalogue behind the "Now playing" card.

Only titles, album names and years live here — no lyrics and no cover art.
Users can add their own favourite lines in the app; those stay in their local data file.
"""

from __future__ import annotations

import hashlib
from datetime import date

TAME = "Tame Impala"
STROKES = "The Strokes"

# Theme ids must match the [data-theme="..."] blocks in static/themes.css.
THEMES = [
    {"id": "currents", "album": "Currents", "band": TAME, "year": 2015,
     "blurb": "Deep violet and electric blue, flowing lines."},
    {"id": "the-slow-rush", "album": "The Slow Rush", "band": TAME, "year": 2020,
     "blurb": "Warm orange sand and late-afternoon light."},
    {"id": "lonerism", "album": "Lonerism", "band": TAME, "year": 2012,
     "blurb": "Hazy pastels, seen through a fence."},
    {"id": "innerspeaker", "album": "Innerspeaker", "band": TAME, "year": 2010,
     "blurb": "Green-blue psychedelic swirl."},
    {"id": "is-this-it", "album": "Is This It", "band": STROKES, "year": 2001,
     "blurb": "Stark black and white."},
    {"id": "room-on-fire", "album": "Room on Fire", "band": STROKES, "year": 2003,
     "blurb": "Bold, blocky colour."},
    {"id": "the-new-abnormal", "album": "The New Abnormal", "band": STROKES, "year": 2020,
     "blurb": "Loud painted colour on dark ground."},
]
THEME_IDS = {t["id"] for t in THEMES}
DEFAULT_THEME = "currents"

_ALBUMS = {
    (TAME, "Innerspeaker", 2010): [
        "It Is Not Meant to Be", "Desire Be Desire Go", "Alter Ego", "Lucidity",
        "Why Won't You Make Up Your Mind?", "Solitude Is Bliss", "Jeremy's Storm",
        "Expectation", "The Bold Arrow of Time", "Runway, Houses, City, Clouds",
        "I Don't Really Mind",
    ],
    (TAME, "Lonerism", 2012): [
        "Be Above It", "Endors Toi", "Apocalypse Dreams", "Mind Mischief",
        "Music to Walk Home By", "Why Won't They Talk to Me?",
        "Feels Like We Only Go Backwards", "Keep On Lying", "Elephant",
        "She Just Won't Believe Me",
        "Nothing That Has Happened So Far Has Been Anything We Could Control",
        "Sun's Coming Up",
    ],
    (TAME, "Currents", 2015): [
        "Let It Happen", "Nangs", "The Moment", "Yes I'm Changing", "Eventually",
        "Gossip", "The Less I Know the Better", "Past Life", "Disciples",
        "'Cause I'm a Man", "Reality in Motion", "Love/Paranoia",
        "New Person, Same Old Mistakes",
    ],
    (TAME, "The Slow Rush", 2020): [
        "One More Year", "Instant Destiny", "Borderline", "Posthumous Forgiveness",
        "Breathe Deeper", "Tomorrow's Dust", "On Track", "Lost in Yesterday",
        "Is It True", "It Might Be Time", "Glimmer", "One More Hour",
    ],
    (STROKES, "Is This It", 2001): [
        "Is This It", "The Modern Age", "Soma", "Barely Legal", "Someday",
        "Alone, Together", "Last Nite", "Hard to Explain", "When It Started",
        "Trying Your Luck", "Take It or Leave It",
    ],
    (STROKES, "Room on Fire", 2003): [
        "What Ever Happened?", "Reptilia", "Automatic Stop", "12:51",
        "You Talk Way Too Much", "Between Love & Hate", "Meet Me in the Bathroom",
        "Under Control", "The Way It Is", "The End Has No End", "I Can't Win",
    ],
    (STROKES, "First Impressions of Earth", 2006): [
        "You Only Live Once", "Juicebox", "Heart in a Cage", "Razorblade",
        "On the Other Side", "Vision of Division", "Ask Me Anything",
        "Electricityscape", "Killing Lies", "Fear of Sleep", "15 Minutes",
        "Ize of the World", "Evening Sun", "Red Light",
    ],
    (STROKES, "Angles", 2011): [
        "Machu Picchu", "Under Cover of Darkness", "Two Kinds of Happiness",
        "You're So Right", "Taken for a Fool", "Games", "Call Me Back",
        "Gratisfaction", "Metabolism", "Life Is Simple in the Moonlight",
    ],
    (STROKES, "Comedown Machine", 2013): [
        "Tap Out", "All the Time", "One Way Trigger", "Welcome to Japan",
        "80's Comedown Machine", "50/50", "Slow Animals", "Partners in Crime",
        "Chances", "Happy Ending", "Call It Fate, Call It Karma",
    ],
    (STROKES, "The New Abnormal", 2020): [
        "The Adults Are Talking", "Selfless", "Brooklyn Bridge to Chorus",
        "Bad Decisions", "Eternal Summer", "At the Door",
        "Why Are Sundays So Depressing", "Not the Same Anymore", "Ode to the Mets",
    ],
}

SONGS = [
    {"title": title, "band": band, "album": album, "year": year}
    for (band, album, year), titles in _ALBUMS.items()
    for title in titles
]

# Each themed album carries its tracklist: those tracks are the badges of any goal wearing it.
for _theme in THEMES:
    _theme["tracks"] = _ALBUMS[(_theme["band"], _theme["album"], _theme["year"])]
ALBUMS = {t["id"]: t for t in THEMES}


def default_album(n_existing_goals: int) -> str:
    """New goals cycle through the albums so a fresh home screen isn't all one colour."""
    return THEMES[n_existing_goals % len(THEMES)]["id"]


def _pick(seed: str, n: int) -> int:
    return int(hashlib.sha256(seed.encode()).hexdigest(), 16) % n


def now_playing(day: date, lines: list[str]) -> dict:
    """The same song (and saved line) all day, a different one tomorrow."""
    song = SONGS[_pick(f"song:{day.isoformat()}", len(SONGS))]
    line = lines[_pick(f"line:{day.isoformat()}", len(lines))] if lines else None
    return {**song, "line": line}
