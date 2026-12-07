# -*- coding: utf-8 -*-
"""Build a unified XMLTV EPG for arabic-all.m3u from public EPGShare guides.

- Matches playlist channels to EPG channels by normalized name (+ aliases).
- Keeps Arabic programme titles/descriptions when available, else English.
- Writes epg.xml and stamps tvg-id + url-tvg into arabic-all.m3u.
Runs daily in GitHub Actions after build_arabic.py.
"""
import gzip
import re
import urllib.request
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
SOURCES = [
    "https://epgshare01.online/epgshare01/epg_ripper_AE1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_SA2.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_ALJAZEERA1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_TR1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_CZ1.xml.gz",
]
M3U = "arabic-all.m3u"
OUT = "epg.xml"
EPG_URL = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/epg.xml"

# normalized playlist name -> EPG channel id (verified against the guides)
ALIASES = {
    "al jazeera": "AlJazeera.Arabic.net",
    "nat geo czech 1080": "National.Geographic.HD.cz",
    "nat geo wild": "National.Geographic.Wild.HD.Europe.cz",
    "national geographic abu dhabi": "Nat.Geo.Abu.Dhabi.HD.ae",
    "mbc action 1080": "MBC.Action.ae",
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
    return gzip.decompress(raw)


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
    for url in SOURCES:
        try:
            data = fetch_gz(url)
        except Exception:
            continue
        root = ET.fromstring(data)
        for prog in root.findall("programme"):
            if prog.get("channel") in used:
                pick_lang(prog, "title")
                pick_lang(prog, "desc")
                tv.append(prog)
                total_prog += 1
    print("programmes:", total_prog)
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
    open(M3U, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("wrote", OUT, "and stamped", M3U)


if __name__ == "__main__":
    main()
