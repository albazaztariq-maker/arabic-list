import re, subprocess, urllib.request
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor
from playlist_identity import unique_additions

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
OUT = "arabic-all.m3u"
SOURCES = {
    "ara": "https://iptv-org.github.io/iptv/languages/ara.m3u",
    "iq": "https://iptv-org.github.io/iptv/countries/iq.m3u",
    "ae": "https://iptv-org.github.io/iptv/countries/ae.m3u",
    "freetv": "https://raw.githubusercontent.com/Free-TV/IPTV/master/playlist.m3u8",
    "full": "https://iptv-org.github.io/iptv/index.country.m3u",
}
# Arabic-interest picks taken from the big/world lists
PICK = re.compile(r"abu dhabi|dubai|sharqiya|rotana|\bosn\b|star action|nat geo|national geographic", re.I)
# Always include (fail from GitHub servers, Gulf-geo) - judged on the user's TV
PINNED = ["abu dhabi tv","abu dhabi sports 1","abu dhabi sports 2","dubai tv","dubai one",
          "dubai sports 1","dubai sports 2","dubai sports 3","dubai racing 1","dubai racing 2",
          "dubai racing 3","dubai zaman","sama dubai","noor dubai",
          "al-sharqiya news","al-sharqiya","al sharqiya",
          "rotana cinema egypt","rotana comedy","rotana drama","rotana khalijia",
          "rotana cinema egypt","rotana comedy","rotana drama","rotana khalijia", "national geographic abu dhabi"]
SPECIAL = re.compile(r"rotana|\bosn\b|star action|nrt|bbc earth|nat geo|national geographic|animal planet|travel channel|food network|hgtv|\btlc\b|cartoon network|\btcm\b|sudan|tayba|mcm top|cinema 1", re.I)  # kept from 540p up / unmeasured

_country_by_url = {}
_country_by_name = {}
_cat_by_url = {}
_cat_by_name = {}

# Kurdish sports from inside Kurdistan (streams published on MYTVO) - pinned in his order, event-based
EXTRA_PINS = [
 ("1. NRT Sport", "https://andam.uk/ytlive/nrtsport/index.m3u8", ""),
 ("2. AVA Sport", "https://odd-hall-14dd.mytvo1.workers.dev/live/ch2.m3u8", "https://mytvo.com/"),
 ("3. Gewher Sport", "https://cdn.karwan.tv/gewher-sport/index.m3u8", ""),
 ("4. Biner Zaxo Sport", "https://183.giatvcdn.com/ssh101/ssh101/binertvzaxo/playlist.m3u8", ""),
 ("5. Dasinya Sport", "https://lbgo.bozztv.com/ssh101/live/MyTvo/playlist.m3u8", ""),
]
EXTRA_NAMES = {"nrt sport", "ava sport", "gewher sport", "biner zaxo sport", "dasinya sport"}

# Foreign Nat Geo Wild (Czech Antik feed, segment-verified) - pinned at his request for AiSubs translation
EXTRA_UA = [
 ("Nat Geo Wild (Czech)", "http://88.212.15.50/live/test_ngw/playlist.m3u8", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
]

def fetch_text(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")

def parse(text):
    lines = text.splitlines(); out = []; i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("#EXTINF"):
            name = ln.rsplit(",", 1)[-1].strip()
            ua = ref = None
            m = re.search(r'http-user-agent="([^"]+)"', ln)
            if m: ua = m.group(1)
            m = re.search(r'http-referrer="([^"]+)"', ln)
            if m: ref = m.group(1)
            m = re.search(r'tvg-logo="([^"]+)"', ln)
            logo = m.group(1) if m else None
            gm = re.search(r'group-title="([^"]*)"', ln)
            group = gm.group(1) if gm else ""
            i += 1; url = None
            while i < len(lines):
                l2 = lines[i]
                if l2.startswith("#EXTVLCOPT"):
                    m = re.search(r'http-user-agent=(.+)$', l2)
                    if m: ua = m.group(1).strip()
                    m = re.search(r'http-referrer=(.+)$', l2)
                    if m: ref = m.group(1).strip()
                    i += 1
                elif l2.strip() == "" or l2.startswith("#"): i += 1
                else: url = l2.strip(); i += 1; break
            if url: out.append({"name": name, "url": url, "ua": ua, "ref": ref, "logo": logo, "group": group})
        else: i += 1
    return out

def clean(n):
    n = re.sub(r'\s*\[[^\]]*\]\s*', '', n)
    n = re.sub(r'\s*\((\d{3,4}p|4K|UHD|HD|SD)\)\s*$', '', n, flags=re.I)
    n = re.sub(r'\s*[ⓈⒼ]\s*$', '', n)
    return re.sub(r'\s+', ' ', n).strip()

def is_radio(n):
    nl = n.lower()
    return ("radio" in nl) or bool(re.search(r'\bfm\b', nl)) or nl.startswith("mfm")

def fetch(url, ua=None, ref=None, timeout=9, rng=None, read=131072):
    h = {"User-Agent": ua or UA}
    if ref: h["Referer"] = ref
    if rng: h["Range"] = rng
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read(read)

def seg_probe(seg_url, ua, ref):
    try:
        req = urllib.request.Request(seg_url, headers={"User-Agent": ua or UA, "Range": "bytes=0-400000"})
        data = urllib.request.urlopen(req, timeout=12).read()
        open("/tmp/seg.ts", "wb").write(data)
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "csv=p=0", "/tmp/seg.ts"],
                           capture_output=True, text=True, timeout=20)
        m = re.search(r'(\d{3,5}),(\d{3,5})', r.stdout)
        if m:
            w, h = int(m.group(1)), int(m.group(2))
            return h if w >= h else w
    except Exception:
        pass
    return 0

