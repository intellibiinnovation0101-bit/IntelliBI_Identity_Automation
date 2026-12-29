"""Start-of-day welcome and logoff-reminder text, built from fixed libraries (no outside service, nothing paid).
A person's lines come from a per-person shuffled order that advances one step a day, and a line combination the person has seen in the
last 30 days is skipped, so nobody sees the same message twice in a month and two people on the same day usually see different ones.
Context that changes the message: the branch's weather for the day (rain, hot, cool, sunny; cached once a day) and a festival from HR's
holiday list. Quotes: only well-documented attributions. HR can add quotes, lines and festival greetings in config/daily_messages_extra.json."""
import hashlib
import random
from typing import Any, Dict, Iterable, List, Optional

from .brand import brand_name

THEMES = ["monday", "wednesday", "friday", "rain", "festive", "wellness", "gratitude", "growth"]

HEAD = {
    "monday": ["A strong start, {n}!", "Fresh week, fresh page, {n}", "Monday done well, {n}", "One good week begins here, {n}"],
    "wednesday": ["Halfway there, {n}!", "Wonderful Wednesday, {n}", "Over the hump, {n}", "Steady midweek, {n}"],
    "friday": ["Fantastic Friday, {n}!", "You made it to Friday, {n}", "Week well finished, {n}", "Friday glow, {n}"],
    "wellness": ["A kind finish, {n}", "Look after you, {n}", "Breathe out, {n}", "Rest is part of the job, {n}"],
    "gratitude": ["Thank you, {n}", "Noticed and valued, {n}", "Grateful for you, {n}", "Well done today, {n}"],
    "growth": ["A little better each day, {n}", "Small steps, {n}", "Learning counts, {n}", "Keep growing, {n}"],
}
SHEAD = {
    "monday": ["A fresh week, {n}!", "Ready for Monday, {n}?", "New week, clear head, {n}", "Let us make it count, {n}"],
    "wednesday": ["Midweek energy, {n}!", "Keep the rhythm, {n}", "Wonderful Wednesday, {n}", "The week is yours, {n}"],
    "friday": ["Finish strong, {n}!", "Fantastic Friday, {n}", "Friday is here, {n}", "One more good day, {n}"],
    "wellness": ["A calm start, {n}", "Begin gently, {n}", "Water, stretch, go, {n}", "Easy does it, {n}"],
    "gratitude": ["Glad you are here, {n}", "Good to see you, {n}", "Thank you for showing up, {n}", "Welcome back, {n}"],
    "growth": ["Today is a fresh page, {n}", "Learn one thing today, {n}", "Small steps again, {n}", "Let us grow, {n}"],
}
DAYL = [
    ["A new week has begun, and one small win today is enough.", "Mondays go easier with a clear first task. You handled yours."],
    ["Tuesday rarely gets credit, so here is some: steady work moves the week.", "Two days in and the rhythm is set. Nicely done."],
    ["The week is half done, and so is half of the effort needed.", "Midweek is a good moment to be pleased with what is finished."],
    ["Thursday brings the weekend into view, and it has been earned.", "One more day to go, and today has been a solid one."],
    ["The week's calls are made and the follow-ups are logged. Be proud of that.", "Friday evening is the right time to switch off properly."],
    ["Thank you for giving the weekend to the work. It is noticed.", "A weekend shift deserves a proper rest afterwards."],
]
SDAY = [
    ["It is Monday, so pick one clear first task and the day will follow.", "A new week gives everything a clean slate. Start with the easiest win."],
    ["Tuesday is where the week finds its rhythm. Settle in.", "Yesterday is done. Today only needs your usual steady best."],
    ["Midweek is the perfect time to finish what you started on Monday.", "Halfway through the week with the best of it still ahead."],
    ["Thursday: close the open loops today and Friday will feel light.", "The weekend is in sight. One focused day gets you there."],
    ["It is Friday, so finish the loose ends and enjoy the sense of a week well done.", "Friday is for wrapping up cleanly and leaving on a high."],
    ["Thank you for coming in at the weekend. Take it at your own pace.", "A quieter day is a good day to clear what has been waiting."],
]
CAT = {
    "appreciation": ["Your steady work makes everyone's week easier, and it is noticed.", "Thank you for the care you put into the small things today.",
                     "Reliable work like yours is the reason the team runs smoothly.", "Your effort this week has been valued, even when nobody said it out loud.",
                     "Good work is rarely loud. Yours has been consistent and appreciated.",
                     "The follow-ups you finished today are somebody's better experience tomorrow.", "Thank you for the patience you showed on the hard calls today.", "Steady, careful work like yours is what customers remember."],
    "wellness": ["Roll your shoulders, take a few slow breaths and drink some water before you leave.", "Stand up and stretch for a minute before you head out. Your back will thank you.",
                 "Give your eyes a rest: look at something far away for twenty seconds.", "A short walk on the way home does more for a tired mind than another cup of tea.",
                 "Put the phone down for ten minutes tonight and rest properly.",
                 "Drink a glass of water now. It is the easiest healthy habit there is.", "Sit back for a minute and unclench your jaw and shoulders.", "Take the stairs, or a slow walk, on your way out and let the day drop away."],
    "balance": ["Work will still be here tomorrow. Tonight belongs to you and your family.", "Close the laptop with a clear mind. Tomorrow's tasks can wait their turn.",
                "Leave on time if you can. Rest is part of doing good work.", "Make one small plan for the evening that has nothing to do with work.",
                "Switch off fully tonight and come back with fresh energy.",
                "A good evening makes tomorrow's work better. Go and have one.", "Call someone you like on the way home. It resets the day.", "Be proud of what is done, and let the rest be tomorrow's."],
    "humour": ["Your chair has done a full shift too and would like the evening off.", "Nobody has ever regretted closing their inbox at the end of the day.",
               "Tea tastes better after work than during it. That is simply science.", "Your to-do list will politely wait overnight. Lists are patient like that.",
               "The coffee machine would like a word of thanks for the day too.", "Closing the laptop is the best keyboard shortcut of the evening."],
    "fact": ["Fun fact: octopuses have three hearts, so you are doing well with one.", "Fun fact: a day on Venus is longer than its year, so your day is quite reasonable.",
             "Fun fact: bananas are botanically berries. Not everything is what it seems.", "Fun fact: sharks are older than trees. Some things take time to mature.",
             "Fun fact: a group of flamingos is called a flamboyance. Make your evening one.", "Fun fact: a day on Mars lasts about 24 hours and 37 minutes, so even Mars has a long day.",
             "Fun fact: the Eiffel Tower grows a little taller in summer as the iron warms up. Even towers feel the heat."],
}
SCAT = {
    "focus": ["Pick the one task that matters most and do it first.", "Write down your top three for today and start with the hardest.",
              "Silence the noise for the first hour and give one task your full attention.", "Take five minutes to plan the day. It saves an hour later.",
              "Start with the call you are putting off. The rest gets easier.",
              "Finish one follow-up completely before you open the next.", "Decide now what would make today a good day, and do that first."],
    "energy": ["Sit tall, take three slow breaths and begin with a smile.", "A glass of water and a stretch is the best coffee substitute.",
               "Open a window or step outside for a minute to wake up the day.", "Move a little between tasks. Your energy will stay up.",
               "Greet a teammate with a real hello. Good days are built on small things.",
               "Stand up, roll your shoulders and start the day with a long breath.", "A quick walk to the water cooler is a free reset."],
    "team": ["A kind word to a colleague today will come back to you.", "Ask a teammate how they are, and mean it.",
             "Share one useful tip with someone today. Teams grow that way.", "Say thank you to someone who helped you recently.",
             "Offer to help one person today without being asked.", "Celebrate a teammate's small win out loud."],
    "humour": ["Today's forecast: a strong chance of getting things done.", "Your inbox has been waiting patiently. Be kind to it.", "Coffee is optional. A good attitude is free.", "A calm start works better than a rushed one, and costs nothing."],
    "fact": CAT["fact"],
}
QUOTES = [
    ("Well done is better than well said.", "Benjamin Franklin", ["friday", "monday", "growth"]),
    ("The journey of a thousand miles begins with a single step.", "Lao Tzu", ["monday", "growth", "wednesday"]),
    ("The only way to do great work is to love what you do.", "Steve Jobs", ["monday", "friday", "growth"]),
    ("Gratitude is not only the greatest of virtues, but the parent of all others.", "Cicero", ["gratitude", "friday"]),
    ("Rest is not idleness.", "John Lubbock", ["wellness", "friday"]),
    ("Let your life lightly dance on the edges of Time like dew on the tip of a leaf.", "Rabindranath Tagore", ["wellness", "gratitude"]),
    ("Knowing is not enough; we must apply.", "Johann Wolfgang von Goethe", ["growth", "wednesday"]),
    ("Do what you can, with what you have, where you are.", "Theodore Roosevelt", ["wednesday", "monday", "growth"]),
    ("Into each life some rain must fall.", "Henry Wadsworth Longfellow", ["rain"]),
    ("The best way out is always through.", "Robert Frost", ["wednesday", "growth", "rain"]),
    ("Gratitude turns what we have into enough.", "Melody Beattie", ["gratitude", "festive", "wellness"]),
]
EXTRA_FILE = "daily_messages_extra.json"

