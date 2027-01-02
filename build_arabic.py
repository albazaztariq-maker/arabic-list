import re, subprocess, urllib.request, urllib.error
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor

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
# STANDING RULE (Hussein, 2026-12-19): Animaux + Ushuaia TV are permanently
# fixed in وثائقيات واكتشاف and must never be dropped by the daily rebuild
# (force-included below like Viasat Nature, with logos). ANY new channel
# added in future must carry its logo icon (tvg-logo) and its EPG must be
# translated to Arabic (now/next/upcoming) - see build_epg.py priority.
PICK = re.compile(r"abu dhabi|dubai|sharqiya|rotana|\bosn\b|star action|nat geo|national geographic|animaux|ushuaia|curiosity now|history hit|sky (sport|cinema|primafila|serie|crime|documentaries|investigation|arte|atlantic|nature|adventure|voices|uno\b)|canal\+ (sport|foot|docs)|v sport|dazn|zona dazn|carac 1|srf zwei|blue zoom", re.I)
# Always include (fail from GitHub servers, Gulf-geo) - judged on the user's TV
PINNED = ["abu dhabi tv","abu dhabi sports 1","abu dhabi sports 2","dubai tv","dubai one",
          "dubai sports 1","dubai sports 2","dubai sports 3","dubai racing 1","dubai racing 2",
          "dubai racing 3","dubai zaman","sama dubai","noor dubai",
          "al-sharqiya news","al-sharqiya","al sharqiya",
          "rotana cinema egypt","rotana comedy","rotana drama","rotana khalijia",
          "rotana cinema egypt","rotana comedy","rotana drama","rotana khalijia", "national geographic abu dhabi"]
SPECIAL = re.compile(r"v sport|canal\+ (sport|foot)|sky (sport|cinema|primafila|serie|crime|documentaries|investigation|arte)|rotana|\bosn\b|star action|nrt|bbc earth|nat geo|national geographic|animal planet|travel channel|food network|hgtv|\btlc\b|cartoon network|\btcm\b|sudan|tayba|mcm top|cinema 1|carac 1|srf zwei|blue zoom", re.I)  # kept from 540p up / unmeasured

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


# Standing rule (Hussein, 2026-12-20): icons that do not show in TiviMate
# are SVG logos - replace ONLY those with PNG; logos already displaying
# (incl. Wikimedia .svg.png thumbnails, which ARE png) stay untouched.
def png_logo(u):
    if not u or ".svg" not in u.lower():
        return u
    if u.lower().split("?")[0].endswith(".png") or "format=png" in u.lower():
        return u
    m = re.match(r"(https?://(?:upload|thumb)\.wikimedia\.org/wikipedia/[^/]+)/([0-9a-f]/[0-9a-f]{2})/([^/?#]+\.svg)$", u, re.I)
    if m:
        return f"{m.group(1)}/thumb/{m.group(2)}/{m.group(3)}/500px-{m.group(3)}.png"
    if "static.wikia.nocookie.net" in u and ".svg/revision/" in u:
        base, _, q = u.partition("?")
        if "/scale-to-width-down/" not in base:
            base = base.rstrip("/") + "/scale-to-width-down/512"
        return base + "?" + (q + "&" if q else "") + "format=png"
    if u.lower().endswith(".svg"):
        # other hosts: try same-path PNG (verified for some); caller
        # keeps it only as logo candidate - SVG itself never displays.
        return u[:-4] + ".png"
    return u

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
            logo = png_logo(m.group(1)) if m else None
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
            if url:
                # 2026-12-20 peak outage: edge01.cdn.omxx.net returns 403
                # (Mozilla/player UA) for every omxx channel incl. beIN
                # Sports/SKY Italie/CANAL+/V Sport during matches, while
                # edge02 serves all 215/215 (63/63 in those four groups,
                # 3 rounds + advancing segments). Hussein approved the
                # switch if stable at peak. Rewrite at ingestion so the
                # daily rebuild tests/publishes edge02, not dead edge01.
                # Risk: edge02 previously stopped on his TV for Sky Sport
                # Uno; his on-TV verdict decides, revert = remove this.
                url = url.replace("edge01.cdn.omxx.net", "edge02.cdn.omxx.net")
                # 2026-12-23 hourly monitor: El Watania 2's ?DVR variant
                # chunklist is dead (404, repeated), while the same
                # official tanitweb playlist without ?DVR plays and
                # frame-verified as الوطنية 2 (720p). Strip ?DVR at
                # ingestion so the daily rebuild keeps the working URL;
                # measured resolution then names it |720P|HD.
                if "watania2/playlist.m3u8?DVR" in url:
                    url = url.replace("watania2/playlist.m3u8?DVR",
                                      "watania2/playlist.m3u8")
                out.append({"name": name, "url": url, "ua": ua, "ref": ref, "logo": logo, "group": group})
        else: i += 1
    return out


# Naming format (Hussein, 2026-12-19): "Name |1080P|HD" for 720p+,
# "Name |576P|" below, applied to ALL lists. Resolution is measured by
# test()/seg_probe or taken from a source-declared (NNNp) tag in the
# name; unknown resolution stays untagged, never invented.
def fmt_name(name, p=0):
    m = re.search(r'\|(\d{3,4})P\|', name) or re.search(r'\((\d{3,4})p\)', name) \
        or re.search(r'\bHD (\d{3,4})\s*$', name)
    if not p and m: p = int(m.group(1))
    base = re.sub(r'\s*\|\d{3,4}P\|(HD)?\s*$', '', name)
    base = re.sub(r'\s*\((\d{3,4}p|4K|UHD|HD|SD)\)\s*$', '', base, flags=re.I)
    base = re.sub(r'\s+HD \d{3,4}\s*$', '', base)
    base = re.sub(r'\s+HD\s*$', '', base)
    base = re.sub(r'\s+', ' ', base).strip()
    if p >= 720: return f"{base} |{p}P|HD"
    if p: return f"{base} |{p}P|"
    return base

def probe_p(url, ua=None, ref=None):
    try:
        _ch, p, ok, _err = test({"name": "", "url": url, "ua": ua, "ref": ref})
        return p if ok else 0
    except Exception:
        return 0

def clean(n):
    n = re.sub(r'\s*\|\d{3,4}P\|(HD)?\s*$', '', n)
    n = re.sub(r'\s*\[[^\]]*\]\s*', '', n)
    n = re.sub(r'\s*\((\d{3,4}p|4K|UHD|HD|SD)\)\s*$', '', n, flags=re.I)
    n = re.sub(r'\s*[ⓈⒼ]\s*$', '', n)
    return re.sub(r'\s+', ' ', n).strip()

def is_radio(n):
    nl = n.lower()
    return ("radio" in nl) or bool(re.search(r'\bfm\b', nl)) or nl.startswith("mfm")

# 2026-12-28 hourly monitor: omxx edge02 began returning HTTP 401 to
# Muse/GitHub probe networks (auth gate before routing) while the
# channels were already published and judged on Hussein's Basra TV.
# The delayed daily rebuild therefore dropped 246 previously published
# omxx channels (564 -> 327) on probe evidence alone. Preserve ONLY
# previously published omxx entries when their rebuild test fails with
# exactly HTTP 401, keeping their published name/logo/resolution; new
# channels and every other failure still have to pass the normal test.
PREV_OMXX = {}
PREV_OMXX_BY_NAME = {}
RETAINED_GROUPS = {}
try:
    with open(OUT, encoding="utf-8", errors="ignore") as _fh:
        for _e in parse(_fh.read()):
            if "omxx" in _e["url"]:
                PREV_OMXX[_e["url"]] = _e
                PREV_OMXX_BY_NAME.setdefault(clean(_e["name"]).lower(), _e)
except Exception as _ex:
    print("previous list read fail", _ex)
print("previous omxx entries:", len(PREV_OMXX))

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
        import tempfile, os
        fd, _path = tempfile.mkstemp(suffix=".ts"); os.write(fd, data); os.close(fd)
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                "-show_entries", "stream=width,height", "-of", "csv=p=0", _path],
                               capture_output=True, text=True, timeout=20)
        finally:
            os.unlink(_path)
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
        if "#EXTM3U" not in t: return (ch, 0, False, s)
        ress = re.findall(r'RESOLUTION=(\d+)x(\d+)', t)
        p = 0
        if ress:
            w, h = max(((int(a), int(b)) for a, b in ress), key=lambda x: x[0] * x[1])
            p = h if w >= h else w
        items = [l.strip() for l in t.splitlines() if l.strip() and not l.startswith("#")]
        if not items: return (ch, p, False, s)
        if "#EXT-X-STREAM-INF" in t:
            vurl = urljoin(url, items[0]); s2, b2 = fetch(vurl, ua, ref)
            t2 = b2.decode("utf-8", "ignore")
            if "#EXTM3U" not in t2: return (ch, p, False, s2)
            segs = [l.strip() for l in t2.splitlines() if l.strip() and not l.startswith("#")]
            if not segs: return (ch, p, False, s2)
            seg = urljoin(vurl, segs[0])
        else:
            seg = urljoin(url, items[0])
        s, _ = fetch(seg, ua, ref, rng="bytes=0-2047")
        if s not in (200, 206): return (ch, p, False, s)
        if not p: p = seg_probe(seg, ua, ref)
        return (ch, p, True, s)
    except urllib.error.HTTPError as e:
        return (ch, 0, False, e.code)
    except Exception:
        return (ch, 0, False, 0)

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
    if re.search(r"nat geo|national geographic|bbc earth|animal planet|discovery|documentary|viasat (nature|explore|history)|spektrum|love nature|animaux|ushuaia|curiosity now|history hit|history|magellantv now|waterbear|\bh2\b|\bid \|", n): return "وثائقيات واكتشاف"
    if re.search(r"travel channel|4k travel|travelxp", n): return "سفر وسياحة"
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
    nm = re.sub(r"\s*\|\d{3,4}P\|(HD)?\s*$", "", nm)
    return re.sub(r"\s*\(\d{3,4}p\)\s*$", "", nm).strip().lower()

GROUP_RANK = ['beIN Sports', 'Alkass', 'SKY Italie', 'CANAL+', 'V Sport', 'DAZN', 'رياضة', 'MBC', 'شاهد', 'OSN', 'Rotana', 'beIN', 'أفلام', 'مسلسلات ودراما', 'وثائقيات واكتشاف', 'أطفال', 'أخبار', 'الجزيرة', 'الشرق', 'موسيقى وطرب', 'طبخ ومنزل', 'سفر وسياحة', 'ترفيه', 'ثقافة وتعليم', 'دينية', 'عامة', 'رياضية كردية', 'قنوات للتجربة على التلفزيون', 'محجوبة جغرافياً']