def test(ch):
    url, ua, ref = ch["url"], ch.get("ua"), ch.get("ref")
    try:
        s, body = fetch(url, ua, ref)
        t = body.decode("utf-8", "ignore")
        if "#EXTM3U" not in t: return (ch, 0, False)
        ress = re.findall(r'RESOLUTION=(\d+)x(\d+)', t)
        p = 0
        if ress:
            w, h = max(((int(a), int(b)) for a, b in ress), key=lambda x: x[0] * x[1])
            p = h if w >= h else w
        items = [l.strip() for l in t.splitlines() if l.strip() and not l.startswith("#")]
        if not items: return (ch, p, False)
        if "#EXT-X-STREAM-INF" in t:
            vurl = urljoin(url, items[0]); s2, b2 = fetch(vurl, ua, ref)
            t2 = b2.decode("utf-8", "ignore")
            if "#EXTM3U" not in t2: return (ch, p, False)
            segs = [l.strip() for l in t2.splitlines() if l.strip() and not l.startswith("#")]
            if not segs: return (ch, p, False)
            seg = urljoin(vurl, segs[0])
        else:
            seg = urljoin(url, items[0])
        s, _ = fetch(seg, ua, ref, rng="bytes=0-2047")
        if s not in (200, 206): return (ch, p, False)
        if not p: p = seg_probe(seg, ua, ref)
        return (ch, p, True)
    except Exception:
        return (ch, 0, False)

# ---- Country | category grouping (2026-12-17, Hussein's request) ----
# Country is the main group name, programme type inside it, famous-playlist style.
COUNTRY_AR = {
 "iraq":"العراق","saudi arabia":"السعودية","egypt":"مصر","united arab emirates":"الإمارات",
 "qatar":"قطر","kuwait":"الكويت","jordan":"الأردن","lebanon":"لبنان","syria":"سوريا",
 "palestine":"فلسطين","yemen":"اليمن","oman":"عُمان","bahrain":"البحرين","algeria":"الجزائر",
 "morocco":"المغرب","tunisia":"تونس","libya":"ليبيا","sudan":"السودان","south sudan":"جنوب السودان",
 "mauritania":"موريتانيا","czechia":"التشيك","czech republic":"التشيك","france":"فرنسا",
 "united kingdom":"بريطانيا","united states":"أمريكا","germany":"ألمانيا","turkey":"تركيا",
 "iran":"إيران","israel":"فلسطين","cyprus":"قبرص","greece":"اليونان","sweden":"السويد",
 "australia":"أستراليا","philippines":"الفلبين","international":"دولي","belgium":"بلجيكا",
 "brazil":"البرازيل","monaco":"موناكو","portugal":"البرتغال","switzerland":"سويسرا",
 "canada":"كندا","turkiye":"تركيا","afghanistan":"أفغانستان","western sahara":"الصحراء الغربية","india":"الهند","pakistan":"باكستان","spain":"إسبانيا","italy":"إيطاليا",
 "netherlands":"هولندا","russia":"روسيا","china":"الصين","japan":"اليابان","south korea":"كوريا الجنوبية",
}
COUNTRY_RANK = ["العراق","السعودية","مصر","الإمارات","قطر","الكويت","الأردن","لبنان","سوريا","فلسطين",
 "اليمن","عُمان","البحرين","الجزائر","المغرب","تونس","ليبيا","السودان","جنوب السودان","موريتانيا",
 "التشيك","فرنسا","بريطانيا","أمريكا"]