WX_END = {
    "rain": ["Rain is forecast at your branch today, so carry an umbrella and leave a few minutes early.", "It may be a wet evening outside. Take the road slowly and enjoy something warm at home.",
             "Wet roads ahead: allow extra time, and the tea will taste better when you get home."],
    "hot": ["It was a warm day at your branch, so a glass of water before you leave is a good idea.", "Hot weather today. Wear something light for the journey and stay hydrated.",
            "The heat has been strong today. Drink water and take the shaded side of the road."],
    "cool": ["A cool, pleasant evening is waiting outside, good for a short walk after work.", "The air is fresh today, which makes the journey home a little easier.",
             "Pleasant weather at your branch today. Enjoy the evening air on the way home."],
    "sunny": ["The sun was out at your branch today, a good reason to step outside for a few minutes before you leave.", "A bright day outside. Take a moment of daylight on your way out.",
              "Clear skies at your branch today. The evening should be lovely."],
}
WX_START = {
    "rain": ["Rain is forecast at your branch today, so keep an umbrella close and allow extra time.", "A wet day outside, which makes a good day to focus indoors.",
             "Rain outside, steady work inside. Keep an umbrella handy for later."],
    "hot": ["It is going to be a warm day at your branch, so keep water at your desk.", "Hot weather today. Take short breaks and drink water regularly.",
            "A warm one is forecast. Pace yourself and keep a bottle of water close."],
    "cool": ["A cool and pleasant day is forecast at your branch, a good day for clear thinking.", "The air is fresh this morning, which is a good way to start.",
             "Pleasant weather at your branch today. A good day for focused work."],
    "sunny": ["It is a bright day at your branch. A little sunlight early helps the whole day.", "Clear skies at your branch today. A good day to begin.",
              "Sunshine at your branch today, and a fresh day ahead."],
}
OCC = {
    "diwali": ["Wishing you and your family a bright and happy Diwali.", "May the festival of lights bring you warmth, good health and time with the people you love."],
    "holi": ["Happy Holi! May the day be as colourful as you hope.", "Wishing you joyful colours and good company this Holi."],
    "republic": ["Happy Republic Day. Take a moment today to appreciate how much we build together.", "Republic Day greetings to you and your family."],
    "independence": ["Happy Independence Day. Wishing you a proud and peaceful day.", "Independence Day greetings to you and your family."],
    "women": ["Happy International Women's Day. Thank you for the work and care you bring to the team.", "On Women's Day, a warm thank you for everything you contribute."],
    "christmas": ["Merry Christmas. Wishing you a peaceful day with the people who matter most.", "Season's greetings to you and your family."],
    "eid": ["Eid Mubarak. Wishing you and your family a blessed and joyful day.", "May this Eid bring you peace, health and happiness."],
    "gandhi": ["On Gandhi Jayanti, a moment of calm and kindness for the day ahead.", "Wishing you a peaceful Gandhi Jayanti."],
    "ganesh": ["Ganpati Bappa Morya. Wishing you and your family a blessed and joyful Ganesh Chaturthi.", "May Ganesh Chaturthi bring good beginnings to you and your family."],
    "dussehra": ["Happy Dussehra. May good prevail in everything you do.", "Wishing you a joyful and victorious Dussehra."],
    "new year": ["Happy New Year. Wishing you good health and a year of steady progress.", "A warm welcome to the new year, with best wishes for you and your family."],
    "makar": ["Happy Makar Sankranti. Wishing you sweetness and good cheer.", "Til gul ghya, god god bola. Happy Sankranti!"],
    "gudi": ["Happy Gudi Padwa. Wishing you a bright and prosperous new year.", "Warm Gudi Padwa wishes to you and your family."],
    "may day": ["Happy Maharashtra Day. Warm wishes to you and your family.", "Wishing you a proud Maharashtra Day."],
    "good friday": ["A quiet and peaceful Good Friday to those who observe it.", "Wishing you a calm and reflective day."],
    "buddha": ["Wishing you peace and calm this Buddha Purnima.", "A peaceful Buddha Purnima to you and your family."],
    "ambedkar": ["On Ambedkar Jayanti, a moment of respect for equality and learning.", "Wishing you a thoughtful Ambedkar Jayanti."],
    "labour": ["Wishing you a restful Labour Day. Thank you for the work you do.", "Labour Day greetings, and thank you for your effort."],
}
OCC.update({
    "navratri": ["Wishing you and your family a joyful and blessed Navratri.", "Happy Navratri. May the nine days bring energy and good cheer."],
    "shivaji": ["Jai Bhavani, Jai Shivaji. Warm wishes on Chhatrapati Shivaji Maharaj Jayanti.", "Remembering the courage and fair rule of Chhatrapati Shivaji Maharaj, with respect and pride."],
    "valentine": ["Happy Valentine's Day. Wishing you warmth and good company today.", "A warm Valentine's Day to you and the people you care about."],
    "mother": ["Happy Mother's Day. A warm wish to every mother, and to everyone who has been one to us.", "Happy Mother's Day. Take a moment today to call the person who raised you."],
    "father": ["Happy Father's Day. Wishing you a warm day with your family.", "Happy Father's Day. A thought today for the fathers and father figures in our lives."],
    "friendship": ["Happy Friendship Day. Thank you to the friends who make work a better place.", "Happy Friendship Day. Say a real hello to someone on the team today."],
    "environment": ["Happy World Environment Day. One small green habit today is a good place to start.", "On World Environment Day, a thought for the planet we share."],
    "yoga": ["Happy International Yoga Day. A few minutes of stretching and slow breathing is a good start.", "Happy Yoga Day. Take a short mindful break today."],
    "men's day": ["Happy International Men's Day. Wishing a good day to the men of the team.", "On International Men's Day, thank you for all you bring to the team."],
    "guru purnima": ["Happy Guru Purnima. A thank-you to every teacher and mentor who shaped us.", "Guru Purnima greetings to you and your family."],
    "akshaya": ["Happy Akshaya Tritiya. Wishing you lasting prosperity and good health.", "Akshaya Tritiya greetings to you and your family."],
    "teachers": ["Happy Teachers' Day. Thank you to everyone who teaches and mentors us.", "Teachers' Day greetings, and a thank-you to every teacher who made a difference."],
    "engineers": ["Happy Engineers' Day. Thank you to everyone who builds things and solves problems.", "Engineers' Day greetings to the people who make things work."],
    "children": ["Happy Children's Day. May we all keep a little of that curiosity.", "Happy Children's Day to you and the young ones in your life."],
    "shivratri": ["Wishing you and your family a peaceful and blessed Maha Shivratri.", "Om Namah Shivaya. Warm wishes on Maha Shivratri."],
    "ram navami": ["Wishing you and your family a blessed Ram Navami.", "Happy Ram Navami. May the day bring peace and good beginnings."],
    "mahavir": ["Wishing you a peaceful Mahavir Jayanti, a day of non-violence and compassion.", "Mahavir Jayanti greetings to you and your family."],
    "janmashtami": ["Happy Janmashtami! Wishing you and your family joy and blessings.", "May Janmashtami fill your day with joy and good cheer."],
    "raksha": ["Happy Raksha Bandhan. Wishing you a day of warm bonds and sweet moments.", "Raksha Bandhan greetings to you and your family."],
    "onam": ["Happy Onam! Wishing you a joyful and bountiful festival.", "Onam greetings to you and your family."],
    "guru nanak": ["Wishing you peace and blessings on Guru Nanak Jayanti.", "Happy Gurpurab to you and your family."],
    "baisakhi": ["Happy Baisakhi. Wishing you a bright and prosperous season.", "Baisakhi greetings to you and your family."],
    "bhai dooj": ["Happy Bhai Dooj. Wishing you and your family a day of love and togetherness.", "Bhai Dooj greetings to you and your family."],
    "easter": ["Happy Easter. Wishing you a joyful and peaceful day.", "Easter greetings to you and your family."],
    "vasant panchami": ["Happy Vasant Panchami. May the day bring learning and fresh beginnings.", "Warm Vasant Panchami wishes to you and your family."],
    "rath yatra": ["Wishing you a blessed Rath Yatra.", "Rath Yatra greetings to you and your family."],
    "pongal": ["Happy Pongal. Wishing you a bountiful and joyful harvest festival.", "Pongal greetings to you and your family."],
    "muharram": ["Thinking of everyone who observes Muharram today, with respect and good wishes for a calm day.", "A calm and respectful day to all who observe Muharram."],
})
OCC_BEFORE = ["Wishing you and your family a happy {o} {w}.", "Looking ahead to {o} {w}: warm wishes to you and your family.", "May {o} {w} bring joy to you and your family."]
SOLEMN_DAY = ["Thinking of everyone who observes {o} today, with respect and good wishes.", "A calm and respectful day to all who observe {o}."]
SOLEMN_BEFORE = ["Thinking of those who observe {o} {w}, with respect and good wishes.", "A calm and thoughtful day to all who observe {o} {w}."]
HEAD_SOLEMN = ["A quiet thought, {n}", "A calm day, {n}", "With respect, {n}", "Gentle wishes, {n}"]
HEAD_BEFORE = {"tomorrow": ["Warm wishes for tomorrow, {n}", "A bright day ahead, {n}", "Almost here, {n}", "Festival eve, {n}"],
               "later": ["Warm wishes ahead, {n}", "A festive break ahead, {n}", "Looking forward, {n}", "Enjoy the break, {n}"]}
