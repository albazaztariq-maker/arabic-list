# -*- coding: utf-8 -*-
"""Build a unified XMLTV EPG for arabic-all.m3u from public EPGShare guides.

- Matches playlist channels to EPG channels by normalized name (+ aliases).
- Keeps Arabic programme titles/descriptions when available, else English.
- Writes epg.xml and stamps tvg-id + url-tvg into arabic-all.m3u.
Runs daily in GitHub Actions after build_arabic.py.
"""
import gzip
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
SOURCES = [
    "https://epgshare01.online/epgshare01/epg_ripper_AE1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_SA2.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_ALJAZEERA1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_CZ1.xml.gz",
    "https://epg.pw/xmltv/epg_DE.xml",
    "https://epgshare01.online/epgshare01/epg_ripper_BEIN1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_FR1.xml.gz",
]
FR_DOC_GUIDE = "https://free-epg.de/api/epg/fr.xml.gz"
FR_DOC_IDS = {"Animaux.fr", "UshuaiaTV.fr"}
M3U = "arabic-all.m3u"
OUT = "epg.xml"
EPG_URL = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/epg.xml"
LOGO_BASE = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/"

# normalized playlist name -> EPG channel id (verified against the guides)
ALIASES = {
    "animaux": "Animaux.fr", "ushuaia": "UshuaiaTV.fr",
    "mbc 1 egypt": "MBC.1.ae", "mbc drama united arab emirates": "MBC.Drama.ae",
    "mbc drama usa": "MBC.Drama.ae", "mbc masr usa": "MBC.Masr.HD.ae",
    "al ekhbariya": "Saudi.Al.Ekhbariya.HD.ae",
    "bein sports 1 france": "beIN.SPORTS.1.fr",
    "bein sports 2 france": "beIN.SPORTS.2.fr",
    "alkass one": "Alkass_1_AR.bein", "alkass two": "Alkass_2_AR.bein",
    "alkass three": "Alkass_3_AR.bein", "alkass four": "Alkass_4_AR.bein",
    "alkass five": "Alkass_5_AR.bein", "alkass six": "Alkass_6_AR.bein",
    "alkass seven": "Alkass_7_AR.bein", "alkass eight": "Alkass_8_AR.bein",
    "al jazeera": "AlJazeera.Arabic.net",
    "nat geo czech 1080": "National.Geographic.HD.cz",
    "nat geo wild": "76783",
    "national geographic abu dhabi": "Nat.Geo.Abu.Dhabi.HD.ae",
    "mbc action 1080": "MBC.Action.ae",
    "mbc 2 1080": "MBC.2.ae",
    "mbc 4": "MBC.4.ae",
    "mbc 3": "MBC.3.ae",
    "mbc bollywood": "MBC.Bollywood.ae",
    "mbc max": "MBC.Max.ae",
    "asharq documentary": "Asharq.Documentary.HD.ae",
}


def norm(s):
    s = s.lower()
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"\((\d{3,4}p|\d{3,4}i|4k|uhd|hd|sd)\)", " ", s)
    s = s.replace("national geographic", "nat geo")
    s = re.sub(r"\b(hd|sd|tv|channel)\b", " ", s)
    s = re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if s.startswith("al "):
        s = "al" + s[3:]
    return s


def keys(s):
    n = norm(s)
    return {n, n.replace(" ", "")}


def fetch_gz(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    raw = urllib.request.urlopen(req, timeout=120).read()
    try:
        return gzip.decompress(raw)
    except Exception:
        return raw


CACHE = "translations_cache.json"
AR_RE = re.compile(r"[\u0600-\u06FF]")
LETTER_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u0400-\u04FF]")
_state = {"google_dead": False, "memory_dead": False, "deadline": 0.0}


def _google(q):
    url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
        {"client": "gtx", "sl": "auto", "tl": "ar", "dt": "t", "q": q})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    return "".join(seg[0] for seg in d[0] if seg and seg[0])


def _mymemory(q):
    url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(
        {"q": q, "langpair": "en|ar"})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    t = (d.get("responseData") or {}).get("translatedText") or ""
    return t if t and "QUERY LENGTH LIMIT" not in t and "INVALID" not in t else ""


def _one(q):
    if not _state["google_dead"]:
        try:
            return _google(q)
        except Exception:
            _state["google_dead"] = True
            print("google translate unavailable, switching to mymemory")
    if not _state["memory_dead"]:
        try:
            return _mymemory(q)
        except Exception:
            _state["memory_dead"] = True
            print("mymemory unavailable")
    return ""