CAT_RANK = ["رياضة","أفلام","مسلسلات ودراما","وثائقيات واكتشاف","أطفال","أخبار","موسيقى وطرب",
 "طبخ ومنزل","سفر وسياحة","دينية","ثقافة وتعليم","ترفيه","عامة"]
CAT_INDEX_AR = {"sports":"رياضة","movies":"أفلام","series":"مسلسلات ودراما","documentary":"وثائقيات واكتشاف",
 "science":"وثائقيات واكتشاف","outdoor":"وثائقيات واكتشاف","kids":"أطفال","animation":"أطفال",
 "news":"أخبار","business":"أخبار","weather":"أخبار","music":"موسيقى وطرب","cooking":"طبخ ومنزل",
 "lifestyle":"طبخ ومنزل","travel":"سفر وسياحة","religious":"دينية","culture":"ثقافة وتعليم",
 "education":"ثقافة وتعليم","entertainment":"ترفيه","comedy":"ترفيه","family":"ترفيه",
 "classic":"أفلام","general":"عامة","undefined":"عامة","public":"عامة","legislative":"عامة",
 "shop":"عامة","relax":"موسيقى وطرب","auto":"رياضة"}
def _load_lookups():
    try:
        for e in parse(fetch_text("https://iptv-org.github.io/iptv/index.category.m3u")):
            _cat_by_url[e["url"]] = e.get("group", "")
            _cat_by_name.setdefault(clean(e["name"]).lower(), e.get("group", ""))
    except Exception as ex:
        print("category index fail", ex)

def _country_of(nm, url):
    n = nm.lower()
    # brand / feed overrides first (index marks many of these International)
    if "bein sports 1 france" in n: return "فرنسا"
    if re.search(r"\bbein\b|alkass|al jazeera|jeem|baraem", n): return "قطر"
    if "mbc iraq" in n or "sharqiya" in n: return "العراق"
    if re.search(r"mbc masr|mbc 1 egypt", n): return "مصر"
    if "mbc drama uae" in n or "united arab emirates" in n: return "الإمارات"
    if "mbc 5" in n: return "المغرب"
    if "mbc persia" in n: return "إيران"
    if re.search(r"\bmbc\b|rotana|asharq|al arabiya|al hadath|aflam|bab al hara|maraya|thikrayat|fairuz|majid al mohandis|rabeh saqer|tarab", n): return "السعودية"
    if re.search(r"\bosn\b|dubai|abu dhabi|sharjah|fann|fatafeat|cinema [12]\b|al yawm|sky news arabia", n): return "الإمارات"
    if "nat geo czech" in n or "nat geo wild" in n and "middle east" not in n: return "التشيك"
    if "national geographic abu dhabi" in n: return "الإمارات"
    if re.search(r"bbc earth|animal planet|travel channel|food network|hgtv|\btlc\b|\btcm\b|cartoon network|star movies|investigation discovery|national geographic middle east|nat geo wild middle east|mcm top", n): return "دولي"
    if "filipino" in n: return "الفلبين"
    if "sudan" in n or "tayba" in n: return "السودان"
    raw = _country_by_url.get(url) or _country_by_name.get(clean(nm).lower()) or ""
    return COUNTRY_AR.get(raw.strip().lower(), raw.strip() or "دولي")

def _category_of(nm, url):
    n = nm.lower()
    if re.search(r"sport|alkass|racing|bein sports", n): return "رياضة"
    if re.search(r"nat geo|national geographic|bbc earth|animal planet|discovery|documentary|viasat nature", n): return "وثائقيات واكتشاف"
    if re.search(r"travel channel", n): return "سفر وسياحة"
    if re.search(r"food network|fatafeat|hgtv|\btlc\b|cooking", n): return "طبخ ومنزل"
    if re.search(r"cartoon|kids|mbc 3|jeem|baraem|baby|nick|spacetoon|4kids", n): return "أطفال"
    if re.search(r"cinema|movies|aflam|\bfilm\b|\btcm\b|mbc 2|mbc max|bollywood|star movies|rotana\+", n): return "أفلام"
    if re.search(r"drama|series|bab al hara|maraya|thikrayat|showcase|yahala|mbc 4", n): return "مسلسلات ودراما"
    if re.search(r"news|al jazeera|al arabiya|al hadath|sky news|asharq news|ekhbariya", n): return "أخبار"
    if re.search(r"music|tarab|fairuz|majid|rabeh|rotana clip|mcm|\bfann\b|mezze", n): return "موسيقى وطرب"
    if re.search(r"quran|islam|tayba", n): return "دينية"
    if re.search(r"gourmet", n): return "طبخ ومنزل"
    raw = _cat_by_url.get(url) or _cat_by_name.get(clean(nm).lower()) or ""
    return CAT_INDEX_AR.get(raw.strip().lower(), "عامة")