# SKY Italie (Hussein, 2026-12-19): one box, exact internal order
# sports > movies/series (incl. Primafila) > documentaries, one after
# another, no sub-group names. Frame-verified omxx feeds, logos for all.
# STANDING RULE: any future new Sky Italia channel automatically joins
# this box in its section (see classify_group/group_sort_key + PICK),
# with its logo and Arabic-translated EPG (build_epg.py aliases/IT1).
# Excluded: Sky Cinema Uno (feed shows La7 logo - fake identity),
# Primafila 3 (fake, R101) and 8/15/16 (duplicates of 4/1/5).
_SKY_LOGO = {
 "uno": "https://guidatv.sky.it/logo/23skysportuno_Light_Fit.png",
 "calcio": "https://guidatv.sky.it/logo/209skysportcalcio_Light_Fit.png",
 "tennis": "https://guidatv.sky.it/logo/559skysporttennis_Light_Fit.png",
 "nba": "https://guidatv.sky.it/logo/764skysportbasket_Light_Fit.png",
 "primafila": "https://i.imgur.com/tSH7Jo8.png",
}
SKY_ITALIE = [
 ("Sky Sport Uno", "sky-sport-uno", 720, _SKY_LOGO["uno"]),
 ("Sky Sport Calcio", "sky-sport-calcio", 1080, _SKY_LOGO["calcio"]),
 ("Sky Sport Max", "sky-sport-max", 1080, "https://i.imgur.com/WS3JZ4F.png"),
 ("Sky Sport Moto GP", "sky-sport-moto-gp", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/0/01/Sky_Sport_MotoGP_-_Logo_2020.svg/960px-Sky_Sport_MotoGP_-_Logo_2020.svg.png"),
 ("Sky Sport Tennis", "sky-sport-tennis", 1080, _SKY_LOGO["tennis"]),
 ("Sky Sport NBA", "sky-sport-nba", 720, _SKY_LOGO["nba"]),
 ("Sky Cinema Due", "sky-cinema-due", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/9/96/Sky_Cinema_Due_-_Logo_2021.svg/960px-Sky_Cinema_Due_-_Logo_2021.svg.png"),
 ("Sky Cinema Action", "sky-cinema-action", 1080, "https://thumb.wikimedia.org/wikipedia/en/thumb/5/50/Sky_Cinema_Action_-_2021_logo.svg/960px-Sky_Cinema_Action_-_2021_logo.svg.png"),
 ("Sky Cinema Collection", "sky-cinema-collection", 720, "https://thumb.wikimedia.org/wikipedia/en/thumb/d/dc/Sky_Cinema_Collection_-_2021_logo.svg/960px-Sky_Cinema_Collection_-_2021_logo.svg.png"),
 ("Sky Cinema Comedy", "sky-cinema-comedy", 720, "https://thumb.wikimedia.org/wikipedia/en/thumb/c/cc/Sky_Cinema_Comedy_-_2021_logo.svg/960px-Sky_Cinema_Comedy_-_2021_logo.svg.png"),
 ("Sky Cinema Drama", "sky-cinema-drama", 1080, "https://thumb.wikimedia.org/wikipedia/en/thumb/1/14/Sky_Cinema_Drama_-_2021_logo.svg/960px-Sky_Cinema_Drama_-_2021_logo.svg.png"),
 ("Sky Cinema Family", "sky-cinema-family", 720, "https://thumb.wikimedia.org/wikipedia/en/thumb/9/9c/Sky_Cinema_Family_-_2021_logo.svg/960px-Sky_Cinema_Family_-_2021_logo.svg.png"),
 ("Sky Cinema Suspense", "sky-cinema-suspense", 720, "https://thumb.wikimedia.org/wikipedia/en/thumb/2/25/Sky_Cinema_Suspense_-_2021_logo.svg/960px-Sky_Cinema_Suspense_-_2021_logo.svg.png"),
 ("Sky Primafila 1", "sky-primafila-1", 534, _SKY_LOGO["primafila"]),
 ("Sky Primafila 2", "sky-primafila-2", 544, _SKY_LOGO["primafila"]),
 ("Sky Primafila 4", "sky-primafila-4", 544, _SKY_LOGO["primafila"]),
 ("Sky Primafila 5", "sky-primafila-5", 800, _SKY_LOGO["primafila"]),
 ("Sky Primafila 10", "sky-primafila-10", 534, _SKY_LOGO["primafila"]),
 ("Sky Primafila 11", "sky-primafila-11", 720, _SKY_LOGO["primafila"]),
 ("Sky Primafila 12", "sky-primafila-12", 1080, _SKY_LOGO["primafila"]),
 ("Sky Primafila 14", "sky-primafila-14", 720, _SKY_LOGO["primafila"]),
 ("Sky Serie", "sky-serie", 1080, "https://i.imgur.com/ofaaIKf.png"),
 ("Sky Crime", "sky-crime", 720, "https://i.imgur.com/GtzBChY.png"),
 ("Sky Documentaries", "sky-documentaries", 720, "https://i.imgur.com/bCJZZo6.png"),
 ("Sky Investigation", "sky-investigation", 1080, "https://thumb.wikimedia.org/wikipedia/en/thumb/7/78/Sky_Investigation_%28television_channel%29.svg/960px-Sky_Investigation_%28television_channel%29.svg.png"),
 ("Sky Arte", "sky-arte", 1080, "https://i.imgur.com/IK4Hlwt.png"),
]
SKY_ORDER = {nm.lower(): i for i, (nm, _s, _p, _l) in enumerate(SKY_ITALIE)}
# Hussein, 2027-01-02: delete the old omxx Sky Italie channels while
# they are stopped; if their source returns and passes the normal
# playback test in a later daily build, add them back automatically.
SKY_OLD_OMXX_NAMES = set(SKY_ORDER)
SKY_EXCLUDE = {"sky cinema uno", "sky primafila 3", "sky primafila 8",
               "sky primafila 15", "sky primafila 16",
               # 2026-12-20 monitor: pool copy pointing at the NBA feed
               # (fake Tennis identity) and unverified Primafila 18
               # (no logo/EPG identity) - keep the verified 26 only.
               "sky sport tennis (italy)", "sky primafila 18"}
def _is_sky_italie(nm):
    n = _base(nm)
    return n.startswith("sky ") and "sky news" not in n and n not in SKY_EXCLUDE
def _sky_section(nm):
    n = nm.lower()
    if "sport" in n: return 0
    if re.search(r"cinema|primafila|serie|crime|atlantic|uno", n): return 1
    if re.search(r"documentaries|investigation|arte|nature|adventure|voices", n): return 2
    return 3

# CANAL+ (Hussein, 2026-12-20): group name exactly "CANAL+", one flat
# box like SKY Italie. Frame-verified omxx feeds with logos; EPG from
# EPGShare FR1/CZ1 translated to Arabic in build_epg.py. STANDING RULE:
# any future new Canal+ sport channel automatically joins this box
# (classify_group + PICK) with its logo and Arabic-translated EPG.
# PNG logos only (2026-12-20): SVG tvg-logos may not render in TiviMate,
# same fix as beIN Sports Turk. All verified 200 image/png.
# Wikia logo URL returned 403 on 2026-12-20 (icon not showing), so the
# CZ channel uses the same CANAL+ SPORT brand PNG from tv-logos.
_CANAL_LOGO_SPORT = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/france/canal-plus-sport-fr.png"
# 2026-12-20 fix: Hussein reported Canal+ Foot stopped and its icon
# not showing. The old unit/canal_foot feed had degraded to a broken
# audio-only / tiny-segment playlist; replaced with the iptv-org France
# unit/foot feed, frame-verified +FOOT logo, Man City v Hull, measured
# 1920x1080. Its logo is the direct tv-logos PNG below (the published
# Wikimedia Special:FilePath redirect did not display in TiviMate).
# Canal+ Sport 360 returned 404 on both omxx edges and no working
# public alternative exists (iptv-org/Free-TV PL 360 and SK 1-8 dead),
# so it is removed and excluded from the pool until a verified source
# returns. The other three were frame-verified the same night
# (CANAL+ SPORT, CANAL+ SPORT CZ promo, CANAL+ SPORT 2), all 1080P.
CANAL_PLUS = [
 ("Canal+ Foot", "http://edge02.cdn.omxx.net/live/fr/fr/unit/foot/index.m3u8", 1080, "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/france/canal-plus-foot-fr.png"),
 ("Canal+ Sport", "http://edge02.cdn.omxx.net/live/fr/fr/unit/canal_sport/index.m3u8", 1080, "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/france/canal-plus-sport-fr.png"),
 ("Canal+ Sport CZ", "http://edge02.cdn.omxx.net/live/cz/cz/unit/canal_plus_sport_1/index.m3u8", 1080, _CANAL_LOGO_SPORT),
 ("Canal+ Sport 2 CZ", "http://edge02.cdn.omxx.net/live/cz/cz/unit/canal_plus_sport_2/index.m3u8", 1080, "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/czech-republic/canal-plus-sport-2-cz.png"),
 # 2026-12-20: Hussein approved adding Canal+ Docs (France,
 # documentary) to the CANAL+ box. Frame-verified logo/content
 # matching its guide; stream declares 1920x1080, |1080P|HD.
 # PNG logo from iptv-org France entry, verified loading.
 ("Canal+ Docs", "http://edge02.cdn.omxx.net/live/fr/fr/unit/canala_docs_hd/index.m3u8", 1080, "https://i.imgur.com/WFXhE8f.png"),
]
CANAL_ORDER = {nm.lower(): i for i, (nm, _u, _p, _l) in enumerate(CANAL_PLUS)}
CANAL_EXCLUDE = {"canal+ sport 360",
                 # 2026-12-20 monitor: non-sport pool copies auto-joined
                 # the box on rebuild. Canal+ Docs was later approved by
                 # Hussein and is pinned above; main/Box Office feeds
                 # were looping without confirmed identity, stay excluded.
                 "canal+", "canal+ box office"}
def _is_canal_plus(nm):
    return _base(nm).startswith("canal+")


# V Sport (Hussein, 2026-12-20): Swedish Viaplay group, one flat box
# like CANAL+/SKY Italie. Football/Extra/Golf frame-verified 2026-12-20
# (V sport FOOTBALL/EXTRA/GOLF logos on screen, Premier League/WTGL
# content matching SE1 guide); Motor+Vinter gathered from رياضة.
# Motor playlist consistently measures 960x540 (not the 1080 its old
# iptv-org name claimed), so its suffix is corrected to |540P|.
# PNG logos only; EPG from EPGShare SE1 translated to Arabic in
# build_epg.py. STANDING RULE: any future new V Sport channel from the
# pool automatically joins this box (classify_group + PICK) with its
# logo and Arabic-translated EPG. Ultra HD excluded: feed is a looping
# test card with no channel identity (frame-checked 2026-12-20).
V_SPORT = [
 ("V Sport Football", "http://edge02.cdn.omxx.net/live/se/se/unit/v_sport_football/index.m3u8", 720, "http://dtil.tmsimg.com/assets/s77730_ll_h15_aa.png?w=360&h=270"),
 ("V Sport Extra", "http://edge02.cdn.omxx.net/live/se/se/unit/v_sport_extra/index.m3u8", 1080, "http://dtil.tmsimg.com/assets/s98543_ll_h15_ac.png?w=360&h=270"),
 ("V Sport Motor", "http://edge02.cdn.omxx.net/live/se/se/unit/v_sport_motor/index.m3u8", 540, "https://i.imgur.com/zspl8AY.png"),
 ("V Sport Vinter", "http://edge02.cdn.omxx.net/live/se/se/unit/v_sport_vinter/index.m3u8", 1080, "https://i.imgur.com/1vtjktv.png"),
 ("V Sport Golf", "http://edge02.cdn.omxx.net/live/se/se/unit/v_sport_golf/index.m3u8", 540, "https://i.imgur.com/wCw8Pmz.png"),
]
V_SPORT_ORDER = {nm.lower(): i for i, (nm, _u, _p, _l) in enumerate(V_SPORT)}
V_SPORT_EXCLUDE = {"v sport ultra hd", "v sport ultra"}
def _is_v_sport(nm):
    return _base(nm).startswith("v sport")

# DAZN (Hussein, 2026-12-22): collect ALL working DAZN channels into
# one flat DAZN box after V Sport, Spanish channels FIRST at his
# order, verified working before adding, Arabic EPG always.
# Frame-verified 2026-12-22: DAZN 1 Spain (Real Madrid-Osasuna, DAZN
# logo), DAZN 3 Spain (DAZN 3 slate), DAZN F1 Spain (F1 race, DAZN/F1
# logos) and Zona DAZN Italy (World Darts, DAZN logo, matching its
# IT1 guide) all measured 1920x1080 on omxx edge02; DAZN TV / Ringside
# / Combat / Darts / Heldinnen on Pluto TV (jmp2.uk) frame-verified
# (Ringside/Combat start-time slates, Darts/Heldinnen DAZN logos on
# screen), masters declare h(720) max. NOTE: the Spanish omxx feeds
# were looping older content vs the ES1 guide at check (like beIN 4K).
# EXCLUDED as not working from here: DAZN FAST+ (AT/DE Samsung, 403
# geo-blocked), DAZN Lite (FR Samsung, 403), DAZN Rise / Ringside
# Samsung versions (DRM-encrypted CMAF, cannot frame-verify; the
# working Pluto Ringside is pinned instead). PNG logos verified 200.
# Arabic EPG in build_epg.py: ES1 (Spain), IT1 (Zona), Pluto CA/GB/
# FR/DE guides, translated now/next/upcoming with priority.
DAZN = [
 ("DAZN 1 Spain", "http://edge02.cdn.omxx.net/live/es/es/unit/dazn_1_fhd/index.m3u8", 1080, "https://i.imgur.com/2Z2EmZF.png"),
 ("DAZN 3 Spain", "http://edge02.cdn.omxx.net/live/es/es/unit/dazn_3/index.m3u8", 1080, "https://i.imgur.com/2rXsq2m.png"),
 ("DAZN F1 Spain", "http://edge02.cdn.omxx.net/live/es/es/unit/dazn_f1_fhd/index.m3u8", 1080, "https://i.imgur.com/yFCr5XX.png"),
 ("Zona DAZN", "http://edge02.cdn.omxx.net/live/it/it/dazn/dazn-1/index.m3u8", 1080, "https://i.imgur.com/Jop3Vip.png"),
 ("DAZN TV", "https://jmp2.uk/plu-647f07e74cfc2c0008a2e557.m3u8", 720, "https://images.pluto.tv/channels/647f07e74cfc2c0008a2e557/colorLogoPNG.png"),
 ("DAZN Ringside", "https://jmp2.uk/plu-65b14aae0cb1a100087a216e.m3u8", 720, "https://images.pluto.tv/channels/65b14aae0cb1a100087a216e/colorLogoPNG.png"),
 ("DAZN Combat", "https://jmp2.uk/plu-64d626ac9b414d000820e2fc.m3u8", 720, "https://images.pluto.tv/channels/64d626ac9b414d000820e2fc/colorLogoPNG.png"),
 ("DAZN Darts x Pluto TV", "https://jmp2.uk/plu-64b67f0424ade50008a3be17.m3u8", 720, "https://images.pluto.tv/channels/64b67f0424ade50008a3be17/colorLogoPNG.png"),
 ("DAZN Heldinnen x Pluto TV", "https://jmp2.uk/plu-64afe50c5dc16600087f3227.m3u8", 720, "https://images.pluto.tv/channels/64afe50c5dc16600087f3227/colorLogoPNG.png"),
]
DAZN_ORDER = {nm.lower(): i for i, (nm, _u, _p, _l) in enumerate(DAZN)}
DAZN_EXCLUDE = {"dazn fast+", "dazn fast", "dazn lite", "dazn rise"}
def _is_dazn(nm):
    n = _base(nm)
    return (n.startswith("dazn") or n.startswith("zona dazn")) and n not in DAZN_EXCLUDE

def classify_group(nm, url):
    # Retained previously published omxx entries keep their published
    # group (the public category index no longer carries omxx rows).
    if url in RETAINED_GROUPS:
        return RETAINED_GROUPS[url]
    # Network/content grouping (Hussein's clarification 2026-12-17):
    # each network is its own top-level group; the rest by programme type.
    n = nm.lower()
    if _is_sky_italie(nm): return "SKY Italie"
    if _is_canal_plus(nm): return "CANAL+"
    if _is_v_sport(nm): return "V Sport"
    if _is_dazn(nm): return "DAZN"
# Swiss additions (Hussein, 2026-12-20): Carac 1 films -> أفلام,
    # SRF zwei + blue Zoom D sport -> رياضة (names carry no category word)
    if _base(nm) == "carac 1": return "أفلام"
    if _base(nm) in {"srf zwei", "blue zoom d"}: return "رياضة"
    # Korean 4K additions (Hussein, 2026-12-22): tvN drama -> series,
    # SAMSUNG UHD documentary -> وثائقيات واكتشاف.
    if _base(nm) == "tvn 4k": return "مسلسلات ودراما"
    if _base(nm) == "samsung uhd": return "وثائقيات واكتشاف"
    # Ocean Vibes true-4K (Hussein approved 2026-12-22) -> documentaries.
    if _base(nm) == "ocean vibes": return "وثائقيات واكتشاف"
    # INWILD wildlife documentary (Hussein, 2026-12-22) -> documentaries.
    if _base(nm) == "inwild": return "وثائقيات واكتشاف"
    # Love the Planet nature documentary (Hussein, 2026-12-22).
    if _base(nm) == "love the planet": return "وثائقيات واكتشاف"
    # Documentary+ general documentary (Hussein, 2026-12-22).
    if _base(nm) == "documentary+": return "وثائقيات واكتشاف"
    # MagellanTV Now + WaterBear documentaries (Hussein, 2026-12-23:
    # add only these two, leave Love Pets out).
    if _base(nm) in {"magellantv now", "waterbear"}:
        return "وثائقيات واكتشاف"
    # Terra Mater WILD English nature documentary (Hussein,
    # 2026-12-27; he called it "TerraMaster" British documentary).
    if _base(nm) == "terra mater wild": return "وثائقيات واكتشاف"
    # eLife selections (Hussein, 2026-12-27, with Arabic guide):
    if _base(nm) == "star world middle east": return "ترفيه"
    if _base(nm) in {"spacetoon arabic", "jimjam"}: return "أطفال"
    if _base(nm) == "fast&funbox": return "رياضة"
    # Restored true-4K set (Hussein, 2026-12-22): documentary feeds
    # to وثائقيات واكتشاف, Bloomberg business/news to أخبار.
    # Clarity 4K (Hussein, 2026-12-23): every public route failed on
    # his Basra TV (Akamai host blocked in Iraq, US-only channel), so
    # he ordered it moved out of documentaries into the geo-blocked
    # group. Force-pinned below in _TRUE4K, so it stays there daily.
    if _base(nm) == "clarity 4k": return "محجوبة جغرافياً"
    if _base(nm) in {"love nature 4k", "irib faratar uhd"}:
        return "وثائقيات واكتشاف"
    if _base(nm) == "bloomberg tv+ uhd": return "أخبار"
    # Hussein approved 2026-12-22: beIN 4K belongs in beIN Sports
    # (not the entertainment beIN group), as its first channel.
    if _base(nm) == "bein 4k": return "beIN Sports"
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
    if g == "SKY Italie":
        idx = SKY_ORDER.get(_base(nm))
        if idx is not None: return (gr, g, 0, idx, 0, 0, nm.lower())
        return (gr, g, 1, _sky_section(nm), 0, -p, nm.lower())
    if g == "CANAL+":
        idx = CANAL_ORDER.get(_base(nm))
        if idx is not None: return (gr, g, 0, idx, 0, 0, nm.lower())
        return (gr, g, 1, 0, 0, -p, nm.lower())
    if g == "V Sport":
        idx = V_SPORT_ORDER.get(_base(nm))
        if idx is not None: return (gr, g, 0, idx, 0, 0, nm.lower())
        return (gr, g, 1, 0, 0, -p, nm.lower())
    if g == "DAZN":
        idx = DAZN_ORDER.get(_base(nm))
        if idx is not None: return (gr, g, 0, idx, 0, 0, nm.lower())
        return (gr, g, 1, 0, 0, -p, nm.lower())
    if g == "beIN Sports":
        # Hussein approved 2026-12-22: beIN 4K first, before Sports 1;
        # the numbered channels keep their numeric order after it.
        if _base(nm) == "bein 4k":
            return (gr, g, -1, 0, 0, -p, nm.lower())
        m = re.match(r"bein sports (\d+)(.*)", _base(nm))
        if m: return (gr, g, 0, int(m.group(1)), 0 if not m.group(2).strip(" hd") else 1, -p, nm.lower())
        return (gr, g, 1, 99, 0, -p, nm.lower())
    if g == "وثائقيات واكتشاف":
        # Hussein, 2026-12-20: Animaux is always the first channel in
        # وثائقيات واكتشاف and Ushuaia TV directly under it (2nd),
        # ahead of higher-resolution documentary feeds.
        _doc_rank = {"animaux": 0, "ushuaia tv": 1}.get(_base(nm), 2)
        return (gr, g, _doc_rank, 0, 0, -p, nm.lower())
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
    if clean(e["name"]).lower() in {"sky cinema uno","sky primafila 3","sky primafila 8","sky primafila 15","sky primafila 16"}: continue  # fake/duplicate Sky feeds, frame-checked 2026-12-19
    if clean(e["name"]).lower() == "osn": continue  # OSN removed at his request 2026-12-08
    if clean(e["name"]).lower().startswith("pro cinema"): continue  # Pro Cinema deleted from أفلام at his request 2026-12-20, excluded forever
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
_retained_401 = 0
for ch, p, ok, err in results:
    if not ok:
        # Auth-gate retention (see PREV_OMXX above): a previously
        # published omxx channel that now only fails with HTTP 401 is
        # kept exactly as published, not deleted on probe evidence.
        if err == 401 and "omxx" in ch["url"] and _base(ch["name"]) not in SKY_OLD_OMXX_NAMES:
            prev = PREV_OMXX.get(ch["url"]) or PREV_OMXX_BY_NAME.get(clean(ch["name"]).lower())
            if prev:
                nm = clean(prev["name"])
                m = re.search(r'\|(\d{3,4})P\|', prev["name"])
                pp = int(m.group(1)) if m else 0
                k = nm.lower()
                if k not in kept:
                    kept[k] = (nm, prev["url"], pp, prev.get("logo") or ch.get("logo") or "")
                    RETAINED_GROUPS[prev["url"]] = prev.get("group") or classify_group(nm, prev["url"])
                    _retained_401 += 1
        continue
    nm = clean(ch["name"])
    if nm.lower() == "nat geo": nm = "Nat Geo Czech HD 1080"  # his naming: Czech feed, name carries the measured resolution
    if p >= 700 or (SPECIAL.search(nm) and p >= 500) or (SPECIAL.search(nm) and p == 0):
        k = nm.lower()
        if k not in kept or p > kept[k][2]:
            kept[k] = (nm, ch["url"], p, ch.get("logo") or "")
print("retained previous omxx on 401:", _retained_401)
kept = [r for r in kept.values() if r[0].lower() not in EXTRA_NAMES
        and not clean(r[0]).lower().startswith("pro cinema")]  # deleted 2026-12-20
print("kept tested:", len(kept))

# The public sources also removed every omxx row, so most previously
# published omxx channels no longer reach the candidate test at all.
# If a sample of the missing previously published omxx entries still
# answers HTTP 401 (auth gate, not a confirmed stoppage in Basra),
# restore those exact published entries; explicit exclusions and
# channels already kept/pinned under the same name are not duplicated.
_prev_exclude = SKY_EXCLUDE | SKY_OLD_OMXX_NAMES | CANAL_EXCLUDE | V_SPORT_EXCLUDE | DAZN_EXCLUDE | {"osn"}
_kept_names_now = {clean(r[0]).lower() for r in kept}
_kept_urls_now = {r[1] for r in kept}
_pinned_names_now = {clean(e["name"]).lower() for e in pinned}
_missing_prev = []
for _e in PREV_OMXX.values():
    _k = clean(_e["name"]).lower()
    if _k in _kept_names_now or _k in _pinned_names_now or _e["url"] in _kept_urls_now:
        continue
    if _k in _prev_exclude or _k.startswith("pro cinema"):
        continue
    _missing_prev.append(_e)
if _missing_prev:
    _gate_401 = False
    for _e in _missing_prev[:3]:
        _c, _p, _ok, _err = test(_e)
        print("previous omxx sample:", _e["name"], _err)
        if _err == 401:
            _gate_401 = True
            break
    if _gate_401:
        for _e in _missing_prev:
            _nm = clean(_e["name"])
            _m = re.search(r'\|(\d{3,4})P\|', _e["name"])
            _pp = int(_m.group(1)) if _m else 0
            kept.append((_nm, _e["url"], _pp, _e.get("logo") or ""))
            RETAINED_GROUPS[_e["url"]] = _e.get("group") or classify_group(_nm, _e["url"])
        print("restored previous omxx entries:", len(_missing_prev))
    else:
        print("previous omxx entries not restored (no 401 gate):", len(_missing_prev))

kept.sort(key=lambda r: group_sort_key(r[0], r[1], r[2]))
# Logo pinned 2026-12-19: empty logo made the group-logo fallback copy
# Ch4Teen Documentary's logo (pHpFGeg) onto Nat Geo Wild - duplicated/wrong.
WILD = ("Nat Geo Wild HD", "http://88.212.15.50/live/test_ngw/playlist.m3u8", 0, "https://upload.wikimedia.org/wikipedia/commons/thumb/2/27/National_Geographic_Wild_logo.svg/500px-National_Geographic_Wild_logo.svg.png")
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
    kept.append(("MBC Action", "http://edge02.cdn.omxx.net/live/ar/sa/mbc/mbc_action/index.m3u8", 1080, "https://i.imgur.com/OWZAghw.png"))
# beIN Sports 2 France (omxx, frame-verified real 2026-12-18: Man City match, beIN SPORTS 2 logo)
if not any("france" in n.lower() and "2" in n for n,_,_,_ in kept):
    kept.append(("beIN Sports 2 France", "http://edge02.cdn.omxx.net/live/ar/qa/bein/bein_sport_2_fr_hd/index.m3u8", 1080, "https://i.imgur.com/vUJZSvs.png"))
# Viasat Nature HD (iptv-org Czech feed, frame-verified 2026-12-18: VIASAT NATURE logo, 1920x1080)
if not any("viasat nature" in n.lower() for n,_,_,_ in kept):
    kept.append(("Viasat Nature", "http://88.212.15.50/live/test_viasat_nature_atk_tv/playlist.m3u8", 1080, "https://i.imgur.com/ousRqqD.png"))
# Animaux + Ushuaia TV PERMANENT (Hussein standing rule 2026-12-19; they
# vanished in the 2026-12-19 daily rebuild because they were only in the
# published m3u, not pinned here, and PICK did not match them in the full
# index). iptv-org FR feeds, frame-verified 2026-12-19: ANIMAUX and
# Ushuaia TV logos on screen, master playlist 1280x720. Force-included
# with logos so no daily rebuild can drop them silently.
# Hussein, 2026-12-23: redge Animaux not working on his TV in Basra.
# Same channel/content on omxx edge02 (frame-verified 2026-12-23,
# ANIMAUX logo, same dragonfly programme, 1280x720 h264) - force it.
kept = [r for r in kept if _base(r[0]) != "animaux"]
kept.append(("Animaux", "http://edge02.cdn.omxx.net/live/fr/fr/unit/animaux/index.m3u8", 720, "https://i.imgur.com/FM9FVAG.png"))
if not any("ushuaia" in n.lower() for n,_,_,_ in kept):
    kept.append(("Ushuaia TV", "https://r.eu.cdn-redge.media/livehls/oeu/mt/live/ushuaia/live.livx/playlist.m3u8", 720, "https://i.imgur.com/WjjlqbP.png"))
# Czech documentary feeds (Hussein, 2026-12-20: Czech instead of the
# Bulgarian documentary channels, keeping any Bulgarian channel not
# duplicated - all seven Bulgarian ones have a Czech equivalent below,
# so none are kept). iptv-org Czech (Antik) feeds, frame-verified
# 2026-12-20 with channel logos on screen, all measured 1920x1080
# (Nat Geo Wild + ID were only 576P as Bulgarian feeds). Czech-only
# additions: Viasat Explore, Viasat History, Spektrum, Love Nature
# (Viasat Nature above is already the Czech feed; Travel Channel CZ
# skipped, Travel Channel EMEA already in the list). Naming rule: no
# country name, only |1080P|HD suffix, capital P. Force-included in
# وثائقيات واكتشاف with logos; Arabic EPG from the published CZ guide
# in build_epg.py. The old WILD pin (same Czech Nat Geo Wild stream,
# untagged duplicate) is filtered out by URL/name below.
_CZ_DOCS = [
 ("National Geographic |1080P|HD", "http://88.212.15.50/live/test_ngc/playlist.m3u8", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/f/fc/Natgeologo.svg/960px-Natgeologo.svg.png"),
 ("Discovery Channel |1080P|HD", "http://88.212.15.50/live/test_discovery_hd_hevc/playlist.m3u8", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/f/f1/2019_Discovery_logo.svg/960px-2019_Discovery_logo.svg.png"),
 ("Animal Planet |1080P|HD", "http://88.212.15.50/live/test_animal_planet_hd_hevc/playlist.m3u8", 1080, "https://i.postimg.cc/pd0kmDgK/Animal-Planet-Logo-PNG12.png"),
 ("History |1080P|HD", "http://88.212.15.50/live/test_history/playlist.m3u8", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/0/01/History_%282021%29.svg/500px-History_%282021%29.svg.png"),
 ("H2 |1080P|HD", "http://88.212.15.50/live/test_h2/playlist.m3u8", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/c/c9/History2_logo_%282022%29.svg/960px-History2_logo_%282022%29.svg.png"),
 ("Nat Geo Wild |1080P|HD", "http://88.212.15.50/live/test_ngw/playlist.m3u8", 1080, "https://upload.wikimedia.org/wikipedia/commons/thumb/2/27/National_Geographic_Wild_logo.svg/960px-National_Geographic_Wild_logo.svg.png"),
 ("ID |1080P|HD", "http://88.212.15.50/live/test_id_hevc_atktv/playlist.m3u8", 1080, "https://static.wikia.nocookie.net/logopedia/images/2/21/Investigation_Discovery_%28No_Excuse_For_Abuse%29.svg/revision/latest?cb=20261123012003"),
 ("Viasat Explore |1080P|HD", "http://88.212.15.50/live/test_viasat_explore_atk_tv/playlist.m3u8", 1080, "https://i.imgur.com/DyT5pKB.png"),
 ("Viasat History |1080P|HD", "http://88.212.15.50/live/test_viasat_history_atk_tv/playlist.m3u8", 1080, "https://i.imgur.com/wRP9XA7.png"),
 ("Spektrum |1080P|HD", "http://88.212.15.50/live/test_spektrum/playlist.m3u8", 1080, "https://i.imgur.com/F5Uosum.png"),
 ("Love Nature |1080P|HD", "http://88.212.15.50/live/test_lovenature/playlist.m3u8", 1080, "https://tv.lovenature.com/wp-content/uploads/2024/10/LoveNature2024_Logo_full_colour-copy.png"),
]
_BG_DOC_URLS = {"http://213.91.179.28:8000/play/a0ct", "http://213.91.179.28:8000/play/a044",
 "http://213.91.179.28:8000/play/a05r", "http://213.91.179.28:8000/play/a0c1",
 "http://213.91.179.28:8000/play/a03r", "http://213.91.179.28:8000/play/a0cu",
 "http://213.91.179.28:8000/play/a0c0"}
_cz_urls = {u for _n, u, _p, _l in _CZ_DOCS}
_cz_names = {n.lower() for n, _u, _p, _l in _CZ_DOCS}
kept = [r for r in kept if r[1] not in _cz_urls and r[1] not in _BG_DOC_URLS
        and r[0].lower() not in _cz_names
        and not (re.match(r"nat geo wild( hd)?$", r[0].lower()))
        and not ("bulgaria" in r[0].lower() and re.search(r"nat geo|national geographic|discovery|animal planet|history", r[0], re.I))]
kept.extend(_CZ_DOCS)
# Polish Viasat documentary additions (Hussein approved 2026-12-20,
# frame-verified: viasat polsat HISTORY / viasat CLASSIC EXPLORE logos,
# 1920x1080 / 1280x720). Force-included in وثائقيات واكتشاف with logos;
# Arabic EPG from published PL1 guide in build_epg.py.
_PL_DOCS = [
 ("Polsat Viasat History |1080P|HD", "http://185.227.34.179:8080/polsat-viasat-history-hd/index.m3u8", 1080, "https://i.imgur.com/X16UGUf.png"),
 ("Viasat Explore Classic |720P|HD", "https://da9c49fa.wurl.com/master/f36d25e7e52f1ba8d7e56eb859c636563214f541/UmFrdXRlblRWLXBsX1ZpYXNhdEV4cGxvcmVfSExT/playlist.m3u8", 720, "https://images-0.rakuten.tv/storage/global-live-channel/translation/artwork/1f51bd5f-5c9a-486d-8720-800de7f73129-width200-quality90.jpeg"),
]
_pl_urls = {u for _n, u, _p, _l in _PL_DOCS}
_pl_names = {n.lower() for n, _u, _p, _l in _PL_DOCS}
kept = [r for r in kept if r[1] not in _pl_urls and r[0].lower() not in _pl_names]
kept.extend(_PL_DOCS)
# Curiosity Now + History Hit (Hussein approved 2026-12-22 after logo
# preview; logos shown first, Arabic EPG always). Public iptv-org
# feeds, frame-verified 2026-12-22 with channel logos on screen, both
# playlists measured 1920x1080. Force-included in وثائقيات واكتشاف
# with the previewed PNG logos; Arabic EPG in build_epg.py (Curiosity
# Now: epg.pw channel 465140, may be offset from stream at times;
# History Hit: Plex guide, matched stream exactly at check).
_NEW_DOCS = [
 ("Curiosity Now |1080P|HD", "https://eafbca58.wurl.com/master/319dc4325e352117ff2ba16d22f2fb8968990c39/U2VsZWN0VFZfQ3VyaW9zaXR5Tk9XVVNfSExT/playlist.m3u8", 1080, "https://i.imgur.com/gJ9eMaG.png"),
 ("History Hit |1080P|HD", "https://lds-timeline-rakuten.amagi.tv/playlist.m3u8", 1080, "https://i.imgur.com/ulHoqlP.png"),
]
_new_urls = {u for _n, u, _p, _l in _NEW_DOCS}
_new_names = {n.lower() for n, _u, _p, _l in _NEW_DOCS}
kept = [r for r in kept if r[1] not in _new_urls and r[0].lower() not in _new_names
        and _base(r[0]) not in {"curiosity now", "history hit"}]
kept.extend(_NEW_DOCS)
# INWILD (Hussein, 2026-12-22: best resolution, verified working,
# Arabic EPG). Insight TV wildlife documentary channel; best public
# feed measured 1920x1080 (no true-4K public feed: Samsung TV Plus
# IN/GB Amagi masters top out at 1080P, frame-verified 2026-12-22
# with INWILD logo on screen, Outback Vet matching its guide).
# Daily mechanism like Clarity: every build fetches the BuddyChewChew
# Samsung IN playlist (regenerated daily), resolves the jmp2.uk
# intermediary to the direct Amagi master and publishes ONLY the
# direct URL, verifying a real 1920x1080 variant; falls back to the
# verified static master. Official Samsung PNG logo; Arabic EPG from
# i.mjh.nz SamsungTVPlus in guide in build_epg.py.
# Hussein, 2026-12-23: Samsung IN beacon-style feed not working on
# his TV. Stirr playout is the same INWILD feed/timing (frame-verified
# INWILD logo, 1920x1080 h264) with clean relative variants and direct
# .ts segments, no beacon/ads placeholders. Arabic EPG unchanged
# (same schedule). Daily check below verifies 1080 variant exists.
# INWILD icon pinned (Hussein, 2026-12-23, approved from preview):
# original green INWILD logo (Insight TV), self-hosted high-res PNG,
# clearly visible on TiviMate's dark background; replaces the Samsung
# artwork. Logo only — stream/order/group/EPG unchanged.
INWILD_GREEN_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/inwild-original-green.png"
_INWILD_FALLBACK = ("INWILD |1080P|HD",
  "https://amg00861-amg00861c7-stirr-us-8227.playouts.now.amagi.tv/playlist.m3u8",
  INWILD_GREEN_LOGO)
def _inwild_channel():
    nm, fb, lg = _INWILD_FALLBACK
    try:
        master = fetch_text(fb)
        print("inwild stirr master 1080:", "1920x1080" in master)
    except Exception as ex:
        print("inwild stirr check fail, keeping pinned:", ex)
    return (nm, fb, 1080, lg)
_INWILD = _inwild_channel()
kept = [r for r in kept if r[1] != _INWILD[1]
        and _base(r[0]) != "inwild"]
kept.append(_INWILD)
# BBC Earth block (revised 2026-12-23 evening): Hussein reported the
# Samsung TV Plus Italy + Spain Amagi feeds do NOT work on his TV in
# Basra (the Samsung France Amagi feed failed earlier too), and asked
# to check confirmed sources, specifically the Czech one, and put the
# Czech feed in place of the Italian or Spanish one. Replacements:
# BBC Earth Czech + BBC Earth Hungary from the public iptv-org CZ/HU
# lists (Antik host 88.212.7.14, same family as the Czech documentary
# feeds already in this list -- NOT the Amagi EU host that failed).
# Evidence 2026-12-23: 13 playlist/segment polls over ~4.5 minutes,
# both 13/13 HTTP 200 with media sequence advancing every round and
# full segments downloading (no EOF/cutting like the earlier Czech
# rejection); frames show the BBC EARTH logo on screen; Czech measured
# 1920x1080 HEVC, Hungary 1920x1080 H264. Honest caveat: Czech and
# Hungary carry the SAME Central-Europe schedule/programmes at the
# same time (frame-identical scene; guides match), differing in audio
# language -- the different-programme feed in the block is BBC Earth
# US (kept third, unchanged; Hussein only reported Italy/Spain).
# Alternatives checked and rejected 2026-12-23: Samsung DE (same Amagi
# EU playout family as the failed IT/ES/FR), Pluto TV IT/DE/NO/SE/DK
# (720P max, jmp2.uk intermediary repeatedly EOF/RemoteDisconnected
# in probes, Pluto guide titles are generic "BBC Earth" only), and
# BBC Earth Middle East omxx (frame showed a "channel temporarily
# unavailable" slate). Daily mechanism: every build fetches the
# iptv-org CZ/HU country playlists (live M3U sources), extracts the
# current BBC Earth URL, verifies its playlist answers with segments,
# and falls back to the verified pinned URL below. US keeps the clean
# Amagi Vizio master verified daily for a 1920x1080 variant.
# Logo (Hussein, 2026-12-23, approved from preview): original white
# BBC Earth logo on a green background, self-hosted 1024x1024 PNG,
# pinned for ALL BBC Earth channels. Arabic EPG in build_epg.py:
# Czech from EPGShare CZ1 (BBC.Earth.CZ.cz), Hungary from HU1
# (BBC.Earth.hu), US from Samsung US guide. Force-pinned; any other
# BBC Earth copy is removed so exactly these three remain adjacent
# (Czech, Hungary, US by documentary sort) in وثائقيات واكتشاف.
BBC_EARTH_GREEN_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/bbc-earth-white-green.png"
_BBC_EARTH_FEEDS = [
 ("BBC Earth Czech |1080P|HD", "cz",
  "http://88.212.7.14/live/test_bbc_eartch_hevc/playlist.m3u8",
  BBC_EARTH_GREEN_LOGO),
 ("BBC Earth Hungary |1080P|HD", "hu",
  "http://88.212.7.14/live/bbce_hun/index.m3u8",
  BBC_EARTH_GREEN_LOGO),
 ("BBC Earth US |1080P|HD", "us",
  "https://amg00793-amg00793c6-vizio-us-2670.playouts.now.amagi.tv/playlist/amg00793-bbcstudios-bbcearthaall-vizious/playlist.m3u8",
  BBC_EARTH_GREEN_LOGO),
]
def _bbc_earth_channel(nm, cc, fb, lg):
    out = (nm, fb, 1080, lg)
    if cc == "us":
        # Samsung US resolves to mediatailor ads placeholders (clean
        # master 400); keep the verified clean Amagi Vizio master and
        # only verify daily that it still declares 1920x1080.
        try:
            master = fetch_text(fb)
            print("bbc earth us clean master 1080:", "1920x1080" in master)
        except Exception as ex:
            print("bbc earth us check fail, keeping pinned:", ex)
        return out
    try:
        txt = fetch_text(f"https://iptv-org.github.io/iptv/countries/{cc}.m3u")
        m = re.search(r"BBC Earth[^\n]*\n(?:#EXTVLCOPT:[^\n]*\n)?(https?://\S+)", txt)
        cand = m.group(1).strip() if m else fb
        pl = fetch_text(cand)
        if "#EXT-X-MEDIA-SEQUENCE" in pl and ".ts" in pl:
            out = (nm, cand, 1080, lg)
            print("bbc earth daily iptv-org feed:", nm, cand)
        else:
            print("bbc earth daily feed unverified, using fallback:", nm)
    except Exception as ex:
        print("bbc earth daily fetch fail, using verified fallback:", nm, ex)
    return out
_BBC_EARTH = [_bbc_earth_channel(*f) for f in _BBC_EARTH_FEEDS]
kept = [r for r in kept if not _base(r[0]).startswith("bbc earth")]
kept.extend(_BBC_EARTH)
# Love the Planet (Hussein, 2026-12-22: open in his Arabic list,
# find a working public source, Arabic EPG always). Love TV Channels
# nature/environment FAST channel; best public feed is the English
# Samsung TV Plus GB Amagi master, measured 1920x1080, frame-verified
# 2026-12-22 (penguins, "Love ThePlanet" logo on screen, programme
# matching its guide). DE/ES/IT feeds are geo-blocked (403) and not
# used. Daily mechanism like INWILD: every build fetches the
# BuddyChewChew Samsung GB playlist (regenerated daily), resolves the
# jmp2.uk intermediary to the direct Amagi master and publishes ONLY
# the direct URL, verifying a real 1920x1080 variant; falls back to
# the verified static master. Official Samsung PNG logo; Arabic EPG
# from i.mjh.nz SamsungTVPlus gb guide in build_epg.py.
_LTP_FALLBACK = ("Love the Planet |1080P|HD",
  "https://amg01821-lovetvchannels-lovetheplanetuksamsung-samsunguk-apopw.amagi.tv/playlist/amg01821-lovetvchannels-lovetheplanetuksamsung-samsunguk/playlist.m3u8",
  "https://tvpnlogopeu.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/GBBD500001F5_20250722T005724SQUARE.png")
def _ltp_channel():
    nm, fb, lg = _LTP_FALLBACK
    out = (nm, fb, 1080, lg)
    try:
        txt = fetch_text("https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/samsungtvplus_gb.m3u")
        m = re.search(r'tvg-id="GBBD500001F5"[^\n]*tvg-logo="([^"]+)"[^\n]*\n(https?://\S+)', txt)
        if m:
            logo, jmp = m.group(1), m.group(2).strip()
            req = urllib.request.Request(jmp, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                direct = resp.geturl().split("?")[0]
                master = resp.read().decode("utf-8", "ignore")
            if "1920x1080" in master and "jmp2.uk" not in direct:
                out = (nm, direct, 1080, logo or lg)
                print("love the planet daily direct:", nm, direct)
    except Exception as ex:
        print("love the planet daily fetch fail, using verified fallback:", ex)
    return out
_LTP = _ltp_channel()
kept = [r for r in kept if r[1] != _LTP[1]
        and _base(r[0]) not in {"love the planet", "love the planet de",
                                "love the planet es", "love the planet it"}]
kept.append(_LTP)
# Documentary+ (Hussein, 2026-12-22: add to documentaries, best
# resolution, verified working, Arabic EPG always). XTR documentary
# FAST channel; best public feed is the Samsung TV Plus US Akamai
# master, measured 1920x1080, frame-verified 2026-12-22 (US Capitol
# with "DOCUMENTARY+" logo on screen). Daily mechanism like Clarity:
# every build fetches the BuddyChewChew Samsung US playlist
# (regenerated daily), resolves the jmp2.uk intermediary to the
# direct Akamai master and publishes ONLY the direct URL (query kept:
# MediaTailor masters can 400 without it), verifying a real
# 1920x1080 variant; falls back to the verified static master.
# Official Samsung PNG logo; Arabic EPG from i.mjh.nz SamsungTVPlus
# us guide (id USAJ3504701A) in build_epg.py.
_DOCPLUS_FALLBACK = ("Documentary+ |1080P|HD",
  "https://pb-fsy6n7g7hw9gn.akamaized.net/v1/master/3722c60a815c199d9c0ef36c5b73da68a62b09d1/pb-fsy6n7g7hw9gn/playlist.m3u8?ads.ads_cdn=ak&ads.afsdk_params=%7BAFSDK_VALUE%7D&ads.app_domain=%7BAPP_DOMAIN%7D&ads.app_name=%7BAPP_NAME%7D&ads.cdn=ak&ads.device_did=%7BPSID%7D&ads.device_dnt=%7BTARGETOPT%7D&ads.privacy_values=%7BPRIVACY_VALUES%7D&ads.private1=%7BPRIVATE1%7D&ads.service_id=USAJ3504701A&ads.ssai_vendor=SSSLIVE&ads.us_privacy=%7BUS_PRIVACY%7D&pb_type=pb-fsy6n7g7hw9gn_akamai_mediatailor",
  "https://tvpnlogopus.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/USAJ3504701A_20260421T141824SQUARE.png")
def _docplus_channel():
    nm, fb, lg = _DOCPLUS_FALLBACK
    out = (nm, fb, 1080, lg)
    try:
        txt = fetch_text("https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/samsungtvplus_us.m3u")
        m = re.search(r'tvg-id="USAJ3504701A"[^\n]*tvg-logo="([^"]+)"[^\n]*\n(https?://\S+)', txt)
        if m:
            logo, jmp = m.group(1), m.group(2).strip()
            req = urllib.request.Request(jmp, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                direct = resp.geturl()
                master = resp.read().decode("utf-8", "ignore")
            if "1920x1080" in master and "jmp2.uk" not in direct:
                out = (nm, direct, 1080, logo or lg)
                print("documentary+ daily direct:", nm, direct)
    except Exception as ex:
        print("documentary+ daily fetch fail, using verified fallback:", ex)
    return out
_DOCPLUS = _docplus_channel()
kept = [r for r in kept if r[1] != _DOCPLUS[1]
        and _base(r[0]) != "documentary+"]
kept.append(_DOCPLUS)

# 4K Travel TV (Hussein, 2026-12-23: check it and add to travel or
# entertainment; placed in سفر وسياحة beside Travel Channel EMEA).
# FAST travel channel carried by Stirr/DistroTV; public playout is
# DistroScale's SoFast master. Frame-verified 2026-12-23 ("4K TRAVEL"
# logo on screen, casino/Macau travel content); master probed 3x 200
# and the top segment measured 1920x1080 h264 -- despite the name
# there is NO 2160 variant in the public feed, so the suffix is
# |1080P|HD. Daily mechanism like INWILD: every build fetches the
# SoFast master and verifies a real 1920x1080 variant; falls back to
# the verified pinned master. Logo: original yellow/white identity as
# seen on air, self-hosted 1024px transparent PNG (logos_map.json),
# clearly visible on TiviMate's dark background. EPG: no published
# guide found 2026-12-23 (Plex US + Samsung US guides checked, Stirr
# i.mjh.nz guide 404) -- pending id stamped in build_epg.py so a
# future guide auto-fills and translates to Arabic; nothing fabricated.
_4KTRAVEL_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/4k-travel-tv.png"
_4KTRAVEL_FALLBACK = ("4K Travel TV |1080P|HD",
  "https://streams2.sofast.tv/sofastplayout/33c31ac4-51fa-46ae-afd0-0d1fe5e60a80_0_HLS/master.m3u8",
  _4KTRAVEL_LOGO)
def _4ktravel_channel():
    nm, fb, lg = _4KTRAVEL_FALLBACK
    try:
        master = fetch_text(fb)
        print("4k travel sofast master 1080:", "1920x1080" in master)
    except Exception as ex:
        print("4k travel check fail, keeping pinned:", ex)
    return (nm, fb, 1080, lg)
_4KTRAVEL = _4ktravel_channel()
kept = [r for r in kept if r[1] != _4KTRAVEL[1]
        and _base(r[0]) != "4k travel tv"]
kept.append(_4KTRAVEL)

# Travelxp 4K (Hussein, 2026-12-23: add it at its original
# resolution, in سفر وسياحة). Checked 2026-12-23: NO public version
# is true 3840x2160 -- the official 4K HDR feed is paid-app/DRM and
# the Tata Sky Akamai 2160 feed is geo-blocked 403. Highest public
# feed is the Czech iptv-org feed (same host family as the Czech
# documentary channels), frame-verified 2026-12-23 ("travelxp 4K HDR"
# bug on screen, Finland programme credits), segment measured
# 2560x1440 h264 BT.2020 ~10 Mbps, playlist advancing and segments
# downloading repeatedly -- so the honest suffix is |1440P|HD, not
# 2160. (Czech HD sibling is 1920x1080, Samsung IN Amagi 1080
# geo-labelled, Wurl 720.) Daily mechanism: every build re-reads
# the iptv-org travel playlist for the current Travelxp 4K Czechia
# URL and verifies its playlist answers with segments; falls back
# to the verified pinned URL. Original white travelxp logo,
# self-hosted PNG (logos_map.json), visible on dark background.
# Arabic EPG in build_epg.py (Samsung IN Travelxp guide, translated;
# schedule may differ from the Czech feed). Insight TV flagship was
# checked the same day and NOT added: no true-2160/1080 public
# feed, only a stale Samsung UK Amagi 720 playout (programme date
# 2023-04-28, segments 403); INTRAVEL 1080 is a different channel.
_TRAVELXP_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/travelxp.png"
_TRAVELXP_FALLBACK = ("Travelxp 4K |1440P|HD",
  "http://88.212.7.14/live/travel_xp_4k/index.m3u8",
  _TRAVELXP_LOGO)
def _travelxp_channel():
    nm, fb, lg = _TRAVELXP_FALLBACK
    out = (nm, fb, 1440, lg)
    try:
        txt = fetch_text("https://iptv-org.github.io/iptv/categories/travel.m3u")
        m = re.search(r"Travelxp 4K Czechia[^\n]*\n(https?://\S+)", txt)
        if m:
            cand = m.group(1).strip()
            pl = fetch_text(cand)
            if ".ts" in pl:
                out = (nm, cand, 1440, lg)
                print("travelxp daily iptv-org feed:", cand)
            else:
                print("travelxp daily feed unverified, using fallback")
    except Exception as ex:
        print("travelxp daily fetch fail, using verified fallback:", ex)
    return out
_TRAVELXP = _travelxp_channel()
kept = [r for r in kept if r[1] != _TRAVELXP[1]
        and not _base(r[0]).startswith("travelxp")]
kept.append(_TRAVELXP)

# MagellanTV Now + WaterBear (Hussein, 2026-12-23: add only these
# two to وثائقيات واكتشاف, leave Love Pets out). Both are official
# FAST playouts on Amagi: MagellanTV Now via Samsung TV Plus AU,
# WaterBear via Samsung TV Plus UK. Frame-verified 2026-12-23
# (Magellan "M" bug over nature documentary; WaterBear logo over
# savanna matching its GB guide's Explore the Wildlife Kingdom),
# masters probed 3x 200, top segments measured 1920x1080 h264
# ~5 Mbps, so |1080P|HD. Daily mechanism like Travelxp: every
# build re-reads the iptv-org documentary playlist for the current
# Amagi URL and verifies a real 1920x1080 variant; falls back to
# the verified pinned master. Original logos self-hosted PNG
# (logos_map.json), clearly visible on TiviMate's dark background.
# Arabic EPG in build_epg.py: WaterBear Samsung GB guide
# GBBC300003UQ translated; MagellanTV Now has no published guide
# in the checked Samsung/Plex/Pluto guides (only its sibling
# MagellanTV Wildest, a different channel), so a stable pending
# id is stamped and auto-fills/translates if a guide appears --
# no programmes fabricated.
_MAGELLAN_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/magellantv-now.png"
_WATERBEAR_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/waterbear.png"
_DOC_FAST = [
 ("MagellanTV Now |1080P|HD", "MagellanTV Now",
  "https://amg00376-magellan-amg00376c5-samsung-au-1708.playouts.now.amagi.tv/playlist/amg00376-magellantv-magellantvnowww-samsungau/playlist.m3u8",
  _MAGELLAN_LOGO),
 ("WaterBear |1080P|HD", "WaterBear",
  "https://amg01415-waterbearnetwor-waterbear-samsunguk-1h0y8.amagi.tv/playlist/amg01415-waterbearnetwor-waterbear-samsunguk/playlist.m3u8",
  _WATERBEAR_LOGO),
]
def _doc_fast_channels():
    out = [(nm, fb, 1080, lg) for nm, _key, fb, lg in _DOC_FAST]
    try:
        txt = fetch_text("https://iptv-org.github.io/iptv/categories/documentary.m3u")
        for i, (nm, key, fb, lg) in enumerate(_DOC_FAST):
            m = re.search(re.escape(key) + r"[^\n]*\n(https?://\S+)", txt)
            if not m:
                print("doc fast daily feed missing, using fallback:", nm)
                continue
            cand = m.group(1).strip()
            master = fetch_text(cand)
            if "amagi.tv" in cand and "1920x1080" in master:
                out[i] = (nm, cand, 1080, lg)
                print("doc fast daily iptv-org feed:", nm, cand)
            else:
                print("doc fast daily feed unverified, using fallback:", nm)
    except Exception as ex:
        print("doc fast daily fetch fail, using verified fallbacks:", ex)
    return out
_DOC_FAST_KEPT = _doc_fast_channels()
_doc_fast_urls = {u for _n, u, _p, _l in _DOC_FAST_KEPT}
kept = [r for r in kept if r[1] not in _doc_fast_urls
        and _base(r[0]) not in {"magellantv now", "waterbear"}]
kept.extend(_DOC_FAST_KEPT)
# Terra Mater WILD (Hussein, 2026-12-27: "TerraMaster" British
# documentary channel missing, add to documentaries). English
# nature/wildlife FAST channel (Terra Mater Studios) on Samsung
# TV Plus UK, id GB700006X7. Frame-verified 2026-12-27 ("TERRA
# MATER WILD" bug on screen over goat herd, matching GB guide
# nature programmes); Wurl master probed 3x 200, top variant
# measured 1280x720 h264 ~3.0 Mbps (no 1080 variant in the public
# feed), so the honest suffix is |720P|HD. Daily mechanism like
# Love the Planet: every build fetches the BuddyChewChew Samsung
# GB playlist (regenerated daily), resolves the jmp2.uk
# intermediary to the direct Wurl master and publishes ONLY the
# direct URL, verifying a real 1280x720 variant; falls back to
# the verified static master. Official Samsung PNG logo; Arabic
# EPG from i.mjh.nz SamsungTVPlus gb guide (GB700006X7) in
# build_epg.py.
_TERRA_FALLBACK = ("Terra Mater WILD |720P|HD",
  "https://4de3fc84.wurl.com/master/f36d25e7e52f1ba8d7e56eb859c636563214f541/U2Ftc3VuZy1nYl9UZXJyYU1hdGVyV0lMREVOX0hMUw/playlist.m3u8",
  "https://tvpnlogopeu.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/GB700006X7_20260930T010853SQUARE.png")
def _terra_channel():
    nm, fb, lg = _TERRA_FALLBACK
    out = (nm, fb, 720, lg)
    try:
        txt = fetch_text("https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/samsungtvplus_gb.m3u")
        m = re.search(r'tvg-id="GB700006X7"[^\\n]*tvg-logo="([^"]+)"[^\\n]*\\n(https?://\\S+)', txt)
        if m:
            logo, jmp = m.group(1), m.group(2).strip()
            req = urllib.request.Request(jmp, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                direct = resp.geturl().split("?")[0]
                master = resp.read().decode("utf-8", "ignore")
            if "1280x720" in master and "jmp2.uk" not in direct:
                out = (nm, direct, 720, logo or lg)
                print("terra mater wild daily direct:", nm, direct)
    except Exception as ex:
        print("terra mater wild daily fetch fail, using verified fallback:", ex)
    return out
_TERRA = _terra_channel()
kept = [r for r in kept if r[1] != _TERRA[1]
        and _base(r[0]) not in {"terra mater wild", "terramaster"}]
kept.append(_TERRA)
# eLife selections (Hussein, 2026-12-27: add WITH Arabic guide,
# guide confirmed first). Frame-verified 2026-12-27:
# Star World Middle East omxx beIN feed 1280x720 (Star promo with
# KSA/UAE times on screen; Arabic guide via elCinema in build_epg.py
# -- the bein.com guide id for this name carries Bloomberg
# programmes, a wrong mapping, deliberately NOT used).
# Spacetoon Arabic official spacetoongo stream 720x576, Spacetoon
# logo + Arabic subtitles on screen; needs http-referrer
# https://spacetoon.com (emitted at output below); Arabic guide
# EPGShare AE1 en:.Spacetoon.ae.
# JimJam Czech Antik feed 1024x576, JimJam mascots on screen;
# Czech guide EPGShare CZ1 Jim.Jam.cz translated to Arabic; audio
# is the Czech feed's (no language tag in stream metadata).
# Fast&FunBox Antik feed 1920x1080, FAST&FUN BOX HD logo on
# screen; guide EPGShare LU1 FastandfunBox.lu translated to Arabic.
# QU4TRE Liege Media ("Liege 1") NOT added: official freecaster
# stream returned 403 with/without referrer and its official guide
# fetch was banned from here, so identity/guide could not be
# frame-confirmed; no substitute added.
_ELIFE_PICKS = [
 ("Star World Middle East |720P|HD",
  "http://edge02.cdn.omxx.net/live/ar/qa/bein/bein_star_world_hd/index.m3u8",
  720, "https://i.imgur.com/TD8d1eQ.png"),
 ("Spacetoon Arabic |576P|",
  "https://live-uae-next.spacetoongo.com/ST_MENA_NEXT/hls/r9p2hjipmw2kl.m3u8",
  576, "https://upload.wikimedia.org/wikipedia/en/2/2b/Spacetoon_logo.png"),
 ("JimJam |576P|",
  "http://88.212.15.50/live/test_jim_jam/playlist.m3u8",
  576, "https://i.imgur.com/ODhkYyx.png"),
 ("Fast&FunBox |1080P|HD",
  "https://dash3.antik.sk/live/test_fast_and_funbox_medium_atk/playlist.m3u8",
  1080, "https://i.imgur.com/a9ZtP17.png"),
]
_elife_urls = {u for _n, u, _p, _l in _ELIFE_PICKS}
kept = [r for r in kept if r[1] not in _elife_urls
        and _base(r[0]) not in {"star world middle east",
                                "spacetoon arabic", "spacetoon",
                                "jimjam", "fast&funbox"}]
kept.extend(_ELIFE_PICKS)
# Korean true-4K additions (Hussein approved 2026-12-22, condition:
# daily-updating + stable source). Samsung TV Plus KR channels,
# frame-verified 2026-12-22 (tvN Korean drama scene; SAMSUNG UHD
# "Curved Beauty" documentary matching its guide), masters measured
# 3840x2160 HEVC. Daily mechanism: every build fetches the
# BuddyChewChew Samsung KR playlist (regenerated daily 03:00 UTC),
# resolves the jmp2.uk intermediary to the direct Akamai/CloudFront
# master and publishes ONLY the direct URL (intermediary was
# intermittent); falls back to the last verified direct URL if the
# fetch/resolve/3840-check fails. PNG logos from Samsung; Arabic EPG
# from i.mjh.nz SamsungTVPlus kr guide in build_epg.py.
_KR4K_FALLBACK = {
 "KRBC4500001A5": ("tvN 4K |2160P|HD",
   "https://cc-tv2tyvkmf8099.akamaized.net/v1/master/3722c60a815c199d9c0ef36c5b73da68a62b09d1/cc-tv2tyvkmf8099/956f45fb_1285_428e_8da3_ce8c04579058/hls/playlist.m3u8",
   "https://tvpnlogopus.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/KRBC4500001A5_20260728T033458SQUARE.png"),
 "KRAH2201403A": ("SAMSUNG UHD |2160P|HD",
   "https://d2qi7qmhorbt6s.cloudfront.net/playable/UHD_DOCU_3/media.m3u8",
   "https://tvpnlogopus.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/KRAH2201403A_20260422T012851SQUARE.png"),
}
def _kr4k_channels():
    out = {cid: (nm, url, 2160, lg) for cid, (nm, url, lg) in _KR4K_FALLBACK.items()}
    try:
        txt = fetch_text("https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/samsungtvplus_kr.m3u")
        for cid, (nm, _fb, lg) in _KR4K_FALLBACK.items():
            m = re.search(r'tvg-id="' + cid + r'"[^\n]*tvg-logo="([^"]+)"[^\n]*\n(https?://\S+)', txt)
            if not m:
                continue
            logo, jmp = m.group(1), m.group(2).strip()
            req = urllib.request.Request(jmp, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                direct = resp.geturl().split("?")[0]
                master = resp.read().decode("utf-8", "ignore")
            if "3840x2160" in master and "jmp2.uk" not in direct:
                out[cid] = (nm, direct, 2160, logo or lg)
                print("kr4k daily direct:", nm, direct)
    except Exception as ex:
        print("kr4k daily fetch fail, using verified fallback:", ex)
    return list(out.values())
_KR4K = _kr4k_channels()
_kr_urls = {u for _n, u, _p, _l in _KR4K}
kept = [r for r in kept if r[1] not in _kr_urls
        and _base(r[0]) not in {"tvn 4k", "samsung uhd"}]
kept.extend(_KR4K)
# Ocean Vibes true-4K (Hussein approved 2026-12-22, condition: stable
# daily-updating source). Samsung TV Plus AT channel, frame-verified
# 2026-12-22 (coral-reef/lionfish frame matching its guide's
# "Coral Kingdoms"), master measured 3840x2160 HEVC ~11.6 Mbps.
# Same daily mechanism as the Korean pair: every build fetches the
# BuddyChewChew Samsung AT playlist (regenerated daily), resolves the
# jmp2.uk intermediary to the direct CloudFront master and publishes
# ONLY the direct URL; falls back to the last verified direct URL if
# the fetch/resolve/3840-check fails. PNG logo from Samsung; Arabic
# EPG from i.mjh.nz SamsungTVPlus at guide in build_epg.py.
# NOTE: unlike the Korean pair, this CloudFront master returns 400
# without its ads query string, so the direct URL keeps the query.
_OCEAN_FALLBACK = ("Ocean Vibes |2160P|HD",
  "https://d3etgtcmzwxcqj.cloudfront.net/v1/master/3722c60a815c199d9c0ef36c5b73da68a62b09d1/pb-p7uh16updm9eg/SONOS45.m3u8?ads.ads_cdn=cf&ads.app_domain=%7BAPP_DOMAIN%7D&ads.app_name=%7BAPP_NAME%7D&ads.cdn=cf&ads.consent=%7BTC_STRING%7D&ads.device_did=%7BPSID%7D&ads.device_dnt=%7BTARGETOPT%7D&ads.privacy_values=%7BPRIVACY_VALUES%7D&ads.private1=%7BPRIVATE1%7D&ads.service_id=AT2000008Q7&ads.ssai_vendor=SSSLIVE&pb_type=pb-p7uh16updm9eg_cloudfront_mediatailor",
  "https://tvpnlogopeu.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/AT2000008Q7_20260609T041745SQUARE.png")
def _ocean_channel():
    nm, fb, lg = _OCEAN_FALLBACK
    out = (nm, fb, 2160, lg)
    try:
        txt = fetch_text("https://raw.githubusercontent.com/BuddyChewChew/app-m3u-generator/main/playlists/samsungtvplus_at.m3u")
        m = re.search(r'tvg-id="AT2000008Q7"[^\n]*tvg-logo="([^"]+)"[^\n]*\n(https?://\S+)', txt)
        if m:
            logo, jmp = m.group(1), m.group(2).strip()
            req = urllib.request.Request(jmp, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                direct = resp.geturl()
                master = resp.read().decode("utf-8", "ignore")
            if "3840x2160" in master and "jmp2.uk" not in direct:
                out = (nm, direct, 2160, logo or lg)
                print("ocean daily direct:", nm, direct)
    except Exception as ex:
        print("ocean daily fetch fail, using verified fallback:", ex)
    return out
_OCEAN = _ocean_channel()
kept = [r for r in kept if r[1] != _OCEAN[1]
        and _base(r[0]) != "ocean vibes"]
kept.append(_OCEAN)
# Restored true-4K channels (Hussein, 2026-12-22): these were reported
# as already present but were missing from the live Arabic list (only
# beIN 4K was there; Love Nature was the separate 1080P Czech feed).
# Public iptv-org/Samsung/Telewebion masters re-measured 2026-12-22,
# each containing a real 3840x2160 variant. Force-included exactly
# once with PNG logos; Arabic EPG in build_epg.py (Samsung US guide
# for Love Nature 4K/Clarity 4K/Bloomberg TV+ UHD; Telewebion guide
# for IRIB Faratar UHD, Persian titles translated to Arabic).
# Clarity 4K fix (Hussein, 2026-12-22 evening: not playing on his TV,
# no guide showing). The static Akamai origin master and the Arabic
# EPG both verified live from here (frame: kangaroos + clarity 4K
# logo, matching the guide's Australia programme; 3840x2160 HEVC),
# so publish the official Samsung TV Plus US playback route instead:
# every build fetches the BuddyChewChew Samsung US playlist
# (regenerated daily), resolves the jmp2.uk intermediary to the
# direct Akamai master and publishes ONLY the direct URL (query kept:
# this master returns 400 without it, like Ocean Vibes), verifying a
# real 3840x2160 variant; falls back to the verified static master.
# Official Samsung PNG logo (the old imgur logo was rate-limited 429).
_CLARITY_FALLBACK = ("Clarity 4K |2160P|HD",
  "https://pb-qyrvophnifz47.akamaized.net/Clarity_4K.m3u8",
  "https://tvpnlogopus.samsungcloud.tv/platform/image/sourcelogo/vc/00/02/34/USBA3800005NI_20260721T032814SQUARE.png")
def _clarity_channel():
    # Hussein, 2026-12-23: checked every Samsung TV Plus country list
    # (BuddyChewChew AT/CA/CH/DE/ES/FR/GB/IN/IT/KR/US + i.mjh.nz
    # all.xml): Clarity 4K exists ONLY in the US lineup
    # (USBA3800005NI); iptv-org tags the same Akamai master
    # [Geo-blocked]. Clean origin master also failed on his TV
    # (3rd failure), so publish Samsung's own global playback route
    # sis-global.prod.samsungtv.plus WITHOUT the ad-placeholder
    # query: it redirects to a clean mediatailor master, frame-
    # verified 2026-12-23 (safari sunset, clarity 4K logo, matching
    # Arabic EPG), real 3840x2160 HEVC. On-TV verdict pending; if
    # this also fails the Akamai host itself is blocked in Iraq and
    # no public alternative exists in any country.
    nm, fb, lg = _CLARITY_FALLBACK
    sis = "https://sis-global.prod.samsungtv.plus/v1/tvpprd/sc-yy3yq4g4n42ia.m3u8"
    try:
        master = fetch_text(sis)
        if "3840x2160" in master:
            print("clarity sis-global 2160: True")
            return (nm, sis, 2160, lg)
        print("clarity sis-global no 2160, fallback")
    except Exception as ex:
        print("clarity sis-global fail, fallback:", ex)
    return (nm, fb, 2160, lg)
_TRUE4K = [
 ("Love Nature 4K |2160P|HD", "https://pb-ehs1glsha1juy.akamaized.net/Love_Nature_4K.m3u8", 2160, "https://tv.lovenature.com/wp-content/uploads/2024/10/LoveNature2024_Logo_full_colour-copy.png"),
 _clarity_channel(),
 ("Bloomberg TV+ UHD |2160P|HD", "https://d8975dc3.wurl.com/master/f36d25e7e52f1ba8d7e56eb859c636563214f541/U2Ftc3VuZy1nYl9CbG9vbWJlcmdUVlBsdXNfSExT/playlist.m3u8", 2160, "https://i.imgur.com/OuogLHx.png"),
 ("IRIB Faratar UHD |2160P|HD", "https://ncdn.telewebion.ir/faratar/live/playlist.m3u8", 2160, "https://upload.wikimedia.org/wikipedia/commons/thumb/f/fd/IRIB_FARATAR_UHD.png/960px-IRIB_FARATAR_UHD.png"),
]
_true4k_urls = {u for _n, u, _p, _l in _TRUE4K}
kept = [r for r in kept if r[1] not in _true4k_urls
        and _base(r[0]) not in {"love nature 4k", "clarity 4k",
                                "bloomberg tv+ uhd", "bloomberg tv +",
                                "irib faratar uhd", "irib uhd"}]
kept.extend(_TRUE4K)
# Swiss additions (Hussein, 2026-12-20): Carac 1 (French films,
# iptv-org CH Infomaniak feed) -> أفلام; SRF zwei (live sport) and
# blue Zoom D (football), omxx CH feeds -> رياضة. All frame-verified
# 2026-12-20 with channel logos on screen, playlists measured
# 1920x1080. Force-included with PNG logos (verified 200 image/png);
# Arabic EPG from the published CH1 guide in build_epg.py.
# SRF info NOT added: German news/documentaries, lower value for him
# than the documentary channels he already has.
_CH_CHANNELS = [
 ("Carac 1 |1080P|HD", "https://edge13.vedge.infomaniak.com/livecast/ik:event/manifest.m3u8", 1080, "https://i.imgur.com/TSc35U6.png"),
 ("SRF zwei |1080P|HD", "http://edge02.cdn.omxx.net/live/ch/ch/unit/srf_zwei/index.m3u8", 1080, "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/switzerland/srf-zwei-ch.png"),
 ("blue Zoom D |1080P|HD", "http://edge02.cdn.omxx.net/live/ch/ch/unit/blue_zoom/index.m3u8", 1080, "https://services.sg101.prd.sctv.ch/content/images/tv/channel/c1a69c87-3920-3200-7048-4ea5d91389cc_W90.png"),
]
_ch_urls = {u for _n, u, _p, _l in _CH_CHANNELS}
_ch_names = {n.lower() for n, _u, _p, _l in _CH_CHANNELS}
kept = [r for r in kept if r[1] not in _ch_urls and r[0].lower() not in _ch_names
        and _base(r[0]) not in {"carac 1", "srf zwei", "blue zoom d", "blue zoom"}]
kept.extend(_CH_CHANNELS)
# SKY Italie pinned set: replace any scattered Sky copies with the exact
# ordered box; future new Sky channels from the pool stay and sort into
# their section automatically.
kept = [r for r in kept if _base(r[0]) not in SKY_ORDER and _base(r[0]) not in SKY_EXCLUDE]
_sky_old_candidates = [
    {"name": _nm,
     "url": f"http://edge02.cdn.omxx.net/live/it/it/unit/{_slug}/index.m3u8",
     "p": _p, "logo": _lg}
    for _nm, _slug, _p, _lg in SKY_ITALIE
]
with ThreadPoolExecutor(max_workers=13) as _ex:
    _sky_old_results = list(_ex.map(test, _sky_old_candidates))
_sky_old_kept = 0
for _ch, _measured_p, _ok, _err in _sky_old_results:
    if _ok:
        kept.append((_ch["name"], _ch["url"], _ch["p"], _ch["logo"]))
        _sky_old_kept += 1
    else:
        print("old Sky Italie omitted while stopped:", _ch["name"], _err)
print("old Sky Italie working and kept:", _sky_old_kept, "/", len(SKY_ITALIE))
# CANAL+ pinned set: exact ordered box; future new Canal+ channels from
# the pool stay and sort after the pinned channels automatically,
# except verified-dead ones in CANAL_EXCLUDE.
kept = [r for r in kept if _base(r[0]) not in CANAL_ORDER and _base(r[0]) not in CANAL_EXCLUDE]
kept.extend(CANAL_PLUS)
# V Sport pinned set: exact ordered box; future new V Sport channels
# from the pool stay and sort after the pinned channels automatically,
# except the fake-identity Ultra HD feed in V_SPORT_EXCLUDE.
kept = [r for r in kept if _base(r[0]) not in V_SPORT_ORDER and _base(r[0]) not in V_SPORT_EXCLUDE]
kept.extend(V_SPORT)
# DAZN pinned set: exact ordered box, Spanish first; pool duplicates
# and verified-not-working FAST+/Lite/Rise excluded.
kept = [r for r in kept if _base(r[0]) not in DAZN_ORDER and _base(r[0]) not in DAZN_EXCLUDE
        and r[1] not in {u for _n, u, _p, _l in DAZN}]
kept.extend(DAZN)
# beIN 4K (Hussein approved 2026-12-22): move from entertainment beIN
# to FIRST in beIN Sports. Frame-verified true 3840x2160 HEVC with
# beIN 4K logo on screen; keep the existing PNG logo and Arabic EPG
# alias in build_epg.py ("bein 4k" -> 4k_DIGITAL_Mono_AR.bein).
# Force-included exactly once so a daily rebuild cannot drop it or
# duplicate it back into the beIN group. Note: at approval time its
# content was looping an old match vs the guide (like Sky Sport Uno).
_BEIN_4K = ("beIN 4K |2160P|HD",
            "http://edge02.cdn.omxx.net/live/ar/qa/bein/bein_4k_hdr/index.m3u8",
            2160, "https://i.imgur.com/TTxh9tZ.png")
kept = [r for r in kept if _base(r[0]) != "bein 4k" and r[1] != _BEIN_4K[1]]
kept.append(_BEIN_4K)
# Logo rule (2026-12-19): every channel, especially any newly added one,
# must carry its logo icon. Fill any missing logo from the source pool by
# normalized name; the group-logo fallback at output is only a last resort.
_logo_by_name = {}
for _e in pool.values():
    if _e.get("logo"):
        _logo_by_name.setdefault(clean(_e["name"]).lower(), _e["logo"])
kept = [(nm, url, p, logo or _logo_by_name.get(clean(nm).lower(), "")) for nm, url, p, logo in kept]
kept = [(nm, SHAHID[nm.lower()][0], SHAHID[nm.lower()][1], logo) if nm.lower() in SHAHID else (nm, url, p, logo) for nm, url, p, logo in kept]
# beIN Sports Turkey icons pinned 2026-12-20 at Hussein's order: source
# logos for Turk 1/2 are SVG, which TiviMate may not render; use the same
# official logos as PNG renders so the icons actually display.
BEIN_TURK_LOGOS = {
 "bein sports 1 turk": "https://static.wikia.nocookie.net/logopedia/images/2/27/BeinSports1.svg/revision/latest/scale-to-width-down/512?cb=20230910184457&format=png",
 "bein sports 2 turk": "https://static.wikia.nocookie.net/logopedia/images/4/40/BeinSports2.svg/revision/latest/scale-to-width-down/512?cb=20230910185720&format=png",
 "bein sports 3 turk": "https://static.wikia.nocookie.net/logopedia/images/5/53/BeIN_Sports_3_2017_Rectangle.png/revision/latest/scale-to-width-down/512?cb=20251213114000&format=png",
}
kept = [(nm, url, p, BEIN_TURK_LOGOS.get(clean(nm).lower(), logo)) for nm, url, p, logo in kept]
# BBC Earth icon pinned (Hussein, 2026-12-23, approved from preview
# after asking to see it first): original white BBC Earth logo on a
# green background like the original identity, self-hosted 1024x1024
# PNG, clearly visible on TiviMate's dark background. Applied to both
# pinned channels (Czech/Hungary/US); same logo, distinguished by name.
BBC_EARTH_LOGO = "https://raw.githubusercontent.com/albazaztariq-maker/arabic-list/main/logos/bbc-earth-white-green.png"
kept = [(nm, url, p, BBC_EARTH_LOGO if clean(nm).lower().startswith("bbc earth")
         else logo) for nm, url, p, logo in kept]
# INWILD icon pinned (Hussein, 2026-12-23, approved from preview):
# original green logo, self-hosted PNG. Logo only.
kept = [(nm, url, p, INWILD_GREEN_LOGO if clean(nm).lower() == "inwild"
         else logo) for nm, url, p, logo in kept]
# Discovery Channel icon pinned 2026-12-20 at Hussein's report: source
# logo is solid black on transparent, invisible on TiviMate's dark
# background. Use the white Discovery logo PNG so it displays.
DISCOVERY_LOGO = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/countries/united-states/discovery-channel-us.png"
kept = [(nm, url, p, DISCOVERY_LOGO if clean(nm).lower().startswith("discovery channel") else logo) for nm, url, p, logo in kept]
kept.sort(key=lambda r: group_sort_key(r[0], r[1], r[2]))
PIN_OVERRIDE = {
 "rotana cinema egypt": "https://shls-rotanacinema-egy-prod-dub.shahid.net/out/v1/c39c0ecbcbdb46e890e91106776397a8/index.m3u8",
 "rotana khalijia": "https://shls-rotanakhalijia-prod-dub.shahid.net/out/v1/a639fd49db684f1b8c063d398101a888/index.m3u8",
}

def _base(nm):
    nm = re.sub(r"\s*\|\d{3,4}P\|(HD)?\s*$", "", nm)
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
_unmeasured = [r for r in kept if not r[2]]
if _unmeasured:
    with ThreadPoolExecutor(max_workers=15) as _ex:
        _probed = list(_ex.map(lambda r: probe_p(r[1]), _unmeasured))
    _pmap = {r[1]: pp for r, pp in zip(_unmeasured, _probed)}
    kept = [(nm, url, p or _pmap.get(url, 0), logo) for nm, url, p, logo in kept]
# Per-channel playback headers (Hussein, 2026-12-27): Spacetoon's
# official stream only plays with its site as referrer; emit both
# the EXTINF attribute and EXTVLCOPT so TiviMate/SHIELD TV send it.
_CHANNEL_REFERRER = {"spacetoon arabic": "https://spacetoon.com"}
for nm, url, p, logo in kept:
    la = f' tvg-logo="{logo}"' if logo else ''
    _ref = _CHANNEL_REFERRER.get(_base(nm))
    _ra = f' http-referrer="{_ref}"' if _ref else ''
    out.append(f'#EXTINF:-1{la}{_ra} group-title="{classify_group(nm, url)}",{fmt_name(nm, p)}')
    if _ref: out.append(f'#EXTVLCOPT:http-referrer={_ref}')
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
    disp = fmt_name(nm)
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, u)}",{disp}')
    out.append(u)
FAMILY_EXTRA = [
 ("Asharq Documentary (1080p)", "https://svs.itworkscdn.net/asharqdocumentarylive/asharqdocumentary.smil/playlist_dvr.m3u8", "https://i.imgur.com/v6VsFEt.png"),
]
for nm, u, lg in FAMILY_EXTRA:
    if re.sub(r"\s*\(\d{3,4}p\)\s*$", "", nm).lower() in _kept_names: continue
    la = f' tvg-logo="{lg}"' if lg else ''
    disp = fmt_name(nm)
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, u)}",{disp}')
    out.append(u)
for nm, u, ref in EXTRA_PINS:
    attr = f' http-referrer="{ref}"' if ref else ''
    out.append(f'#EXTINF:-1{attr} group-title="رياضية كردية",{fmt_name(nm, probe_p(u, ref=ref or None))}')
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
    out.append(f'#EXTINF:-1{la} group-title="{classify_group(nm, u)}",{fmt_name(nm, probe_p(u))}')
    out.append(u)
for nm, u, lg in MBC_DEAD:
    _k = re.sub(r"\s*(hd\s*)?\d{3,4}\s*$", "", nm.lower())
    if _k in _kept_names: continue
    la = f' tvg-logo="{lg}"' if lg else ''
    out.append(f'#EXTINF:-1{la} group-title="قنوات للتجربة على التلفزيون",{fmt_name(nm)}')
    out.append(u)
for e in pinned:
    _lg = e.get("logo")
    _la = f' tvg-logo="{_lg}"' if _lg else ''
    _fu = PIN_OVERRIDE.get(clean(e["name"]).lower(), e["url"])
    out.append(f'#EXTINF:-1{_la} group-title="{classify_group(clean(e['name']), _fu) if ("shahid.net" in _fu or "edgenextcdn.net" in _fu) else "قنوات للتجربة على التلفزيون"}",{fmt_name(clean(e["name"]), probe_p(_fu, e.get("ua"), e.get("ref")))}')
    out.append(_fu)
# group-logo must be the channel's OWN logo, never the first logo of its
# group (that copied Ch4Teen Documentary's logo onto Nat Geo Wild).
_glogos = {}
for _l in out:
    _g = re.search(r'group-title="([^"]*)"', _l); _lg = re.search(r'tvg-logo="([^"]*)"', _l)
    if _g and _lg and _g.group(1) not in _glogos: _glogos[_g.group(1)] = _lg.group(1)
_fixed = []
for _l in out:
    if _l.startswith("#EXTINF"):
        _g = re.search(r'group-title="([^"]*)"', _l)
        _lg = re.search(r'tvg-logo="([^"]*)"', _l)
        if _g and _g.group(1) in _glogos:
            if not _lg:
                _l = _l.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-logo="{_glogos[_g.group(1)]}"')
                _lg = re.search(r'tvg-logo="([^"]*)"', _l)
            if "group-logo=" not in _l:
                _l = _l.replace("group-title=", f'group-logo="{_lg.group(1)}" group-title=')
    _fixed.append(_l)
out = _fixed
out = [re.sub(r'(tvg-logo|group-logo)="([^"]*)"', lambda m: f'{m.group(1)}="{png_logo(m.group(2))}"', _l) if _l.startswith("#EXTINF") else _l for _l in out]
open(OUT, "w").write("\n".join(out) + "\n")
print("wrote", OUT, "total:", len(kept) + len(pinned))
