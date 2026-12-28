"""Dates the daily cards recognise besides the weather and the ordinary day line: remembrance and science days (shown as a short
"On this day" line), the festival calendar HR keeps for festivals that are not holidays, and the wording rules.
Nothing here touches a database or the network. Fixed-date entries are built in; HR can add more in config/festival_calendar.json
(see festival_calendar.json for the format). Dates marked in the file as starter dates must be confirmed by HR before use."""
import datetime
import json
import os
from typing import Any, Dict, List, Optional, Tuple

# (month, day): [(key, title, line)]. key is a lower-case word that appears in the festival name when HR's holiday list already
# carries the same day (then the festival wish is shown and this line is skipped). One entry is shown per day, never two.
REMEMBER: Dict[Tuple[int, int], List[Tuple[str, str, str]]] = {
    (1, 3): [("savitribai", "Savitribai Phule", "pioneer of girls' education in India and a tireless social reformer")],
    (1, 4): [("newton", "Sir Isaac Newton", "whose laws of motion and gravitation explained how the world moves")],
    (1, 8): [("hawking", "Stephen Hawking", "who showed that a brilliant mind can explore the universe whatever the limits of the body")],
    (1, 12): [("vivekananda", "Swami Vivekananda (National Youth Day)", "the thinker who asked young people to arise, awake and keep going")],
    (1, 23): [("bose", "Netaji Subhas Chandra Bose", "who inspired a generation to give everything for the freedom of the country")],
    (1, 30): [("martyrs", "Martyrs' Day", "a quiet moment to remember Mahatma Gandhi and everyone who gave their life for the country")],
    (2, 11): [("edison", "Thomas Edison", "inventor of the practical electric light and the phonograph")],
    (2, 12): [("darwin", "Charles Darwin", "who gave the world the theory of evolution by natural selection")],
    (2, 15): [("galileo", "Galileo Galilei", "the astronomer who turned the telescope to the sky and changed how we see it")],
    (2, 19): [("shivaji", "Chhatrapati Shivaji Maharaj Jayanti", "founder of the Maratha empire, remembered for courage, fair governance and respect for people of every faith")],
    (2, 28): [("science", "National Science Day", "marking Sir C. V. Raman's 1928 discovery of the Raman effect, which earned him the Nobel Prize in Physics")],
    (3, 3): [("bell", "Alexander Graham Bell", "whose telephone connected people across distance")],
    (3, 14): [("einstein", "Albert Einstein", "whose theory of relativity changed how we understand space, time and energy")],
    (3, 23): [("shaheed", "Shaheed Diwas", "remembering Bhagat Singh, Rajguru and Sukhdev")],
    (3, 25): [("borlaug", "Norman Borlaug", "whose high-yield wheat helped feed hundreds of millions of people")],
    (4, 11): [("phule", "Mahatma Jyotiba Phule Jayanti", "social reformer who opened schools for girls and fought for equal education")],
    (4, 14): [("ambedkar", "Dr. B. R. Ambedkar Jayanti", "Chairman of the Drafting Committee of the Constitution of India and a lifelong champion of equality and education")],
    (5, 7): [("tagore", "Rabindranath Tagore", "poet and thinker, the first Asian to win the Nobel Prize in Literature")],
    (5, 17): [("jenner", "Edward Jenner", "who developed the smallpox vaccine, the first step towards ending a disease that killed millions")],
    (6, 8): [("berners", "Tim Berners-Lee", "inventor of the World Wide Web, given freely to everyone")],
    (6, 23): [("turing", "Alan Turing", "whose ideas laid the foundation of modern computing")],
    (7, 1): [("doctors", "National Doctors' Day", "in memory of Dr. B. C. Roy, and a day to thank every doctor who looks after us")],
    (7, 10): [("tesla", "Nikola Tesla", "whose work on alternating current helped bring electricity to homes and workplaces")],
    (7, 20): [("mendel", "Gregor Mendel", "the founder of the science of genetics")],
    (7, 25): [("franklin", "Rosalind Franklin", "whose X-ray images were key to discovering the structure of DNA")],
    (8, 6): [("fleming", "Alexander Fleming", "who discovered penicillin and began the age of antibiotics")],
    (8, 7): [("swaminathan", "Dr. M. S. Swaminathan", "the father of India's Green Revolution, who worked all his life to end hunger")],
    (8, 12): [("sarabhai", "Dr. Vikram Sarabhai", "the father of India's space programme")],
    (8, 23): [("space", "National Space Day", "celebrating India's space journey, including the Chandrayaan-3 Moon landing in 2023")],
    (8, 26): [("johnson", "Katherine Johnson", "the mathematician whose calculations helped astronauts reach space and return safely")],
    (9, 5): [("radhakrishnan", "Teachers' Day", "in memory of Dr. Sarvepalli Radhakrishnan, and a thank you to every teacher who shaped us")],
    (9, 15): [("visvesvaraya", "Engineers' Day", "in memory of Sir M. Visvesvaraya, the engineer who built dams, cities and a culture of planning")],
    (9, 22): [("faraday", "Michael Faraday", "whose discoveries in electromagnetism made the electric motor and generator possible")],
    (10, 15): [("kalam", "Dr. A. P. J. Abdul Kalam (World Students' Day)", "the Missile Man of India and the people's President, who asked young people to dream")],
    (10, 28): [("salk", "Jonas Salk", "who developed the first widely used polio vaccine and gave it to the world")],
    (10, 30): [("bhabha", "Dr. Homi J. Bhabha", "the father of India's nuclear programme, who set up institutes for science in the country")],
    (10, 31): [("patel", "Sardar Vallabhbhai Patel (National Unity Day)", "who brought hundreds of princely states together into one India")],
    (11, 7): [("raman", "Sir C. V. Raman", "the Nobel-winning physicist who showed the world how light scatters, working in Indian laboratories"),
              ("curie", "Marie Curie", "who pioneered research on radioactivity and is the only person to win Nobel Prizes in two different sciences")],
    (11, 11): [("azad", "National Education Day", "in memory of Maulana Abul Kalam Azad, India's first Education Minister")],
    (11, 14): [("children", "Children's Day", "a day to remember that every child deserves a good start")],
    (11, 26): [("constitution", "Constitution Day", "India adopted its Constitution on 26 November 1949")],
    (12, 6): [("mahaparinirvan", "Mahaparinirvan Diwas", "a quiet remembrance of Dr. B. R. Ambedkar")],
    (12, 10): [("lovelace", "Ada Lovelace", "who wrote what is considered the first computer programme, a century before computers existed")],
    (12, 22): [("ramanujan", "National Mathematics Day", "marking the birth of Srinivasa Ramanujan, whose self-taught mathematics astonished the world")],
    (12, 27): [("pasteur", "Louis Pasteur", "whose work on germs and vaccines saved countless lives")],
}