def _base(nm):
    return re.sub(r"\s*\(\d{3,4}p\)\s*$", "", nm).strip().lower()

GROUP_RANK = ['beIN Sports', 'Alkass', 'رياضة', 'MBC', 'شاهد', 'OSN', 'Rotana', 'beIN', 'أفلام', 'مسلسلات ودراما', 'وثائقيات واكتشاف', 'أطفال', 'أخبار', 'الجزيرة', 'الشرق', 'موسيقى وطرب', 'طبخ ومنزل', 'سفر وسياحة', 'ترفيه', 'ثقافة وتعليم', 'دينية', 'عامة', 'رياضية كردية', 'قنوات للتجربة على التلفزيون']
def classify_group(nm, url):
    # Network/content grouping (Hussein's clarification 2026-12-17):
    # each network is its own top-level group; the rest by programme type.
    n = nm.lower()
    if re.search(r"bein sports", n): return "beIN Sports"
    if re.search(r"\bbein\b", n): return "beIN"
    if "alkass" in n: return "Alkass"
    if re.search(r"\bmbc\b|mbc\+", n): return "MBC"
    if re.search(r"\bosn\b", n): return "OSN"
    if "rotana" in n: return "Rotana"
    if _base(nm) in {"asharq news", "asharq discovery", "asharq documentary"}: return "الشرق"
    if "al jazeera" in n: return "الجزيرة"
    if "abu dhabi" in n: return "أبوظبي"
    if re.search(r"dubai|sama dubai|noor dubai", n): return "دبي"
    if "shahid.net" in url or "edgenextcdn.net" in url: return "شاهد"
    return _category_of(nm, url)

def group_sort_key(nm, url, p=0):
    g = classify_group(nm, url)
    gr = GROUP_RANK.index(g) if g in GROUP_RANK else (25 if g == "beIN" else 50)
    # Hussein 2026-12-17: beIN Sports ordered by channel number (1,2,3,...), variants after
    if g == "beIN Sports":
        m = re.match(r"bein sports (\d+)(.*)", _base(nm))
        if m: return (gr, g, 0, int(m.group(1)), 0 if not m.group(2).strip(" hd") else 1, -p, nm.lower())
        return (gr, g, 1, 99, 0, -p, nm.lower())
    return (gr, g, 0, 0, 0, -p, nm.lower())

_load_lookups()

pool = {}
for key, url in SOURCES.items():
    try: entries = parse(fetch_text(url))
    except Exception as e:
        print("source fail", key, e); continue
    for e in entries:
        if key == "full":
            _country_by_url[e["url"]] = e.get("group", "")
            _country_by_name.setdefault(clean(e["name"]).lower(), e.get("group", ""))
        if key in ("freetv", "full") and not PICK.search(e["name"]) and "omxx" not in e["url"]:
            continue
        k = clean(e["name"]).lower()
        if k not in pool: pool[k] = e
print("pool:", len(pool))

pinned = []
pinned_urls = set()
for k, e in pool.items():
    if k in PINNED and e["url"] not in pinned_urls:
        pinned.append(e); pinned_urls.add(e["url"])
print("pinned:", len(pinned))

cands = []
for k, e in pool.items():
    if e["url"] in pinned_urls: continue
    if "mexico" in e["name"].lower():
        continue  # National Geographic Mexico excluded forever (his request)
    if re.search(r'nat ?geo|national geographic', e["name"], re.I) and clean(e["name"]).lower() != "nat geo" \
            and not ("omxx" in e["url"] and "middle east" in e["name"].lower()):
        continue  # foreign NatGeo feeds do not belong; omxx Middle East feeds do (2026-12-17)
    if is_radio(e["name"]): continue
    if clean(e["name"]).lower() == "osn": continue  # OSN removed at his request 2026-12-08
    if "[geo-blocked]" in e["name"].lower(): continue
    cands.append(e)
# Sky News Arabia: keep only the main variant
sky = [e for e in cands if clean(e["name"]).lower().startswith("sky news arabia")]
if sky:
    main_sky = [e for e in sky if clean(e["name"]).lower() == "sky news arabia"]
    drop = [e for e in sky if e not in main_sky] if main_sky else sky[1:]
    cands = [e for e in cands if e not in drop]
print("candidates:", len(cands))

results = []
with ThreadPoolExecutor(max_workers=15) as ex:
    results = list(ex.map(test, cands))