HEAD_BDAY = ["Happy Birthday, {n}!", "Many happy returns, {n}!", "It is your day, {n}!", "Cheers to you, {n}!"]
HEAD_BDAY_LATE = ["Belated happy birthday, {n}!", "Happy birthday, {n}, a little late!", "A belated cheer for you, {n}!", "We still celebrate you, {n}!"]
HEAD_ANNIV = ["{y} with us, {n}!", "Happy work anniversary, {n}!", "Thank you for {y}, {n}", "Here is to {y}, {n}!"]
HEAD_ANNIV_LATE = ["Belated congratulations, {n}!", "A late cheer for {y}, {n}!"]
BDAY = ["Wishing you a wonderful birthday filled with good things.", "May your day be as bright as the smile you bring to the team.",
        "The whole team wishes you a happy birthday and a great year ahead.", "Today is yours. Enjoy every moment of it.",
        "Here is to health, happiness and plenty of cake today.", "Thank you for what you bring to IntelliBI. Have a lovely birthday."]
BDAY_LATE = ["A belated happy birthday! We hope it was a lovely one.", "We did not want to miss your birthday, so here are our warm wishes, a little late.",
             "Belated birthday wishes from the whole team. We hope the day was special.", "Birthdays deserve to be celebrated even when we are a little late. Happy birthday!"]