# Fixed-date wishes that are valid in any year, whether or not HR's holiday list has them: (month, day, name).
FIXED_WISH = [(1, 1, "New Year's Day"), (1, 26, "Republic Day"), (3, 8, "International Women's Day"), (5, 1, "Maharashtra Day"),
              (8, 15, "Independence Day"), (10, 2, "Gandhi Jayanti"), (12, 25, "Christmas")]

SOLEMN_WORDS = ("good friday", "muharram", "ashura")


def remember_for(month: int, day: int, year: int, extra: Optional[List[Dict[str, Any]]] = None) -> Optional[Tuple[str, str, str]]:
    """The one remembrance or science line for that date: (key, title, line), or None. HR's calendar entries of kind 'remember' come first."""
    for e in extra or []:
        return ((e.get("n") or "").lower(), e.get("n"), e.get("line") or "")
    items = REMEMBER.get((month, day))
    return items[year % len(items)] if items else None


def fixed_wish(month: int, day: int) -> List[str]:
    return [n for m, d, n in FIXED_WISH if (m, d) == (month, day)]


_cal_cache: Dict[str, Tuple[Any, Dict[str, List[Dict[str, Any]]]]] = {}


def load_calendar(path: str) -> Dict[str, List[Dict[str, Any]]]:
    """config/festival_calendar.json -> {'YYYY-MM-DD': [{'n': name, 'k': 'festival'|'solemn'|'remember', 'line': ...}]}. Re-read when the file changes.
    A missing or damaged file is simply an empty calendar."""
    try:
        mt = (os.path.getmtime(path), os.path.getsize(path))        # size too: two quick saves can share a timestamp
    except OSError:
        return {}
    got = _cal_cache.get(path)
    if got and got[0] == mt:
        return got[1]
    out: Dict[str, List[Dict[str, Any]]] = {}
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        for year, rows in (raw.get("years") or {}).items():
            for r in rows or []:
                try:
                    d = datetime.date.fromisoformat(str(r["d"]))
                except (KeyError, ValueError):
                    continue
                if str(d.year) != str(year) or not str(r.get("n") or "").strip():
                    continue
                out.setdefault(d.isoformat(), []).append({"n": str(r["n"]).strip(), "k": r.get("k") if r.get("k") in ("festival", "solemn", "remember") else "festival",
                                                          "line": str(r.get("line") or ""), "s": str(r.get("s") or ""), "t": bool(r.get("t"))})
    except (OSError, ValueError, AttributeError, TypeError):
        out = {}
    _cal_cache[path] = (mt, out)
    return out