kept = {}
for ch, p, ok in results:
    if not ok: continue
    nm = clean(ch["name"])
    if nm.lower() == "nat geo": nm = "Nat Geo Czech HD 1080"  # his naming: Czech feed, name carries the measured resolution
    if p >= 700 or (SPECIAL.search(nm) and p >= 500) or (SPECIAL.search(nm) and p == 0):
        k = nm.lower()
        if k not in kept or p > kept[k][1]:
            kept[k] = (nm, ch["url"], p, ch.get("logo") or "")
kept = [r for r in kept.values() if r[0].lower() not in EXTRA_NAMES]
print("kept tested:", len(kept))

kept.sort(key=lambda r: group_sort_key(r[0], r[1], r[2]))
WILD = ("Nat Geo Wild HD", "http://88.212.15.50/live/test_ngw/playlist.m3u8", 0, "")
for _i, _r in enumerate(kept):
    if _r[0] == "Nat Geo Czech HD 1080":
        kept.insert(_i + 1, WILD); break
else:
    kept.append(WILD)
# MBC 2 + MBC Action: Shahid prod-dub feeds verified DEAD from MENA probes (Baghdad/Dubai,
# 2026-12-08: MBC2 no connection, Action HTTP 403; relays and tvanywhere also dead).
# Kept in the TV-check group only, in case a working source returns.
MBC_DEAD = [
 ("MBC 2 HD 1080", "https://shls-mbc2-prod-dub.shahid.net/out/v1/b4befe19798745fe986f5a9bfba62126/index.m3u8", "https://i.imgur.com/n9mSHuP.png"),
]
SHAHID = {
 "rotana cinema ksa": ("https://shls-rotanacinema-ksa-prod-dub.shahid.net/out/v1/6cee1c57ea7841e697eb15cefc98e0a6/index.m3u8", 1080),
 "rotana classic": ("https://shls-rotanaclassic-prod-dub.shahid.net/out/v1/4eebed211c8441228321b4f67a46c5a5/index.m3u8", 1080),
}
# MBC Action omxx (frame-verified real 2026-12-18, MBC ACTION logo)
if not any("mbc action" in n.lower() for n,_,_,_ in kept):
    kept.append(("MBC Action", "http://edge01.cdn.omxx.net/live/ar/sa/mbc/mbc_action/index.m3u8", 1080, "https://i.imgur.com/OWZAghw.png"))
# beIN Sports 2 France (omxx, frame-verified real 2026-12-18: Man City match, beIN SPORTS 2 logo)
if not any("france" in n.lower() and "2" in n for n,_,_,_ in kept):
    kept.append(("beIN Sports 2 France", "http://edge01.cdn.omxx.net/live/ar/qa/bein/bein_sport_2_fr_hd/index.m3u8", 1080, "https://i.imgur.com/vUJZSvs.png"))
# Viasat Nature HD (iptv-org Czech feed, frame-verified 2026-12-18: VIASAT NATURE logo, 1920x1080)
if not any("viasat nature" in n.lower() for n,_,_,_ in kept):
    kept.append(("Viasat Nature", "http://88.212.15.50/live/test_viasat_nature_atk_tv/playlist.m3u8", 1080, "https://i.imgur.com/ousRqqD.png"))
kept = [(nm, SHAHID[nm.lower()][0], SHAHID[nm.lower()][1], logo) if nm.lower() in SHAHID else (nm, url, p, logo) for nm, url, p, logo in kept]
kept.sort(key=lambda r: group_sort_key(r[0], r[1], r[2]))
PIN_OVERRIDE = {
 "rotana cinema egypt": "https://shls-rotanacinema-egy-prod-dub.shahid.net/out/v1/c39c0ecbcbdb46e890e91106776397a8/index.m3u8",
 "rotana khalijia": "https://shls-rotanakhalijia-prod-dub.shahid.net/out/v1/a639fd49db684f1b8c063d398101a888/index.m3u8",
}

def _base(nm):
    return re.sub(r"\s*\(\d{3,4}p\)\s*$", "", nm).strip().lower()
SHAHID_CATS = {
 "أفلام": {"aflam", "movies action", "movies thriller", "mbc bollywood", "mbc max", "rotana cinema ksa", "rotana cinema egypt", "rotana classic", "rotana+"},
 "مسلسلات ودراما": {"bab al hara", "maraya", "thikrayat tv", "mbc drama", "mbc drama uae", "mbc drama (united arab emirates)", "mbc drama usa", "mbc+ drama", "mbc masr drama", "rotana khalijia", "rotana drama"},
 "MBC": {"mbc 1", "mbc 1 egypt", "mbc 1 na", "mbc 1 egypt na", "mbc 2", "mbc action", "mbc 4", "mbc 5", "mbc iraq", "mbc masr", "mbc masr 2", "mbc masr usa", "mbc persia"},
 "أطفال": {"mbc 3"},
 "موسيقى وطرب": {"mbc mood", "fairuz", "majid al mohandis", "rabeh saqer", "tarab"},
}