ANNIV = ["Thank you for {y} of hard work, care and good company at IntelliBI.", "{y} with IntelliBI today. Thank you for being part of the team.",
         "Congratulations on {y} with us. Your work is noticed and valued.", "Here is to {y} together, and to many good days ahead."]
ANNIV_SPECIAL = {5: ["Five years with IntelliBI is a real milestone. Thank you for the commitment and the care you have shown, day after day."],
                 10: ["Ten years. A whole decade of your work is part of what IntelliBI is today. Thank you, and congratulations."],
                 15: ["Fifteen years together is rare and precious. Thank you for everything you have built here."]}
OCC_GENERIC = ["Warm wishes to you and your family on {o}.", "Wishing you a happy and peaceful {o}.", "Thinking of you and your family this {o}."]
CATK_END = ["appreciation", "wellness", "balance", "humour", "fact"]
CATK_START = ["focus", "energy", "team", "humour", "fact"]


_extra_loaded = [None]


def load_extra(config_dir: str) -> None:
    """Add HR's own quotes / lines / festival greetings from config/daily_messages_extra.json, when the file exists. Bad entries are ignored."""
    import json
    import os
    path = os.path.join(config_dir or "", EXTRA_FILE)
    if _extra_loaded[0] == path:
        return
    _extra_loaded[0] = path
    try:
        with open(path, encoding="utf-8") as f:
            x = json.load(f)
    except (OSError, ValueError):
        return
    for q in x.get("quotes", []):
        if isinstance(q, dict) and q.get("t") and q.get("a"):
            QUOTES.append((str(q["t"]), str(q["a"]), [g for g in q.get("g", []) if g in THEMES] or ["growth"]))
    for bank, target in (("end", CAT), ("start", SCAT)):
        for k, lines in (x.get(bank, {}) or {}).items():
            if k in target and isinstance(lines, list):
                target[k].extend(str(l) for l in lines if l)
    for k, lines in (x.get("occasions", {}) or {}).items():
        if isinstance(lines, list) and lines:
            OCC[str(k).lower()] = [str(l) for l in lines]


