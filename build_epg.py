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
    # 2026-12-19 expansion: kids/food/lifestyle/music/i24 guides
    "https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_IT1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_PT1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_IL1.xml.gz",
    # OSN official schedule via iptv-org osn.com grabber (rebuilt 12h)
    "https://raw.githubusercontent.com/bknbauer/amwaj-epg/main/osn.com.xml",
    # beIN entertainment (Drama/Movies/Series/Gourmet) via bein.com grabber
    "https://raw.githubusercontent.com/bknbauer/amwaj-epg/main/bein.com.xml",
]
M3U = "arabic-all.m3u"
OUT = "epg.xml"
EPG_URL = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/epg.xml"
LOGO_BASE = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/"

# normalized playlist name -> EPG channel id (verified against the guides)
ALIASES = {
    "mbc 1 egypt": "MBC.1.ae", "mbc drama united arab emirates": "MBC.Drama.ae",
    "mbc drama usa": "MBC.Drama.ae", "mbc masr usa": "MBC.Masr.HD.ae",
    "alekhbariya": "Saudi.Al.Ekhbariya.HD.ae",
    "bein sports 1 france": "beIN.SPORTS.1.fr",
    "bein sports 2 france": "beIN.SPORTS.2.fr",
    "alkass one": "Alkass_1_AR.bein", "alkass two": "Alkass_2_AR.bein",
    "alkass three": "Alkass_3_AR.bein", "alkass four": "Alkass_4_AR.bein",
    "alkass five": "Alkass_5_AR.bein", "alkass six": "Alkass_6_AR.bein",
    "alkass seven": "Alkass_7_AR.bein", "alkass eight": "Alkass_8_AR.bein",
    # Alkass Nine/Ten + SHOOF/2/3 (checked 2026-12-19): no published
    # guide in EPGShare BEIN1/AE1, bein.com, epg.monster .qa.alkass or
    # alkass.net/tvguide (all publish Alkass 1-8 only). The 9/10 ids
    # below follow the BEIN1 pattern and only activate if that guide
    # starts publishing them; SHOOF has no known id pattern at all.
    "alkass nine": "Alkass_9_AR.bein", "alkass ten": "Alkass_10_AR.bein",
    "aljazeera": "AlJazeera.Arabic.net",
    "nat geo czech 1080": "National.Geographic.HD.cz",
    "nat geo wild": "76783",
    "nat geo abu dhabi": "Nat.Geo.Abu.Dhabi.HD.ae",
    "mbc action": "MBC.Action.ae",
    "mbc 2 1080": "MBC.2.ae",
    "mbc 4": "MBC.4.ae",
    "mbc 3": "MBC.3.ae",
    "mbc bollywood": "MBC.Bollywood.ae",
    "mbc max": "EN:.MBC.MAX.sa",
    "asharq documentary": "Asharq.Documentary.HD.ae",
    # documentary group (2026-12-19): regional feeds matched to the same
    # network's published guide; titles/descs machine-translated to Arabic
    "animal planet europe": "Animal.Planet.cz",
    "bbc earth middle east": "BBC.Earth.ENG.cz",
    "investigation discovery europe": "Discovery.Investigation.fr",
    "nat geo middle east": "National.Geographic.HD.cz",
    "nat geo wild middle east": "National.Geographic.Wild.cz",
    "viasat nature": "Viasat.Nature.cz",
    "animaux": "Animaux.fr",
    "ushuaia": "Ushuaia.TV.fr",
    # ---- 2026-12-19: full-guide expansion (verified ids, programmes > 0) ----
    # beIN Sports Arabic guides (BEIN1) + Turkish feeds (TR1)
    "bein sports 1": "beIN_SPORTS1_DIGITAL_Mono_AR.bein",
    "bein sports 2": "beIN_SPORTS2_DIGITAL_Mono_AR.bein",
    "bein sports 3": "beIN_SPORTS3_DIGITAL_Mono_AR.bein",
    "bein sports 4": "beIN_SPORTS4_DIGITAL_Mono_AR.bein",
    "bein sports 5": "beIN_SPORTS5_DIGITAL_Mono_AR.bein",
    "bein sports 6": "beIN_SPORTS6_DIGITAL_Mono-d-1_AR.bein",
    "bein sports 7": "beIN_SPORTS7_DIGITAL_Mono_AR.bein",
    "bein sports 8": "logos-_beINSPORTS8_AR.bein",
    "bein sports 9": "logos-_beINSPORTS9_AR.bein",
    "bein sports english 1": "beIN_SPORTS1_ENGLISH_Digital_Mono_AR.bein",
    "bein sports xtra 1": "beIN_SPORTS_XTRA1_Digital_Mono_AR.bein",
    "bein sports xtra 2": "beIN_SPORTS_XTRA2_Digital_Mono_AR.bein",
    "bein sports xtra 3": "logos-_beINSPORTSXTRA3_AR.bein",
    "bein sports xtra 4": "beIN_SPORTS_XTRA_04_bein.com_AR.bein",
    "bein sports xtra 5": "beIN_SPORTS_XTRA_05_bein.com_AR.bein",
    "bein sports xtra 6": "beIN_SPORTS_XTRA_06_bein.com_AR.bein",
    "bein sports xtra 7": "beIN_SPORTS_XTRA_07_bein.com_AR.bein",
    "bein sports xtra 8": "beIN_SPORTS_XTRA_08_Bein.com_AR.bein",
    "bein sports xtra 9": "beIN_SPORTS_XTRA_Digital_09_Bein.com_AR.bein",
    "bein 4k": "4k_DIGITAL_Mono_AR.bein",
    "bein sports 1 turk": "Beinsports.tr",
    "bein sports 2 turk": "Beinsports.2.tr",
    "bein sports 3 turk": "Beinsports.3.tr",
    # Gulf / Arab national channels (AE1)
    "ktv sport": "Kuwait.Sport.HD.ae",
    "ktv sport plus": "Kuwait.TV.Sport.Plus.HD.ae",
    "ktv news": "Kuwait.Al.Akhbar.ae",
    "ktv 1": "Kuwait.TV.1.HD.ae",
    "oman sports": "Oman.TV.Sport.HD.ae",
    "oman mubashir": "Oman.TV.Mubasher.HD.ae",
    "oman cultural": "Oman.TV.Culture.HD.ae",
    "qatar television": "Qatar.TV.HD.ae",
    "qatar television 2": "Qatar.2.HD.ae",
    "abu dhabi sports 1": "en:.Abu.Dhabi.Sports.1.ae",
    "abu dhabi sports 2": "en:.Abu.Dhabi.Sports.2.ae",
    "noor dubai": "Noor.DubaiTV.ae",
    "alsaudiya": "Saudi.HD.ae",
    "alsaudiya alaan": "Saudia.Alaan.TV.ae",
    "thikrayat": "Saudi.Thikrayat.ae",
    "palestine satellite": "Palestine.HD.ae",
    "palestine mubasher": "Palestine.Live.HD.ae",
    "palestine al yawm": "Palestine.Today.ae",
    "cbc egypt": "CBC.ae",
    "lbc international": "en:.LBC.Sat.ae",
    "one lebanon": "One.TV.ae",
    "alkarma middle east": "Alkarma.TV.Middle.East.1.ae",
    "rotana tarab jordan city view": "Rotana.Tarab.Jordan.ae",
    "dw arabic": "DW.Arabia.HD.ae",
    "trt arabi": "TRT.Arabiya.ae",
    "aljazeera mubasher": "Al.Jazeera.Mobasher.HD.ae",
    "aljazeera mubasher 24": "Al.Jazeera.Mobasher.2.HD.ae",
    "aljazeera mubasher broadcast 2": "Al.Jazeera.Mobasher.2.HD.ae",
    "i24news arabic": "i24NEWS.ARABIC.il",
    "medi1tv arabic": "Medi1TV.fr",
    "medi1tv maghreb": "Medi1TV.fr",
    "iqraa arabic": "Iqraa.TV.fr",
    "iqraa africa europe": "Iqraa.International.fr",
    "takbeer": "Takbeer.TV.uk",
    # kids / food / lifestyle / movies: same-network published guides
    # (regional schedule may differ from the MENA feed; text translated)
    "cartoon network mena": "Cartoon.Net.HD.uk",
    "cartoon network arabic": "Cartoon.Net.HD.uk",
    "cartoonito mena": "Cartoonito.uk",
    "nick jr arabia": "Nick.Jr..HD.uk",
    "nickelodeon arabia": "NickelodeonHD.uk",
    "nicktoons arabia": "Nicktoons.uk",
    "babytv mena": "BabyTV.uk",
    "food network emea": "Food.Network.uk",
    "hgtv arabia": "HGTV.it",
    "tlc arabia": "TLC.HD.uk",
    "travel emea": "Travel.Channel.HD.pt",
    "mcm top france": "MCM.Top.pt",
    "star movies middle east": "Star.Movies.HD.pt",
    "tcm cinema": "TCM.Anglais.fr",
    "tcm middle east": "TCM.Anglais.fr",
    # OSN group (2026-12-19, osn.com guide; Series Prime feed is the
    # OSN Crime stream, Family currently publishes 0 programmes)
    "osn mezze": "OSNMezze.ae@SD",
    "osn movies action": "OSNMoviesAction.ae@SD",
    "osn movies hollywood": "OSNMoviesHollywood.ae@SD",
    "osn series prime": "OSNtvCrime.ae@SD",
    "osn showcase": "OSNShowcase.ae@SD",
    "osn showcase classics": "OSNtvShowcaseClassicsEn.sa",
    "osn yahala": "OSNYahala.ae@SD",
    "osn yahala bil arabi": "OSNYahalaBilArabi.ae@SD",
    "osn family": "OSNtvMoviesFamily.ae@SD",
    # beIN entertainment group (2026-12-19, bein.com guide)
    "bein drama 1": "beINDrama.qa@SD",
    "bein gourmet": "beINGourmet.qa@SD",
    "bein movies 1 premiere": "beINMovies1Premiere.qa@SD",
    "bein movies 2 action": "beINMovies2Action.qa@SD",
    "bein movies 3 drama": "beINMovies3Drama.qa@SD",
    "bein movies 4 family": "beINMovies4Family.qa@SD",
    "bein series 1": "beINSeries1.qa@SD",
    "bein series 2": "beINSeries2.qa@SD",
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


def translate_texts(texts, checkpoint=None):
    """Translate unique strings to Arabic; returns {src: ar}. Never raises.

    checkpoint: optional dict merged+saved periodically so a rate-limit
    stop never loses work already done this run.
    """
    out = {}

    def save():
        if checkpoint is not None and out:
            checkpoint.update(out)
            try:
                json.dump(checkpoint, open(CACHE, "w", encoding="utf-8"),
                          ensure_ascii=False)
            except Exception:
                pass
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
        if i % 400 == 0:
            save()
    save()
    for s in long_:
        if time.time() > _state["deadline"] or (_state["google_dead"] and _state["memory_dead"]):
            break
        a = _one(s[:900])
        if a.strip():
            out[s] = a.strip()
        time.sleep(0.15)
    save()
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


def parse_xmltv_time(v):
    """XMLTV 'YYYYMMDDHHMMSS +ZZZZ' -> epoch seconds, or None."""
    if not v:
        return None
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", v.strip())
    if not m:
        return None
    import calendar
    try:
        t = time.strptime(m.group(1), "%Y%m%d%H%M%S")
    except Exception:
        return None
    epoch = calendar.timegm(t)
    if m.group(2):
        sign = 1 if m.group(2)[0] == "+" else -1
        epoch -= sign * (int(m.group(2)[1:3]) * 3600 + int(m.group(2)[3:5]) * 60)
    return epoch


DOCUMENTARY_IDS = {"Animaux.fr", "Ushuaia.TV.fr"}
DOC_AR = re.compile(r"[\u0621-\u064a]")
DOC_LATIN = re.compile(r"[A-Za-zÀ-ÿ]")


def doc_arabic(text):
    arabic = len(DOC_AR.findall(text))
    return arabic >= 2 and arabic * 2 >= len(DOC_LATIN.findall(text))


def translate_documentary_guide(programmes, nownext_ids, cache):
    """Translate the two pinned guides first. Preserve source text on failure."""
    selected = sorted(
        (p for p in programmes if p.get("channel") in DOCUMENTARY_IDS),
        key=lambda p: (id(p) not in nownext_ids, parse_xmltv_time(p.get("start")) or 0),
    )
    fields = {}
    for prog in selected:
        for tag in ("title", "desc"):
            for el in prog.findall(tag):
                source = (el.text or "").strip()
                if not source or doc_arabic(source):
                    continue
                cached = cache.get(source, "")
                if isinstance(cached, str) and doc_arabic(cached):
                    el.text, el.attrib["lang"] = cached, "ar"
                    continue
                clean = " ".join(source.split())
                if LETTER_RE.search(clean) and len(clean.encode("utf-8")) <= 3500:
                    fields.setdefault(clean, []).append((source, el))
    pending = list(fields)
    deadline = time.monotonic() + 90

    def batch_translate(items):
        if time.monotonic() >= deadline:
            return {}
        try:
            translated = _google("\n".join(items)).splitlines()
        except Exception as error:
            print("French documentary translation unavailable:", type(error).__name__)
            return None
        if len(translated) == len(items):
            return {a: b.strip() for a, b in zip(items, translated) if doc_arabic(b)}
        if len(items) < 2:
            return {}
        mid = len(items) // 2
        left = batch_translate(items[:mid])
        if left is None:
            return None
        right = batch_translate(items[mid:])
        return left | (right or {})

    while pending and time.monotonic() < deadline:
        group = [pending.pop(0)]
        width = len(group[0].encode("utf-8"))
        while pending and len(group) < 10 and width + len(pending[0].encode("utf-8")) <= 1850:
            candidate = pending.pop(0)
            group.append(candidate)
            width += len(candidate.encode("utf-8"))
        result = batch_translate(group)
        if result is None:
            break
        for cleaned, translated in result.items():
            for key, field in fields[cleaned]:
                cache[key] = translated
                field.text, field.attrib["lang"] = translated, "ar"
    count = len(selected)
    for tag in ("title", "desc"):
        values = [(el.text or "").strip() for p in selected for el in p.findall(tag) if (el.text or "").strip()]
        print("French documentary guide:", count, "programmes;", tag,
              sum(doc_arabic(t) for t in values), "Arabic of", len(values), "provided")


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

    try:
        last_doc_guide = ET.parse(OUT).getroot()
    except (OSError, ET.ParseError):
        last_doc_guide = ET.Element("tv")
    for ch in last_doc_guide.findall("channel"):
        if ch.get("id") in DOCUMENTARY_IDS:
            chan_els.setdefault(ch.get("id"), ch)

    # ---- match playlist -> epg ids ----
    matched = {}  # line_index -> channel id
    used = {}
    for i, name in entries:
        base = re.sub(r"^\d+\.\s*", "", name)
        cid = None
        for k in keys(base):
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
    seen_prog = set()
    win_lo = time.time() - 12 * 3600
    win_hi = time.time() + 8 * 86400
    for url in SOURCES:
        try:
            data = fetch_gz(url)
        except Exception:
            continue
        root = ET.fromstring(data)
        for prog in root.findall("programme"):
            if prog.get("channel") in used:
                st = parse_xmltv_time(prog.get("start"))
                if st is not None and not (win_lo <= st <= win_hi):
                    continue
                t = prog.find("title")
                key = (prog.get("channel"), prog.get("start"),
                       (t.text or "").strip() if t is not None else "")
                if key in seen_prog:
                    continue
                seen_prog.add(key)
                pick_lang(prog, "title")
                pick_lang(prog, "desc")
                tv.append(prog)
                total_prog += 1
    existing_doc_slots = {(p.get("channel"), parse_xmltv_time(p.get("start")))
                          for p in tv.findall("programme") if p.get("channel") in DOCUMENTARY_IDS}
    doc_tail = {cid: max((parse_xmltv_time(p.get("stop")) or 0 for p in tv.findall("programme")
                         if p.get("channel") == cid), default=0)
                for cid in DOCUMENTARY_IDS}
    for prog in last_doc_guide.findall("programme"):
        cid = prog.get("channel")
        if cid not in DOCUMENTARY_IDS or cid not in used:
            continue
        start = parse_xmltv_time(prog.get("start"))
        stop = parse_xmltv_time(prog.get("stop"))
        if (start is None or stop is None or stop <= time.time() or start > win_hi
                or (cid, start) in existing_doc_slots or (doc_tail[cid] and start < doc_tail[cid])):
            continue
        tv.append(prog)
        existing_doc_slots.add((cid, start))
        total_prog += 1
    print("programmes:", total_prog)

    # ---- translate all programme text to Arabic (cached across runs) ----
    cache = {}
    if os.path.exists(CACHE):
        try:
            cache = json.load(open(CACHE, encoding="utf-8"))
        except Exception:
            cache = {}
    PRIO_CH = {"National.Geographic.HD.cz", "76783",
               # documentary group first so their guide is Arabic even if
               # translation of the rest runs out of time
               "Animaux.fr", "Ushuaia.TV.fr", "UshuaiaTV.fr",
               "Animal.Planet.cz", "BBC.Earth.ENG.cz",
               "Discovery.Investigation.fr", "National.Geographic.Wild.cz",
               "Viasat.Nature.cz", "Asharq.Documentary.HD.ae",
               "Asharq.Discovery.HD.ae", "Nat.Geo.Abu.Dhabi.HD.ae"}
    # Priority: now/next programme of EVERY channel first (title+desc),
    # then documentary channels, then all titles by start time, then
    # descriptions by start time. So even when translation quota runs
    # out, the current/next information viewers see is Arabic first,
    # and each daily run keeps translating further into the future.
    now = time.time()
    by_chan = {}
    for prog in tv.findall("programme"):
        by_chan.setdefault(prog.get("channel"), []).append(prog)
    nownext_ids = set()
    for progs in by_chan.values():
        progs.sort(key=lambda p: parse_xmltv_time(p.get("start")) or 0)
        for idx, prog in enumerate(progs):
            st = parse_xmltv_time(prog.get("start")) or 0
            sp = parse_xmltv_time(prog.get("stop")) or st
            if st <= now < sp:  # on air now; next is idx+1
                nownext_ids.add(id(prog))
                if idx + 1 < len(progs):
                    nownext_ids.add(id(progs[idx + 1]))
                break
        else:
            future = [p for p in progs
                      if (parse_xmltv_time(p.get("start")) or 0) > now]
            for prog in future[:2]:
                nownext_ids.add(id(prog))
    translate_documentary_guide(tv.findall("programme"), nownext_ids, cache)
    nn, prio, titles, descs = [], [], [], []
    for prog in sorted(tv.findall("programme"),
                       key=lambda p: parse_xmltv_time(p.get("start")) or 0):
        if prog.get("channel") in DOCUMENTARY_IDS:
            continue
        for tag in ("title", "desc"):
            for e in prog.findall(tag):
                if e.text and e.text.strip():
                    s = e.text.strip()
                    if id(prog) in nownext_ids:
                        nn.append(s)
                    elif prog.get("channel") in PRIO_CH:
                        prio.append(s)
                    elif tag == "title":
                        titles.append(s)
                    else:
                        descs.append(s)
    seen = set()
    todo = []
    for s in nn + prio + titles + descs:
        if s not in cache and s not in seen:
            seen.add(s)
            todo.append(s)
    if todo:
        cache.update(translate_texts(todo, checkpoint=cache))
        json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    # Save the targeted guide translations even when there is no other work.
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False)
    applied = 0
    for prog in tv.findall("programme"):
        if prog.get("channel") in DOCUMENTARY_IDS:
            continue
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
        if "tvg-id=" in ln:
            # keep playlist id in sync if a guide source renames its id
            lines[i] = re.sub(r'tvg-id="[^"]*"', f'tvg-id="{cid}"', ln, count=1)
            ln = lines[i]
        else:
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