# ---- how a festival card looks and celebrates -------------------------------------------------------------------------------
# A card's effect ("fx") is one of these. HR can set one per festival in config/festival_calendar.json: either on an entry
# ("s": "petals") or for any festival, holiday or not, by name in the top-level "styles" map ({"Pongal": "kites"}).
FX_PROFILES = ("party", "tri", "diwali", "gold", "eid", "xmas", "holi", "kite", "petal", "heart")
FX_ALIASES = {"fireworks": "gold", "petals": "petal", "flowers": "petal", "kites": "kite", "powder": "holi", "colours": "holi", "colors": "holi",
              "hearts": "heart", "snow": "xmas", "lamps": "diwali", "tricolour": "tri", "tricolor": "tri", "crescent": "eid", "confetti": "party"}
_LOOK_BY_FX = {"tri": "tri", "diwali": "diwali", "holi": "holi", "eid": "eid", "xmas": "xmas", "kite": "kite", "petal": "lotus", "heart": "rakhi", "gold": "gold", "party": ""}
_FX_WORDS = [
    (("republic", "independence"), "tri"), (("diwali", "deepavali", "lakshmi"), "diwali"), (("holi", "holika"), "holi"),
    (("eid", "ramzan", "bakri", "id-ul", "id-e"), "eid"), (("christmas",), "xmas"), (("sankranti", "pongal", "makar", "uttarayan", "lohri"), "kite"),
    (("dussehra", "navratri", "navaratri", "vijayadashami", "ganesh", "durga", "onam", "women", "vasant"), "petal"), (("raksha", "rakhi", "bhai dooj"), "heart"),
    (("new year",), "gold"), (("valentine", "mother"), "heart"), (("environment", "yoga", "guru purnima", "akshaya", "shivaji"), "petal"),
]
_sty_cache: Dict[str, Tuple[Any, Dict[str, str]]] = {}


def fx_name(v: Any) -> str:
    """A style word as HR may have typed it -> the profile name, or '' when it is not one we know."""
    v = str(v or "").strip().lower()
    v = FX_ALIASES.get(v, v)
    return v if v in FX_PROFILES else ""


def calendar_styles(path: str) -> Dict[str, str]:
    """The top-level "styles" map of the festival file: {lower-case festival name: style as typed}."""
    try:
        mt = (os.path.getmtime(path), os.path.getsize(path))        # size too: two quick saves can share a timestamp
    except OSError:
        return {}
    got = _sty_cache.get(path)
    if got and got[0] == mt:
        return got[1]
    out: Dict[str, str] = {}
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        for k, v in (raw.get("styles") or {}).items():
            if str(k).strip() and not str(k).startswith("_"):
                out[str(k).strip().lower()] = str(v)
    except (OSError, ValueError, AttributeError, TypeError):
        out = {}
    _sty_cache[path] = (mt, out)
    return out


def style_for(names: str, custom: Optional[Dict[str, str]] = None, entry: Optional[Dict[str, str]] = None) -> Tuple[str, str]:
    """(fx, look) for a festival today. Order: the entry's own style, then HR's styles map, then the built-in word list, then a plain party."""
    import re as _re
    low = (names or "").lower()
    fx = ""
    for tbl in (entry or {}, custom or {}):
        for k, v in tbl.items():
            if k and k in low and fx_name(v):
                fx = fx_name(v)
                break
        if fx:
            break
    if not fx:
        for words, st in _FX_WORDS:
            if any(_re.search(r"(?<![a-z])" + _re.escape(w) + r"(?![a-z])", low) for w in words):
                fx = st
                break
    fx = fx or "party"
    look = "onam" if fx == "petal" and "onam" in low else "women" if fx == "petal" and "women" in low else _LOOK_BY_FX[fx]
    return fx, look


def calendar_years(cal: Dict[str, List[Dict[str, Any]]]) -> Dict[int, int]:
    n: Dict[int, int] = {}
    for iso, rows in cal.items():
        n[int(iso[:4])] = n.get(int(iso[:4]), 0) + len(rows)
    return n


def is_solemn(name: str, kind: str = "festival") -> bool:
    return kind == "solemn" or any(w in (name or "").lower() for w in SOLEMN_WORDS)


def parse_md(text: str) -> Optional[Tuple[int, int]]:
    """Month and day only, from YYYY-MM-DD or DD-MM-YYYY (or with / or .). The year of birth is deliberately dropped."""
    import re
    t = (text or "").strip()
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t)
    if m:
        mo, d = int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", t)
        if not m:
            return None
        d, mo = int(m.group(1)), int(m.group(2))
    return (mo, d) if 1 <= mo <= 12 and 1 <= d <= 31 else None


def parse_date(text: str) -> Optional[datetime.date]:
    import re
    t = (text or "").strip()
    try:
        m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", t)
        if m:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", t)
        if m:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None
    return None


def on_date(md: Tuple[int, int], year: int) -> Optional[datetime.date]:
    """That month-day in that year; 29 February is celebrated on 28 February in a year that has none."""
    try:
        return datetime.date(year, md[0], md[1])
    except ValueError:
        return datetime.date(year, 2, 28) if md == (2, 29) else None