def translate_texts(texts):
    """Translate unique strings to Arabic; returns {src: ar}. Never raises."""
    out = {}
    _state["deadline"] = time.time() + 20 * 60
    todo = [t for t in texts if LETTER_RE.search(t) and not AR_RE.search(t)]
    print("to translate:", len(todo))
    # titles first (short): batch via google when alive
    short = [t for t in todo if len(t) <= 90]
    long_ = [t for t in todo if len(t) > 90]
    i = 0
    while i < len(short):
        if time.time() > _state["deadline"] or (_state["google_dead"] and _state["memory_dead"]):
            break
        batch = short[i:i + 40]
        done = False
        if not _state["google_dead"] and len(batch) > 1:
            try:
                res = _google("\n".join(batch))
                parts = res.split("\n")
                if len(parts) == len(batch):
                    for s, a in zip(batch, parts):
                        if a.strip():
                            out[s] = a.strip()
                    done = True
            except Exception:
                _state["google_dead"] = True
                print("google batch failed, switching to singles/mymemory")
        if not done:
            for s in batch:
                if time.time() > _state["deadline"]:
                    break
                a = _one(s)
                if a.strip():
                    out[s] = a.strip()
                time.sleep(0.15)
        i += 40
    for s in long_:
        if time.time() > _state["deadline"] or (_state["google_dead"] and _state["memory_dead"]):
            break
        a = _one(s[:900])
        if a.strip():
            out[s] = a.strip()
        time.sleep(0.15)
    print("translated this run:", len(out))
    return out


def pick_lang(prog, tag):
    els = prog.findall(tag)
    if len(els) <= 1:
        return
    ar = [e for e in els if (e.get("lang") or "").startswith("ar")]
    en = [e for e in els if (e.get("lang") or "").startswith("en")]
    plain = [e for e in els if not e.get("lang")]
    chosen = ar or en or plain or els[:1]
    for e in els:
        if e not in chosen:
            prog.remove(e)


def french_documentary_guide():
    """Read only the two requested channels; leave other EPG sources unchanged."""
    try:
        root = ET.fromstring(fetch_gz(FR_DOC_GUIDE))
    except (OSError, ET.ParseError):
        print("French documentary guide unavailable; retaining cached listings")
        try:
            root = ET.parse(OUT).getroot()
        except (OSError, ET.ParseError):
            return ET.Element("tv")
    filtered = ET.Element("tv")
    seen_channels = set()
    for el in root:
        if el.tag == "channel" and el.get("id") in FR_DOC_IDS and el.get("id") not in seen_channels:
            seen_channels.add(el.get("id"))
            filtered.append(el)
        if el.tag == "programme" and el.get("channel") in FR_DOC_IDS:
            filtered.append(el)
    return filtered


