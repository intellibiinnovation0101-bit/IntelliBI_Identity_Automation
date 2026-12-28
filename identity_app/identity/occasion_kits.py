"""Occasion kits: for every festival, national day, awareness day and remembrance day, its own symbol, colours, border pattern, falling
pieces, sound, tone and wording, so that no two occasions look alike and no two colleagues read the same message.

The kits live in config/occasion_kits.json (wording, colours, tone, how to recognise the occasion) and config/occasion_icons.json
(the symbols, one small SVG each). HR may edit both; they are re-read when they change. Nothing here touches a database or the network,
and a missing or damaged file simply means "no kits": the cards then fall back to the ordinary festival wording.

Tone: celebrate (confetti and sound as the Director allows), gentle (soft petals and a soft sound, never confetti), quiet (still and silent).
"""
import json
import os
import re
import zlib
from typing import Any, Dict, List, Optional, Tuple

KITS_FILE = "occasion_kits.json"
ICONS_FILE = "occasion_icons.json"
TONES = ("celebrate", "gentle", "quiet")
QUIETABLE = ("Festival", "National", "Awareness day")      # an employee may switch these off for themselves; remembrance and solemn days always stay as they are
_cache: Dict[str, Tuple[Any, Dict[str, Any]]] = {}

TOUCH = [("Wishing everyone at {b} a lovely day.", "b"), ("{y} with us, and it shows. Thank you.", "y"),
         ("Thank you for the care you put into your work.", ""), ("From all of us at IntelliBI, to you and yours.", "")]
TOUCH_QUIET = [("Thinking of everyone at {b} today.", "b"), ("With respect, from all of us at IntelliBI.", ""),
               ("Be kind to yourself and to others today.", ""), ("Take the day gently.", "")]


def _stamp(path: str):
    try:
        return (os.path.getmtime(path), os.path.getsize(path))
    except OSError:
        return None


def load(config_dir: str) -> Dict[str, Any]:
    """{'kits': {key: kit}, 'featured': {branch word: [kit key]}, 'icons': {name: svg}} - empty parts when the files are missing or damaged."""
    kp, ip = os.path.join(config_dir or "", KITS_FILE), os.path.join(config_dir or "", ICONS_FILE)
    st = (_stamp(kp), _stamp(ip))
    got = _cache.get(kp)
    if got and got[0] == st:
        return got[1]
    out: Dict[str, Any] = {"kits": {}, "featured": {}, "icons": {}, "problems": []}
    try:
        with open(kp, encoding="utf-8") as f:
            raw = json.load(f)
        icons: Dict[str, str] = {}
        try:
            with open(ip, encoding="utf-8") as f:
                icons = {str(k): str(v) for k, v in (json.load(f).get("icons") or {}).items()}
        except (OSError, ValueError, AttributeError):
            out["problems"].append("occasion_icons.json is missing or damaged")
        out["icons"] = icons
        for k, v in (raw.get("kits") or {}).items():
            kit = _clean(str(k), v, icons, out["problems"])
            if kit:
                out["kits"][str(k)] = kit
        out["featured"] = {str(w).lower(): [str(x) for x in ks] for w, ks in (raw.get("featured") or {}).items() if isinstance(ks, list)}
    except (OSError, ValueError, AttributeError, TypeError):
        out = {"kits": {}, "featured": {}, "icons": {}, "problems": ["occasion_kits.json is missing or damaged"]}
    _cache[kp] = (st, out)
    return out


def _clean(key: str, v: Any, icons: Dict[str, str], problems: List[str]) -> Optional[Dict[str, Any]]:
    """One kit, checked. A kit that cannot work (no symbol, no wording) is dropped and named in `problems`."""
    try:
        pal = [str(c) for c in v["pal"]]
        if len(pal) != 5 or not all(re.match(r"^#[0-9a-fA-F]{6}$", c) for c in pal):
            raise ValueError("colours")
        H, W, D = ([str(x) for x in v[n] if str(x).strip()] for n in ("H", "W", "D"))
        if not (H and W and D):
            raise ValueError("wording")
        if str(v["ic"]) not in icons:
            raise ValueError("symbol " + str(v["ic"]))
        tone = v.get("tone") if v.get("tone") in TONES else "celebrate"
        mot = [str(x) for x in (v.get("mot") or [])][:3]
        return {"key": key, "name": str(v.get("name") or key), "match": [str(w).lower().replace("\u2019", "'") for w in v.get("match", [])],
                "keys": [str(w).lower() for w in v.get("keys", [])], "cat": str(v.get("cat") or "Festival"), "tone": tone, "ic": str(v["ic"]),
                "pal": pal, "dk": 1 if v.get("dk") else 0, "mot": mot if len(mot) == 3 else None,
                "pt": {str(a): b for a, b in (v.get("pt") or {}).items()} if tone != "quiet" else {}, "snd": str(v.get("snd") or ""),
                "H": H, "W": W, "D": D, "MT": str(v.get("MT") or "About today"), "mean": str(v.get("mean") or ""), "mono": str(v.get("mono") or "")[:3],
                "regional": bool(v.get("regional")), "prio": int(v.get("prio", 5))}
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        problems.append("%s: %s" % (key, e))
        return None