def family_group(nm):
    if _base(nm) in {"asharq news", "asharq discovery", "asharq documentary"}:
        return "الشرق"
    return None
def shahid_group(nm, url):
    if "shahid.net" not in url and "edgenextcdn.net" not in url:
        return None
    b = _base(nm)
    for g, names in SHAHID_CATS.items():
        if b in names:
            return "شاهد | " + g
    return "شاهد | عامة وأخبار"
out = ["#EXTM3U"]
for nm, url, p, logo in kept:
    tag = f" HD ({p}p)" if p and p >= 720 else (f" ({p}p)" if p else "")
    if nm.rstrip().endswith(str(p)): tag = ""  # name already carries the resolution
    la = f' tvg-logo="{logo}"' if logo else ''
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, url)}",{nm}{tag}')
    out.append(url)
SHAHID_EXTRA = [
 ("MBC 4 (1080p)", "https://shd-gcp-live.edgenextcdn.net/live/bitmovin-mbc-4/24f134f1cd63db9346439e96b86ca6ed/index.m3u8", "https://i.imgur.com/BcXASJp.png"),
 ("MBC Bollywood (1080p)", "https://shd-gcp-live.edgenextcdn.net/live/bitmovin-mbc-bollywood/546eb40d7dcf9a209255dd2496903764/index.m3u8", "https://i.imgur.com/TTAGFHG.png"),
 ("Aflam (1080p)", "https://shd-amg-fast.edgenextcdn.net/tx001/playlist.m3u8", "https://i.imgur.com/cTLj7Yt.png"),
 ("Bab Al Hara (1080p)", "https://shd-amg-fast.edgenextcdn.net/tx010/playlist.m3u8", "https://i.imgur.com/QtlnZbq.png"),
 ("Maraya (1080p)", "https://shd-amg-fast.edgenextcdn.net/tx008/playlist.m3u8", "https://shahid.mbc.net/mediaObject/d089a559-4f41-4def-a786-f98fcfbf0464?height=auto&width=288&croppingPoint=&version=1&type=png"),
 ("Thikrayat TV (1080p)", "https://shd-gcp-live.edgenextcdn.net/live/bitmovin-thikrayat/8cfa8fe0c96275735745b89c683b27e3/index.m3u8", "https://i.imgur.com/AKa1X9d.png"),
]
_kept_names = {re.sub(r"\s*\(\d{3,4}p\)\s*$", "", n).lower() for n, _, _, _ in kept}
for nm, u, lg in SHAHID_EXTRA:
    if re.sub(r"\s*\(\d{3,4}p\)\s*$", "", nm).lower() in _kept_names: continue
    la = f' tvg-logo="{lg}"' if lg else ''
    disp = re.sub(r"\s*\((\d{3,4})p\)$", lambda m: f" HD ({m.group(1)}p)" if int(m.group(1)) >= 720 else m.group(0), nm)
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, u)}",{disp}')
    out.append(u)
FAMILY_EXTRA = [
 ("Asharq Documentary (1080p)", "https://svs.itworkscdn.net/asharqdocumentarylive/asharqdocumentary.smil/playlist_dvr.m3u8", "https://i.imgur.com/v6VsFEt.png"),
]
for nm, u, lg in FAMILY_EXTRA:
    if re.sub(r"\s*\(\d{3,4}p\)\s*$", "", nm).lower() in _kept_names: continue
    la = f' tvg-logo="{lg}"' if lg else ''
    disp = re.sub(r"\s*\((\d{3,4})p\)$", lambda m: f" HD ({m.group(1)}p)" if int(m.group(1)) >= 720 else m.group(0), nm)
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, u)}",{disp}')
    out.append(u)
for nm, u, ref in EXTRA_PINS:
    attr = f' http-referrer="{ref}"' if ref else ''
    out.append(f'#EXTINF:-1{attr} group-title="رياضية كردية",{nm}')
    if ref: out.append(f'#EXTVLCOPT:http-referrer={ref}')
    out.append(u)