def main():
    # ---- playlist channels (in order) ----
    lines = open(M3U, encoding="utf-8").read().splitlines()
    entries = []  # (line_index, display_name)
    for i, ln in enumerate(lines):
        if ln.startswith("#EXTINF"):
            entries.append((i, ln.rsplit(",", 1)[-1].strip()))
    print("playlist channels:", len(entries))

    # ---- pass 1: channel inventories ----
    inv = {}       # match key -> channel id
    chan_els = {}  # channel id -> element (deep copy)
    icons = {}     # channel id -> logo url
    for url in SOURCES:
        try:
            data = fetch_gz(url)
        except Exception as e:
            print("source fail", url, e)
            continue
        root = ET.fromstring(data)
        n = 0
        for ch in root.findall("channel"):
            cid = ch.get("id")
            if not cid or cid in chan_els:
                continue
            chan_els[cid] = ch
            ic = ch.find("icon")
            if ic is not None and ic.get("src"):
                icons[cid] = ic.get("src")
            for dn in ch.findall("display-name"):
                if dn.text:
                    for k in keys(dn.text):
                        inv.setdefault(k, cid)
            n += 1
        print("inventory +", n, "from", url.rsplit("/", 1)[-1])

    fr_doc_guide = french_documentary_guide()
    for ch in fr_doc_guide.findall("channel"):
        chan_els[ch.get("id")] = ch

    # ---- match playlist -> epg ids ----
    matched = {}  # line_index -> channel id
    used = {}
    for i, name in entries:
        base = re.sub(r"^\d+\.\s*", "", name)
        explicit_id = re.search(r'\btvg-id="([^"]+)"', lines[i])
        cid = (explicit_id[1] if explicit_id and explicit_id[1] in FR_DOC_IDS
               and explicit_id[1] in chan_els else None)
        for k in (() if cid else keys(base)):
            if k in ALIASES and ALIASES[k] in chan_els:
                cid = ALIASES[k]
                break
        if not cid:
            for k in keys(base):
                if k in inv:
                    cid = inv[k]
                    break
        if cid:
            matched[i] = cid
            used[cid] = name
    print("matched:", len(matched), "of", len(entries))

    # ---- pass 2: programmes for matched channels ----
    tv = ET.Element("tv", {"generator-info-name": "arabic-list epg builder"})
    for cid, disp in used.items():
        ch = chan_els[cid]
        for dn in ch.findall("display-name"):
            dn.text = disp
        tv.append(ch)
    total_prog = 0
    fr_doc_covered = {p.get("channel") for p in fr_doc_guide.findall("programme")}
    for url in SOURCES:
        try:
            data = fetch_gz(url)
        except Exception:
            continue
        root = ET.fromstring(data)
        for prog in root.findall("programme"):
            if prog.get("channel") in used and prog.get("channel") not in fr_doc_covered:
                pick_lang(prog, "title")
                pick_lang(prog, "desc")
                tv.append(prog)
                total_prog += 1
    for prog in fr_doc_guide.findall("programme"):
        if prog.get("channel") in used:
            pick_lang(prog, "title")
            pick_lang(prog, "desc")
            tv.append(prog)
            total_prog += 1
    print("programmes:", total_prog)

    # ---- translate all programme text to Arabic (cached across runs) ----
    cache = {}
    if os.path.exists(CACHE):
        try:
            cache = json.load(open(CACHE, encoding="utf-8"))
        except Exception:
            cache = {}
    PRIO_CH = {"National.Geographic.HD.cz", "76783"}
    prio, titles, descs = [], [], []
    for prog in tv.findall("programme"):
        for tag in ("title", "desc"):
            for e in prog.findall(tag):
                if e.text and e.text.strip():
                    s = e.text.strip()
                    if prog.get("channel") in PRIO_CH:
                        prio.append(s)
                    elif tag == "title":
                        titles.append(s)
                    else:
                        descs.append(s)
    seen = set()
    todo = []
    for s in prio + titles + descs:
        if s not in cache and s not in seen:
            seen.add(s)
            todo.append(s)
    if todo:
        cache.update(translate_texts(todo))
        json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    applied = 0
    for prog in tv.findall("programme"):
        for tag in ("title", "desc"):
            for e in prog.findall(tag):
                if e.text and e.text.strip() in cache:
                    e.text = cache[e.text.strip()]
                    e.set("lang", "ar")
                    applied += 1
    print("arabic applied to elements:", applied, "| cache size:", len(cache))

    ET.ElementTree(tv).write(OUT, encoding="utf-8", xml_declaration=True)

    # ---- stamp the M3U ----
    if lines and lines[0].startswith("#EXTM3U"):
        lines[0] = f'#EXTM3U url-tvg="{EPG_URL}" x-tvg-url="{EPG_URL}"'
    for i, cid in matched.items():
        ln = lines[i]
        if "tvg-id=" not in ln:
            lines[i] = ln.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-id="{cid}"', 1)
            ln = lines[i]
        if "tvg-logo=" not in ln and icons.get(cid):
            lines[i] = ln.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-logo="{icons[cid]}"', 1)
    # ---- high-res logo overrides (self-hosted in this repo) ----
    try:
        lmap = {norm(k): v for k, v in json.load(open("logos_map.json", encoding="utf-8")).items()}
    except Exception:
        lmap = {}
    if lmap:
        n_logo = 0
        for i, name in entries:
            fn = lmap.get(norm(re.sub(r"^\d+\.\s*", "", name)))
            if fn:
                u = LOGO_BASE + fn
                ln = lines[i]
                if "tvg-logo=" in ln:
                    lines[i] = re.sub(r'tvg-logo="[^"]*"', 'tvg-logo="' + u + '"', ln, count=1)
                else:
                    lines[i] = ln.replace("#EXTINF:-1", '#EXTINF:-1 tvg-logo="' + u + '"', 1)
                n_logo += 1
        print("logo overrides applied:", n_logo)

    open(M3U, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("wrote", OUT, "and stamped", M3U)


if __name__ == "__main__":
    main()