def find(cfg: Dict[str, Any], name: str) -> Optional[Dict[str, Any]]:
    """The kit for a festival name: the longest recognising word wins ('Diwali Padwa' is the Padwa kit, not the Diwali kit)."""
    low = (name or "").lower().replace("\u2019", "'")
    best, score = None, 0
    for kit in cfg["kits"].values():
        for w in kit["match"]:
            if w and len(w) >= score and re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
                if len(w) > score or (best is not None and kit["prio"] < best["prio"]):
                    best, score = kit, len(w)
    return best


def pick(cfg: Dict[str, Any], names: List[str]) -> Tuple[Optional[Dict[str, Any]], str]:
    """The kit that owns the card when several occasions fall on one day (quiet first, then religious and national days, then awareness days),
    and the name of the other occasion for the 'Also today' line."""
    found = [(find(cfg, n), n) for n in names]
    found = [(k, n) for k, n in found if k]
    if not found:
        return None, ""
    found.sort(key=lambda x: (0 if x[0]["tone"] == "quiet" else 1, x[0]["prio"]))
    main = found[0][0]
    other = [n for n in names if (find(cfg, n) or {}).get("key") != main["key"]]
    return main, other[0] if other else ""


def for_remember(cfg: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    key = (key or "").lower()
    for kit in cfg["kits"].values():
        if key and (key in kit["keys"] or key == kit["key"] and kit["cat"] in ("Science and people", "Remembrance", "Solemn")):
            return kit
    return None


def featured(cfg: Dict[str, Any], branch: str, kit_key: str) -> bool:
    low = (branch or "").lower()
    return any(w in low and kit_key in ks for w, ks in cfg["featured"].items())


def _h(s: str) -> int:
    return zlib.crc32(s.encode("utf-8"))


def _years(y: int) -> str:
    return "One year" if y == 1 else "%d years" % y


def compose(kit: Dict[str, Any], first: str, rank: int, year: int, branch: str = "", years: int = 0) -> Dict[str, str]:
    """Heading, wish (with a personal touch) and suggestion for one person. People are ranked for the occasion and handed combinations in turn
    (2 headings x 3 wishes x 3 suggestions x 4 touches = 72), and the year shifts the starting point, so neighbours differ and nobody gets
    last year's text."""
    W, D, H = kit["W"], kit["D"], kit["H"]
    idx = max(rank, 0) + _h(kit["key"]) % 7 + (year - 2026) * 5
    w, d = idx % len(W), (idx // len(W)) % len(D)
    h, t = (idx // (len(W) * len(D))) % len(H), (idx // (len(W) * len(D) * len(H))) % 4
    tf = TOUCH_QUIET if kit["tone"] == "quiet" or kit["cat"] in ("Science and people", "Remembrance", "Solemn") else TOUCH
    for i in range(4):
        line, need = tf[(t + i) % 4]
        if need == "b" and not branch:
            continue
        if need == "y" and years < 1:
            continue
        touch = line.replace("{b}", branch).replace("{y}", _years(years))
        break
    else:
        touch = tf[3][0]
    return {"head": H[h].replace("{n}", first), "l1": W[w] + " " + touch, "l2": D[d]}


def card_fields(cfg: Dict[str, Any], kit: Dict[str, Any], tone: str, full: bool = True, art: bool = True) -> Dict[str, Any]:
    """What the card needs to wear the kit: symbol, colours, border, tone, monogram, and (when `full` and the tone allows) the falling pieces.
    art=False is the light version for a look-ahead card: symbol and colours only."""
    out: Dict[str, Any] = {"ic": cfg["icons"][kit["ic"]], "pal": kit["pal"], "tone": tone}
    if kit["dk"]:
        out["dk"] = 1
    if art and kit["mot"]:
        out["mot"] = kit["mot"]
    if art and kit["mono"]:
        out["mono"] = kit["mono"]
    if full and tone != "quiet" and kit["pt"]:
        fx = dict(kit["pt"])
        fx["snd"] = kit["snd"] or "soft"
        out["fx"] = fx
    return out


def health(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """For the Director's page: how many kits are ready, anything wrong in the files, and occasions that share a symbol."""
    by: Dict[str, List[str]] = {}
    for k, v in cfg["kits"].items():
        by.setdefault(v["ic"], []).append(v["name"])
    return {"count": len(cfg["kits"]), "problems": list(cfg.get("problems", []))[:8], "shared": [names for names in by.values() if len(names) > 1][:6]}