EXTRA_PIN_UA = [
]
for nm, u, ua in EXTRA_PIN_UA:
    out.append(f'#EXTINF:-1 http-user-agent="{ua}" group-title="قنوات للتجربة على التلفزيون",{nm}')
    out.append(f'#EXTVLCOPT:http-user-agent={ua}')
    out.append(u)
SHAHID_TVCHECK = [
 ("MBC 3", "https://shls-mbc3-prod-dub.shahid.net/out/v1/d5bbe570e1514d3d9a142657d33d85e6/index.m3u8", "https://i.imgur.com/FVNVC73.png"),
 ("MBC Max", "https://shls-mbcmax-prod-dub.shahid.net/out/v1/13815a7cda864c249a88c38e66a2e653/index.m3u8", "https://i.imgur.com/X6EliFm.png"),
 ("Rotana+", "https://shls-rotanaplus-prod-dub.shahid.net/out/v1/1fc6103458be480b96e6a574b00fe1c0/index.m3u8", "https://rotana.net/assets/themes/TriTheme-new/images/channels/hd.png"),
]
_pin_names = {clean(e["name"]).lower() for e in pinned}
for nm, u, lg in SHAHID_TVCHECK:
    if nm.lower() in _pin_names: continue
    la = f' tvg-logo="{lg}"' if lg else ''
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, u)}",{nm}')
    out.append(u)
for nm, u, lg in MBC_DEAD:
    _k = re.sub(r"\s*(hd\s*)?\d{3,4}\s*$", "", nm.lower())
    if _k in _kept_names: continue
    la = f' tvg-logo="{lg}"' if lg else ''
    out.append(f'#EXTINF:-1{la} group-title="قنوات للتجربة على التلفزيون",{nm}')
    out.append(u)
for e in pinned:
    _lg = e.get("logo")
    _la = f' tvg-logo="{_lg}"' if _lg else ''
    _fu = PIN_OVERRIDE.get(clean(e["name"]).lower(), e["url"])
    out.append(f'#EXTINF:-1{_la} group-title="{classify_group(clean(e['name']), _fu) if ("shahid.net" in _fu or "edgenextcdn.net" in _fu) else "قنوات للتجربة على التلفزيون"}",{clean(e["name"])}')
    out.append(_fu)
_glogos = {}
for _l in out:
    _g = re.search(r'group-title="([^"]*)"', _l); _lg = re.search(r'tvg-logo="([^"]*)"', _l)
    if _g and _lg and _g.group(1) not in _glogos: _glogos[_g.group(1)] = _lg.group(1)
_fixed = []
for _l in out:
    if _l.startswith("#EXTINF"):
        _g = re.search(r'group-title="([^"]*)"', _l)
        if _g and _g.group(1) in _glogos:
            if "group-logo=" not in _l: _l = _l.replace("group-title=", f'group-logo="{_glogos[_g.group(1)]}" group-title=')
            if "tvg-logo=" not in _l: _l = _l.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-logo="{_glogos[_g.group(1)]}"')
    _fixed.append(_l)
# Only these two requested French documentary channels are maintained here.
FR_DOCUMENTARIES = {
    "Animaux.fr": ("Animaux", "https://i.imgur.com/FM9FVAG.png"),
    "Ushuaia.TV.fr": ("Ushuaia TV", "https://i.imgur.com/WjjlqbP.png"),
}
FR_DOC_GROUP = "وثائقيات واكتشاف"
FR_DOC_GROUP_LOGO = "https://i.imgur.com/pHpFGeg.png"
FR_DOC_SOURCES = (
    "https://iptv-org.github.io/iptv/countries/fr.m3u",
    "https://dearbulut.github.io/iptv/playlists/country/fr.m3u",
)


def _fr_doc_url_allowed(url):
    from urllib.parse import urlsplit
    u = urlsplit(url)
    h = u.hostname or ""
    return (u.scheme == "https" and h.endswith(".eu.cdn-redge.media")
            and u.username is None and u.password is None and u.port in (None, 443))