def _rng(*parts: Any) -> random.Random:
    return random.Random(int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16], 16))


def _pick(emp: str, bank: str, items: List[Any], n: int) -> Any:
    order = list(range(len(items)))
    _rng(emp, bank, len(items)).shuffle(order)
    return items[order[n % len(items)]]


def first_name(full: str) -> str:
    """The name a card greets: the first word. A word typed all in small or all in capital letters gets one capital; a word that has
    its own capitals is kept exactly as written. 29-Dec-2026: .capitalize() turned "IntelliBI Director" into "Intellibi" on the
    Director's card; the company name is always written IntelliBI (BI = Business Intelligence)."""
    parts = (full or "").strip().split()
    if not parts:
        return "there"
    w = parts[0]
    return brand_name(w.capitalize() if w in (w.lower(), w.upper()) else w)


ALIASES = {"ramzan": "eid", "id-ul": "eid", "bakri": "eid", "id-e": "eid", "sankranti": "makar", "ashura": "muharram", "maharashtra": "may day", "gurpurab": "guru nanak", "navaratri": "navratri", "holika": "holi", "navratri": "navratri", "vijayadashami": "dussehra", "lakshmi": "diwali", "deepavali": "diwali"}


def occasion_key(name: str) -> str:
    low = (name or "").lower()
    for a, k in ALIASES.items():
        if a in low:
            return k
    for k in OCC:
        if k in low:
            return k
    return ""