def _fr_doc_fetch(url, limit=196608, byte_range=None):
    class ApprovedCdnRedirects(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if not _fr_doc_url_allowed(newurl):
                raise ValueError("Redirect outside the approved French documentary CDN")
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    if not _fr_doc_url_allowed(url):
        raise ValueError("Unapproved French documentary CDN")
    headers = {"User-Agent": UA}
    if byte_range:
        headers["Range"] = byte_range
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.build_opener(ApprovedCdnRedirects()).open(req, timeout=8) as res:
        return res.geturl(), res.read(limit)


def _fr_doc_best_height(url):
    def recent_segments(playlist):
        return [line.strip() for line in playlist.splitlines()
                if line.strip() and not line.startswith("#")][-2:]

    def segment_plays(playlist_url, playlist):
        # Redge serves MPEG-TS. Check actual TS sync bytes, not just an HTTP 200.
        for path in reversed(recent_segments(playlist)):
            try:
                _, segment = _fr_doc_fetch(urljoin(playlist_url, path), 2048, "bytes=0-2047")
                if len(segment) > 376 and segment[0] == segment[188] == segment[376] == 0x47:
                    return True
            except (OSError, ValueError):
                continue
        return False

    try:
        base, master = _fr_doc_fetch(url)
        rows = master.decode("utf-8", "replace").splitlines()
        if not rows or rows[0].strip() != "#EXTM3U":
            return 0
        variants = []
        for i, row in enumerate(rows[:-1]):
            size = re.search(r"\bRESOLUTION=(\d+)x(\d+)", row)
            rate = re.search(r"(?:[:,])BANDWIDTH=(\d+)", row)
            path = rows[i + 1].strip()
            if row.startswith("#EXT-X-STREAM-INF:") and size and path and not path.startswith("#"):
                variants.append((min(map(int, size.groups())), int(rate[1]) if rate else 0, path))
        for height, _, path in sorted(variants, reverse=True):
            try:
                vurl, payload = _fr_doc_fetch(urljoin(base, path))
                if payload.startswith(b"#EXTM3U") and segment_plays(vurl, payload.decode("utf-8", "replace")):
                    return height
            except (OSError, ValueError):
                continue
    except (OSError, ValueError):
        pass
    return 0


def _fr_doc_id(line):
    match = re.search(r'\btvg-id="([^"]+)"', line)
    if not match:
        return None
    cid = match[1].split("@", 1)[0]
    return {"UshuaiaTV.fr": "Ushuaia.TV.fr"}.get(cid, cid)


def _fr_doc_entries(text):
    rows = text.splitlines()
    for i, row in enumerate(rows[:-1]):
        if row.startswith("#EXTINF:") and (cid := _fr_doc_id(row)) in FR_DOCUMENTARIES:
            url = rows[i + 1].strip()
            try:
                if _fr_doc_url_allowed(url):
                    yield cid, row, url
            except ValueError:
                continue


def _fr_doc_pairs(previous):
    earlier = {cid: (row, url) for cid, row, url in _fr_doc_entries(previous)}
    candidates = {cid: [] for cid in FR_DOCUMENTARIES}
    for cid, (_, url) in earlier.items():
        candidates[cid].append(url)  # wins ties, avoiding unnecessary URL churn
    for source in FR_DOC_SOURCES:
        try:
            for cid, _, url in _fr_doc_entries(fetch_text(source, timeout=15)):
                if url not in candidates[cid]:
                    candidates[cid].append(url)
        except (OSError, ValueError) as exc:
            print("French documentary source unavailable:", source, type(exc).__name__)
    for cid, (name, logo) in FR_DOCUMENTARIES.items():
        scored = [(url, _fr_doc_best_height(url)) for url in candidates[cid]]
        url, height = max(scored, key=lambda row: row[1], default=(None, 0))
        if not height:
            # Avoid erasing a saved entry after a temporary outage or runner-side block.
            if cid in earlier:
                meta, last_url = earlier[cid]
                # Output the ID already matched by the newer Arabic EPG.
                meta = re.sub(r'\btvg-id="[^"]+"', f'tvg-id="{cid}"', meta, count=1)
                yield meta, last_url
            continue
        suffix = f" HD ({height}p)" if 720 <= height < 2160 else f" ({height}p)"
        yield (f'#EXTINF:-1 tvg-id="{cid}" tvg-logo="{logo}" group-logo="{FR_DOC_GROUP_LOGO}" '
               f'group-title="{FR_DOC_GROUP}",{name}{suffix}', url)


def add_fr_documentaries(rows, previous):
    pairs = [line for pair in unique_additions(rows, _fr_doc_pairs(previous)) for line in pair]
    if not pairs:
        return rows
    group = f'group-title="{FR_DOC_GROUP}"'
    # Reuse the existing group; keep the order of every other row.
    place = next((i for i, row in enumerate(rows) if row.startswith("#EXTINF:") and group in row), 1)
    return rows[:place] + pairs + rows[place:]

try:
    with open(OUT, encoding="utf-8") as _previous_out:
        _previous = _previous_out.read()
except FileNotFoundError:
    _previous = ""
out = add_fr_documentaries(_fixed, _previous)
with open(OUT, "w", encoding="utf-8") as _output:
    _output.write("\n".join(out) + "\n")
print("wrote", OUT, "total:", len(kept) + len(pinned))