def theme_for(emp: str, wd: int, n: int, wx: str = "", occ: str = "") -> str:
    if occ:
        return "festive"
    if wx == "rain":
        return "rain"
    if wd == 0:
        return "monday"
    if wd == 2:
        return "wednesday"
    if wd == 4:
        return "friday"
    return _pick(emp, "tt", ["growth", "wellness", "gratitude"], n)


def signature(c: Dict[str, Any]) -> str:
    return "|".join((c["head"], c["l1"], c["l2"], c["quote"]))


def compose(emp_id: str, full_name: str, n: int, wd: int, kind: str, slot: str = "morning", wx: str = "", occ: str = "",
            avoid: Optional[Iterable[str]] = None, ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """n: whole days since 1970 (India date); wd: 0 = Monday ... 6 = Sunday; kind: 'start' or 'end'; slot: 'morning' or 'afternoon';
    wx: '' | rain | hot | cool | sunny (the branch's weather today); occ: name of today's festival in HR's list, or ''.
    ctx (optional): {'fest': {'names', 'key', 'when': 'today' | 'tomorrow' | 'on Monday', 'solemn'}, 'bday': {'belated'}, 'anniv': {'years', 'belated'}}.
    avoid: signatures of messages this person has had recently; the result is not one of them (while an alternative exists)."""
    bad = set(avoid or ())
    c = {}
    for salt in range(80):
        c = _compose(emp_id, full_name, n, wd, kind, slot, wx, occ, salt, ctx or {})
        if signature(c) not in bad:
            break
    return c


def _years(y: int) -> str:
    return "1 year" if y == 1 else "%d years" % y


def _fest_line(emp_id: str, k: str, fest: Dict[str, Any], n: int, salt: int) -> str:
    o, w, solemn = fest["names"], fest.get("when", "today"), bool(fest.get("solemn"))
    key = fest.get("key") or occasion_key(o)
    if w == "today":
        lines = SOLEMN_DAY if solemn and key not in ("good friday", "muharram") else (OCC[key] if key in OCC else OCC_GENERIC)
        return _pick(emp_id, k + "o-" + (key or "gen") + ("s" if solemn else ""), lines, n + salt).replace("{o}", o)
    return _pick(emp_id, k + "b-" + (key or "gen"), SOLEMN_BEFORE if solemn else OCC_BEFORE, n + salt).replace("{o}", o).replace("{w}", w)


def _compose(emp_id, full_name, n, wd, kind, slot, wx, occ, salt, ctx=None):
    start = kind == "start"
    name = first_name(full_name)
    ctx = ctx or {}
    fest = ctx.get("fest") or ({"names": occ, "key": occasion_key(occ), "when": "today", "solemn": False} if occ else None)
    bd, an = ctx.get("bday"), ctx.get("anniv")
    solemn = bool(fest and fest.get("solemn"))
    th = ("birthday" if bd else "anniversary" if an else "wellness" if solemn else
          theme_for(emp_id, wd, n, wx, fest["names"] if fest else ""))
    k = "s" if start else "e"
    idx = 5 if wd >= 5 else wd

    bank_th = th if th in HEAD else ("gratitude" if th in ("festive", "birthday", "anniversary") else "wellness")
    head = _pick(emp_id, k + "h-" + th, (SHEAD if start else HEAD)[bank_th], n + salt).replace("{n}", name)
    if bd:
        head = _pick(emp_id, k + "hb", HEAD_BDAY_LATE if bd.get("belated") else HEAD_BDAY, n + salt).replace("{n}", name)
    elif an:
        head = _pick(emp_id, k + "ha", HEAD_ANNIV_LATE if an.get("belated") else HEAD_ANNIV, n + salt).replace("{n}", name).replace("{y}", _years(an["years"]))
    elif th == "rain":
        head = _pick(emp_id, k + "rh", (["A rainy start, {n}", "Cosy and focused, {n}", "Umbrella ready, {n}?", "Rain outside, steady inside, {n}"] if start else
                                        ["Mind the rain, {n}", "A cosy rainy evening, {n}", "Umbrella day, {n}", "Wet roads ahead, {n}"]), n + salt).replace("{n}", name)
    if not (bd or an) and fest and not (th == "rain" and not solemn):
        w = fest.get("when", "today")
        if solemn:
            head = _pick(emp_id, k + "sh", HEAD_SOLEMN, n + salt).replace("{n}", name)
        elif w != "today":
            head = _pick(emp_id, k + "bf", HEAD_BEFORE["tomorrow" if w == "tomorrow" else "later"], n + salt).replace("{n}", name)
        else:
            head = _pick(emp_id, k + "fh", (["Happy {o}, {n}!", "A bright morning, {n}", "Celebrate and begin, {n}", "Warm wishes, {n}"] if start else
                                            ["Warm wishes, {n}", "A bright day, {n}", "Celebrate well, {n}", "Happy {o}, {n}!"]), n + salt).replace("{n}", name).replace("{o}", fest["names"])
    wishes = []
    if bd:
        wishes.append(_pick(emp_id, k + "bl", BDAY_LATE if bd.get("belated") else BDAY, n + salt))
    if an:
        sp = ANNIV_SPECIAL.get(an["years"])
        wishes.append(_pick(emp_id, k + "al", sp if sp and not an.get("belated") else ANNIV, n + salt).replace("{y}", _years(an["years"])))
    if fest:
        wishes.append(_fest_line(emp_id, k, fest, n, salt))
    if wishes:
        l1 = wishes[0]
    elif wx in WX_END:
        l1 = _pick(emp_id, k + "w-" + wx, (WX_START if start else WX_END)[wx], n + salt)
    else:
        l1 = _pick(emp_id, k + "d" + str(idx), (SDAY if start else DAYL)[idx], n // 7 + salt)
    if start:
        cat = "energy" if th == "wellness" else "team" if th in ("gratitude", "birthday", "anniversary") else CATK_START[_pick(emp_id, "scat", [0, 1, 2, 3, 4], n)]
        bank = SCAT
    else:
        cat = "wellness" if th == "wellness" else "appreciation" if th in ("gratitude", "birthday", "anniversary") else CATK_END[_pick(emp_id, "cat", [0, 1, 2, 3, 4], n)]
        bank = CAT
    l2 = wishes[1] if len(wishes) > 1 else _pick(emp_id, k + "c-" + cat, bank[cat], n // 5 + n + salt * 3)
    pool = [q for q in QUOTES if th in q[2]] or QUOTES
    qt, qa, _ = _pick(emp_id, k + "q-" + th, pool, n + salt)
    return {"theme": th, "head": head, "l1": l1, "l2": l2, "quote": qt, "by": qa, "kind": kind, "name": name, "slot": slot}


def greeting(card: Dict[str, Any]) -> str:
    hello = ("Good morning" if card["slot"] == "morning" else "Good afternoon") if card["kind"] == "start" else "Good evening"
    return hello + ", " + card["name"]
