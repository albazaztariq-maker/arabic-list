# -*- coding: utf-8 -*-
"""Build a unified XMLTV EPG for arabic-all.m3u from public EPGShare guides.

STANDING RULE (Hussein, 2026-12-19): Animaux + Ushuaia TV are permanently
in وثائقيات واكتشاف; their EPG (now, next, upcoming; titles + descriptions)
is always translated to Arabic with priority. ANY new channel added to the
list automatically gets the same treatment: matched to a published guide
(alias added here when needed), now/next translated first, then upcoming,
and it must carry its logo icon in the playlist (build_arabic.py).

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
    # BBC Earth Hungary (2026-12-23, Arabic EPG always): EPGShare HU1
    # guide, id BBC.Earth.hu verified with real programmes matching
    # the Antik feed (same Central-Europe schedule as Czech).
    "https://epgshare01.online/epgshare01/epg_ripper_HU1.xml.gz",
    "https://epg.pw/xmltv/epg_DE.xml",
    "https://epgshare01.online/epgshare01/epg_ripper_BEIN1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_FR1.xml.gz",
    # 2026-12-19 expansion: kids/food/lifestyle/music/i24 guides
    "https://epgshare01.online/epgshare01/epg_ripper_UK1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_IT1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_PT1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_IL1.xml.gz",
    "https://epgshare01.online/epgshare01/epg_ripper_SE1.xml.gz",  # Kanal 5/9 Sweden
    "https://epgshare01.online/epgshare01/epg_ripper_PL1.xml.gz",  # Polsat Viasat PL docs
    "https://epgshare01.online/epgshare01/epg_ripper_CH1.xml.gz",  # Swiss Carac/SRF/blue Zoom
    # OSN official schedule via iptv-org osn.com grabber (rebuilt 12h)
    "https://raw.githubusercontent.com/bknbauer/amwaj-epg/main/osn.com.xml",
    # beIN entertainment (Drama/Movies/Series/Gourmet) via bein.com grabber
    "https://raw.githubusercontent.com/bknbauer/amwaj-epg/main/bein.com.xml",
    # Curiosity Now + History Hit (Hussein approved 2026-12-22, Arabic
    # EPG always): epg.pw single-channel guide (id 465140, ~26-27
    # programmes/day; schedule may be offset from the stream at times)
    # and Plex US guide (History Hit id verified, 55 programmes,
    # matched the stream exactly at check).
    "https://epg.pw/api/epg.xml?channel_id=465140",
    "https://i.mjh.nz/Plex/us.xml.gz",
    # Korean true-4K (Hussein approved 2026-12-22, Arabic EPG always):
    # Samsung TV Plus KR guide, ids verified with programmes
    # (SAMSUNG UHD documentary + tvN 4K drama, Korean titles/descs
    # machine-translated to Arabic now/next/upcoming).
    "https://i.mjh.nz/SamsungTVPlus/kr.xml.gz",
    # Ocean Vibes true-4K (Hussein approved 2026-12-22, Arabic EPG
    # always): Samsung TV Plus AT guide, id AT2000008Q7 verified with
    # real programmes ("Coral Kingdoms" etc.), titles/descs machine-
    # translated to Arabic now/next/upcoming.
    "https://i.mjh.nz/SamsungTVPlus/at.xml.gz",
    # Restored true-4K (Hussein, 2026-12-22, Arabic EPG always):
    # Samsung TV Plus US guide carries Love Nature 4K, Clarity 4K and
    # Bloomberg TV+ with real programmes; Telewebion guide carries
    # IRIB Faratar UHD (Persian titles translated to Arabic below).
    "https://i.mjh.nz/SamsungTVPlus/us.xml.gz",
    "https://raw.githubusercontent.com/Samhouston010/persiana-tv-epg/main/irib.xml",
    # INWILD (Hussein, 2026-12-22, Arabic EPG always): Samsung TV Plus
    # IN guide, id INBA4900007JX verified with real programmes
    # (Outback Vet etc. matching the stream), titles/descs machine-
    # translated to Arabic now/next/upcoming.
    "https://i.mjh.nz/SamsungTVPlus/in.xml.gz",
    # Love the Planet (Hussein, 2026-12-22, Arabic EPG always):
    # Samsung TV Plus GB guide, id GBBD500001F5 verified with real
    # programmes matching the stream (Caracal, The Lone Cat Society).
    "https://i.mjh.nz/SamsungTVPlus/gb.xml.gz",
    # DAZN box (Hussein, 2026-12-22, Arabic EPG always, Spanish
    # first): EPGShare ES1 carries DAZN 1/3/F1 Spain with real
    # programmes; IT1 above carries Zona DAZN (DAZN.1.it.it, matched
    # the stream); Pluto CA/GB/FR/DE guides carry DAZN TV / Ringside
    # / Combat (FR guide names it Ringside) / Darts / Heldinnen.
    "https://epgshare01.online/epgshare01/epg_ripper_ES1.xml.gz",
    "https://i.mjh.nz/PlutoTV/ca.xml.gz",
    "https://i.mjh.nz/PlutoTV/gb.xml.gz",
    "https://i.mjh.nz/PlutoTV/fr.xml.gz",
    "https://i.mjh.nz/PlutoTV/de.xml.gz",
    # Samsung TV Plus ES/IT guides retained for name matching of other
    # channels; BBC Earth Spain/Italy themselves were removed
    # 2026-12-23 evening (Amagi feeds did not work on Hussein's TV)
    # and replaced by Czech (CZ1 above) + Hungary (HU1 above).
    "https://i.mjh.nz/SamsungTVPlus/es.xml.gz",
    "https://i.mjh.nz/SamsungTVPlus/it.xml.gz",
    # Fast&FunBox (Hussein, 2026-12-27, Arabic guide always):
    # EPGShare LU1 carries FastandfunBox.lu with real current
    # programmes; titles translated to Arabic now/next/upcoming.
    "https://epgshare01.online/epgshare01/epg_ripper_LU1.xml.gz",
    # Star World Middle East (Hussein, 2026-12-27): elCinema's
    # published Star World guide (channel 1329), scraped by
    # fetch_elcinema_star_world() below. The bein.com guide id
    # StarWorldMiddleEast.ae@SD carries Bloomberg programmes (wrong
    # mapping, verified 2026-12-27) and must NOT be used for it.
    "elcinema:star-world",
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
    "nat geo wild": "National.Geographic.Wild.cz",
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
    # BBC Earth Czech + Hungary (2026-12-23 evening, replacing the
    # non-working Samsung Italy/Spain Amagi feeds at Hussein's order;
    # Czech guide BBC.Earth.CZ.cz in CZ1, Hungary BBC.Earth.hu in HU1,
    # both verified with real programmes matching their feeds)
    "bbc earth czech": "BBC.Earth.CZ.cz",
    "bbc earth hungary": "BBC.Earth.hu",
    # BBC Earth US (2026-12-23, Samsung TV Plus US guide above;
    # schedule verified matching the Amagi Vizio US feed)
    "bbc earth us": "USBD1700001RW",
    "investigation discovery europe": "Discovery.Investigation.fr",
    "nat geo middle east": "National.Geographic.HD.cz",
    "nat geo wild middle east": "National.Geographic.Wild.cz",
    "viasat nature": "Viasat.Nature.cz",
    "animaux": "Animaux.fr",
    "ushuaia": "Ushuaia.TV.fr",
    # Czech documentary feeds (2026-12-20, replacing the Bulgarian
    # ones; names carry |1080P|HD per Hussein's naming rule, norm()
    # strips the suffix): matched to the published CZ guide (CZ1),
    # translated to Arabic now/next/upcoming.
    "nat geo": "National.Geographic.HD.cz",
    "discovery": "Discovery.Channel.cz",
    "animal planet": "Animal.Planet.cz",
    "history": "History.Channel.cz",
    "h2": "History2.cz",
    "id": "ID.cz",
    "viasat explore": "Viasat.Explore.cz",
    "viasat history": "Viasat.History.cz",
    "spektrum": "Spektrum.cz",
    "love nature": "Love.Nature.cz",
    # Polish Viasat documentary additions (2026-12-20, PL1 guide)
    "polsat viasat history": "Polsat.Viasat.History.HD.pl",
    "viasat explore classic": "Polsat.Viasat.Explore.HD.pl",
    # Curiosity Now + History Hit (2026-12-22, Arabic EPG always)
    "curiosity now": "465140",
    "history hit": "6a1610bebdf296985fd95603-5f74cf83ffbe690040689f50",
    # Korean true-4K (2026-12-22, Samsung TV Plus KR guide)
    "tvn 4k": "KRBC4500001A5",
    "samsung uhd": "KRAH2201403A",
    # Ocean Vibes true-4K (2026-12-22, Samsung TV Plus AT guide)
    "ocean vibes": "AT2000008Q7",
    # Restored true-4K (2026-12-22, Samsung US + Telewebion guides)
    "love nature 4k": "USBA3400003IP",
    "clarity 4k": "USBA3800005NI",
    "bloomberg uhd": "USAJ3400011A8",
    "irib faratar uhd": "IRIB1.ir",
    # INWILD (2026-12-22, Samsung TV Plus IN guide)
    "inwild": "INBA4900007JX",
    # Love the Planet (2026-12-22, Samsung TV Plus GB guide)
    "love the planet": "GBBD500001F5",
    # Documentary+ (2026-12-22, Samsung TV Plus US guide; norm()
    # strips the "+" so the key is plain "documentary")
    "documentary": "USAJ3504701A",
    # 4K Travel TV (2026-12-23): no published guide found (Plex US +
    # Samsung US checked, Stirr i.mjh.nz guide 404); alias + pending
    # id below auto-activate and translate to Arabic if a guide in
    # SOURCES starts publishing it. No programmes fabricated.
    "4k travel": "4K.Travel.TV.us",
    # Travelxp 4K (Hussein, 2026-12-23, Arabic EPG always): Samsung
    # TV Plus IN guide above carries Travelxp HD id IN300000210 with
    # real programmes (13 at check); titles machine-translated to
    # Arabic now/next/upcoming. The pinned stream is the Czech
    # 2560x1440 feed, so its schedule may differ from this guide.
    "travelxp 4k": "IN300000210",
    # MagellanTV Now + WaterBear (Hussein, 2026-12-23, Arabic EPG
    # always; Love Pets deliberately not added). WaterBear: Samsung
    # TV Plus GB guide above, id GBBC300003UQ verified with real
    # programmes matching the Samsung UK Amagi stream (Explore the
    # Wildlife Kingdom on air at check), translated to Arabic
    # now/next/upcoming. MagellanTV Now: no published guide in the
    # checked Samsung all/US/CA/GB/DE, Plex US or Pluto US guides
    # (only sibling MagellanTV Wildest, a different channel), so
    # the alias + pending id below auto-activate and translate if
    # a guide in SOURCES starts publishing it. Nothing fabricated.
    "waterbear": "GBBC300003UQ",
    "magellantv now": "MagellanTVNow.us",
    # Terra Mater WILD (Hussein, 2026-12-27, Arabic EPG always):
    # Samsung TV Plus GB guide above, id GB700006X7 verified with
    # real programmes (Next to Nature, Wild Winners) matching the
    # Samsung UK Wurl stream frame-checked the same day; titles/
    # descs machine-translated to Arabic now/next/upcoming.
    "terra mater wild": "GB700006X7",
    # eLife selections (Hussein, 2026-12-27, Arabic guide confirmed
    # first): Star World via elCinema scrape below; Spacetoon AE1
    # en:.Spacetoon.ae (273 programmes at check); JimJam Czech
    # feed via CZ1 Jim.Jam.cz (582 programmes, Czech titles
    # translated); Fast&FunBox via LU1 FastandfunBox.lu.
    "star world middle east": "StarWorldMiddleEast.elcinema",
    "spacetoon arabic": "en:.Spacetoon.ae",
    "jimjam": "Jim.Jam.cz",
    "fast funbox": "FastandfunBox.lu",
    # DAZN box (2026-12-22; norm() strips "tv", so DAZN TV -> "dazn")
    "dazn 1 spain": "DAZN.1.es",
    "dazn 3 spain": "DAZN.3.es",
    "dazn f1 spain": "DAZN.F1.es",
    "zona dazn": "DAZN.1.it.it",
    "dazn": "647f07e74cfc2c0008a2e557",
    "dazn ringside": "65b14aae0cb1a100087a216e",
    "dazn combat": "64d626ac9b414d000820e2fc",
    "dazn darts x pluto": "64b67f0424ade50008a3be17",
    "dazn heldinnen x pluto": "64afe50c5dc16600087f3227",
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
    # SKY Italie (2026-12-19, EPGShare IT1 = guidatv.sky.it guide).
    # Hussein: EPG for ALL Sky channels, Arabic now/next/upcoming.
    # Any future Sky channel matches IT1 by display name automatically;
    # add an alias here only if its name differs.
    "sky sport uno": "Sky.Sport.Uno.it",
    "sky sport calcio": "Sky.Sport.Calcio.it",
    "sky sport max": "Sky.Sport.Max.it",
    "sky sport moto gp": "Sky.Sport.MotoGP.it",
    "sky sport tennis": "Sky.Sport.Tennis.it",
    "sky sport nba": "Sky.Sport.NBA.it",
    "sky cinema due": "Sky.Cinema.Due.it",
    "sky cinema action": "Sky.Cinema.Action.it",
    "sky cinema collection": "Sky.Cinema.Collection.it",
    "sky cinema comedy": "Sky.Cinema.Comedy.it",
    "sky cinema drama": "Sky.Cinema.Drama.it",
    "sky cinema family": "Sky.Cinema.Family.it",
    "sky cinema suspense": "Sky.Cinema.Suspense.it",
    "sky serie": "Sky.Serie.it",
    "sky crime": "Sky.Crime.it",
    "sky documentaries": "Sky.Documentaries.it",
    "sky investigation": "Sky.Investigation.it",
    "sky arte": "Sky.Arte.it",
    # CANAL+ box (2026-12-20, group name exactly "CANAL+"): EPGShare
    # FR1 (uppercase ids carry the programmes) + CZ1, translated to
    # Arabic now/next/upcoming. Any future Canal+ channel matches by
    # display name automatically; alias here only if its name differs.
    "canal foot": "CANAL+FOOT.fr",
    "canal sport": "CANAL+SPORT.fr",
    "canal sport 360": "CANAL+SPORT360.fr",
    "canal sport cz": "Canal+.Sport.cz",
    "canal sport 2 cz": "Canal+.Sport.2.cz",
    # Canal+ Docs (France, approved 2026-12-20): FR1 uppercase id
    # carries 72 programmes; translated to Arabic now/next/upcoming.
    "canal docs": "CANAL+DOCS.fr",
    # V Sport Sweden box (2026-12-20, EPGShare SE1 ids verified with
    # programmes; Football guide is published as "Fotboll").
    "v sport football": "[VIAFOHD].V.Sport.Fotboll.HD.se",
    "v sport extra": "[VSSPXHD].V.Sport.Extra.HD.se",
    "v sport motor": "[VIASMHD].V.Sport.Motor.HD.se",
    "v sport vinter": "[VSPOVIS].V.Sport.Vinter.se",
    "v sport golf": "[VGOLFHD].V.Sport.Golf.HD.se",
    "kanal 5 sweden": "[KANL5HD].KANAL.5.HD.se",
    "kanal 9": "[KANAL9H].Kanal.9.HD.se",
    # Swiss additions (2026-12-20, EPGShare CH1 ids verified with
    # programmes: CARAC.1 111, SRF.zwei 93, blue.Zoom.D 99)
    "carac 1": "CARAC.1.ch",
    "srf zwei": "SRF.zwei.ch",
    "blue zoom d": "blue.Zoom.D.ch",
}
# Sky Primafila (PPV): checked 2026-12-19 in EPGShare IT1, epg.pw IT and
# the guidatv.sky.it guide behind IT1 - NO published guide exists, so no
# schedule is fabricated. Ids are stamped anyway so they auto-fill the
# day a guide starts publishing them (same pattern as Alkass 9/10).
PENDING_IDS = {f"sky primafila {n}": f"Sky.Primafila.{n}.it"
               for n in (1, 2, 4, 5, 10, 11, 12, 14)}
PENDING_IDS["4k travel"] = "4K.Travel.TV.us"  # no guide yet, see ALIASES
PENDING_IDS["magellantv now"] = "MagellanTVNow.us"  # no guide yet, see ALIASES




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

def norm(s):
    s = re.sub(r"\s*\|\d{3,4}P\|(HD)?\s*$", "", s)  # |1080P|HD naming suffix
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


def fetch_elcinema_star_world():
    """Star World Middle East guide from elCinema (channel 1329).

    Hussein, 2026-12-27: Arabic guide confirmed first. elCinema
    publishes the current Star World schedule (verified against the
    stream's Mark Moriarty promo); no XMLTV source carries it (the
    bein.com id for this name holds Bloomberg programmes). Times
    are taken as Africa/Cairo (+0200), elCinema's home timezone.
    Returns XMLTV bytes; raises on fetch/parse failure so the
    caller logs it and the rest of the guide still builds.
    """
    import datetime
    import html as _html
    url = "https://elcinema.com/en/tvguide/1329/"
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "ignore")
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", page, flags=re.S)
    text = _html.unescape(re.sub(r"<[^>]+>", "\n", text))
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    months = {m: i + 1 for i, m in enumerate(
        ["January", "February", "March", "April", "May", "June", "July",
         "August", "September", "October", "November", "December"])}
    today = datetime.date.today()
    cur = None
    progs = []
    for i, ln in enumerate(lines):
        m = re.match(r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) (\d{1,2}) (\w+)$", ln)
        if m and m.group(2) in months:
            month, day = months[m.group(2)], int(m.group(1))
            year = today.year + (1 if (month, day) < (today.month, today.day)
                                 and today.month == 12 and month == 1 else 0)
            cur = datetime.date(year, month, day)
            continue
        m = re.match(r"(\d{1,2}):(\d{2})\s+(AM|PM)$", ln)
        if not m or cur is None or i + 1 >= len(lines):
            continue
        dm = re.match(r"\[(\d+) minutes\]", lines[i + 1])
        if not dm:
            continue
        title = None
        if i > 0 and lines[i - 1].startswith("برنامج "):
            title = lines[i - 1][len("برنامج "):].strip()
        elif i + 2 < len(lines) and not re.match(r"\d{1,2}:\d{2}\s+(AM|PM)$", lines[i + 2]):
            title = lines[i + 2].strip()
        if not title:
            continue
        hour = int(m.group(1)) % 12 + (12 if m.group(3) == "PM" else 0)
        start = datetime.datetime(cur.year, cur.month, cur.day, hour, int(m.group(2)))
        stop = start + datetime.timedelta(minutes=int(dm.group(1)))
        progs.append((start, stop, title))
    if not progs:
        raise ValueError("elCinema Star World guide parsed empty")
    # elCinema lists a broadcast day starting in the morning; a
    # programme after midnight belongs to the next calendar day.
    fixed = []
    prev = None
    for start, stop, title in progs:
        if prev is not None and start < prev - datetime.timedelta(hours=12):
            start += datetime.timedelta(days=1)
            stop += datetime.timedelta(days=1)
        fixed.append((start, stop, title))
        prev = start
    tv = ET.Element("tv")
    ch = ET.SubElement(tv, "channel", {"id": "StarWorldMiddleEast.elcinema"})
    dn = ET.SubElement(ch, "display-name")
    dn.text = "Star World Middle East"
    for start, stop, title in fixed:
        p = ET.SubElement(tv, "programme", {
            "start": start.strftime("%Y%m%d%H%M%S +0200"),
            "stop": stop.strftime("%Y%m%d%H%M%S +0200"),
            "channel": "StarWorldMiddleEast.elcinema"})
        t = ET.SubElement(p, "title", {"lang": "en"})
        t.text = title
    return ET.tostring(tv, encoding="utf-8", xml_declaration=True)


def fetch_gz(url):
    if url == "elcinema:star-world":
        return fetch_elcinema_star_world()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    raw = urllib.request.urlopen(req, timeout=120).read()
    try:
        return gzip.decompress(raw)
    except Exception:
        return raw


CACHE = "translations_cache.json"
AR_RE = re.compile(r"[\u0600-\u06FF]")
LETTER_RE = re.compile(r"[A-Za-z\u00C0-\u024F\u0400-\u04FF\uAC00-\uD7A3\u4E00-\u9FFF]")  # +Hangul/CJK (Korean 4K EPG, 2026-12-22)
_state = {"google_dead": False, "memory_dead": False, "deadline": 0.0}
# Persian-script programme text (IRIB Faratar UHD) shares the Arabic
# script, so the generic Arabic-skip would leave it untranslated;
# these exact strings are force-translated to Arabic.
FORCE_TRANSLATE = set()

SEED_TRANSLATIONS = {
    # BBC Earth Spain recurring titles (2026-12-23, Arabic EPG always)
    "Pacífico sur": "جنوب المحيط الهادئ",
    "Sudamérica salvaje: de Los Andes al Amazonas": "أمريكا الجنوبية البرية: من الأنديز إلى الأمازون",
    "Mambas negras: un problema mortal": "المامبا السوداء: مشكلة قاتلة",
    # BBC Earth US recurring titles (2026-12-23, Arabic EPG always)
    "Wild Mexico": "المكسيك البرية",
    "Wild Japan": "اليابان البرية",
    "Wild Indonesia": "إندونيسيا البرية",
    # BBC Earth Czech/Hungary recurring titles (2026-12-23, Arabic EPG always)
    "Cesty Hrůzy": "أخطر طرق العالم",
    "Veszélyes utak": "أخطر طرق العالم",
    "Zelená planeta": "الكوكب الأخضر",
    "Zöld bolygó": "الكوكب الأخضر",
    "Život pod bodem mrazu": "الحياة تحت الصفر",
    "Élet a fagypont alatt": "الحياة تحت الصفر",
    "Skandinávie se Simonem Reevem": "اسكندنافيا مع سايمون ريف",
    "Skandináv kalandok Simon Reeve-vel": "اسكندنافيا مع سايمون ريف",
    # BBC Earth Italy recurring titles (2026-12-23, Arabic EPG always)
    "David Attenborough e le curiosità della natura": "ديفيد أتينبورو وعجائب الطبيعة",
    "Filatori e tessitori": "الغازلون والنساجون",
    "DAZN Ringside": "حلبة DAZN",
    "DAZN Combat": "قتال DAZN",
    "커브드 뷰티(Curved Beauty)": "الجمال المنحني",
    "댄스 언톨드 스토리(Dance Untold Story)": "قصة الرقص التي لا توصف",
    "순례자의 길 (I Walk Toscana)": "طريق الحاج (أمشي في توسكانا)",
    "트래블 위드 마이 펫 (Travel with my pet)": "السفر مع حيواني الأليف",
    "7대 불가사의 다큐멘터리 ep.1": "7 عجائب وثائقي الحلقة 1",
    "7대 불가사의 다큐멘터리 ep.2": "7 عجائب وثائقي الحلقة 2",
    "레드불 See the unexpected 메이킹 필름": "ريد بول شاهد الفيلم غير المتوقع",
}


def _google(q):
    url = "https://translate.googleapis.com/translate_a/single?" + urllib.parse.urlencode(
        {"client": "gtx", "sl": "auto", "tl": "ar", "dt": "t", "q": q})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    return "".join(seg[0] for seg in d[0] if seg and seg[0])


def _mymemory(q):
    # MyMemory needs the real source language: en|ar leaves Korean
    # (SAMSUNG UHD / tvN 4K titles) untranslated.
    if re.search(r"[\uAC00-\uD7A3]", q):
        pair = "ko|ar"
    elif re.search(r"[\u0400-\u04FF]", q):
        pair = "ru|ar"
    else:
        pair = "en|ar"
    url = "https://api.mymemory.translated.net/get?" + urllib.parse.urlencode(
        {"q": q, "langpair": pair})
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    t = (d.get("responseData") or {}).get("translatedText") or ""
    if not t or "QUERY LENGTH LIMIT" in t or "INVALID" in t:
        return ""
    # reject unchanged / non-Arabic results so they never poison cache
    return t if AR_RE.search(t) else ""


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
    todo = [t for t in texts
            if (LETTER_RE.search(t) and not AR_RE.search(t))
            or t in FORCE_TRANSLATE]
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


# ---- LIVE badge (Hussein, 2026-12-23) ----
# Prefix genuine live sports-event titles with "🟢 LIVE | " so TiviMate
# shows it beside the current programme in the guide/info bar (TiviMate
# cannot render a separate green pill). Detection runs on the ORIGINAL
# source title/sub-title/desc/category, before Arabic translation, and
# is deliberately conservative: sports channels only, hard exclusions
# for replays/highlights/studio/news/magazines, and FAST loop channels
# (Pluto DAZN, TV4 Sport Live) need an explicit live marker because
# their guides repeat recorded matches all day (their <live/> element
# only means "linear channel", so it is ignored). The same match
# repeated on one channel within 20h is labelled only at its first
# showing. The prefix is applied after translation, never duplicated.
LIVE_PREFIX = "🟢 LIVE | "
_LIVE_WORD = re.compile(
    r"(\blive\b|مباشر|بث حي|نقل حي|en direct|en directo|en vivo|"
    r"diretta|ao vivo|canlı|canli|na żywo|živě|naživo|"
    r"liveübertragung|direktübertragung)", re.I)
_LIVE_HARD_NO = re.compile(
    r"(replay|re-run|rerun|highlights?|ملخص|أبرز|ابرز|إعادة|اعادة|"
    r"مسجل|تسجيل|studio|استوديو|إستوديو|استديو|إستديو|magazine|magazin|مجلة|"
    r"news bulletin|نشرة أخبار|documentary|documentaire|documentario|"
    r"وثائق|توثيق|\bdoku\b|review|مراجعة|"
    r"sändningsuppehåll|off air|جرايد|صحف الصباح|"
    r"previously shown|classic match|مباراة كلاسيكية)", re.I)
_LIVE_SOFT_NO = re.compile(
    r"(analysis|تحليل|talk|interview|مقابلة|film|movie|فيلم|series|"
    r"مسلسل|episode|حلقة|classic|كلاسيك|archive|أرشيف|preview|"
    r"press conference|مؤتمر صحفي|special|خاص|\bshow\b|feature|"
    r"stor(y|ies)|قصص|قصة|training|تدريب|countdown|best of|"
    r"pre-?match|post-?match|build-?up|warm-?up|weigh-?in|"
    r"behind the|inside the|أهداف|اهداف|\bgoals\b|top \d+|"
    r"resultados|risultati|résultats|ergebnisse)", re.I)
_LIVE_GENERIC = re.compile(
    r"(live coverage|تغطية مباشرة|مباشرة وحصرية|live and exclusive|"
    r"coverage of (the )?(best|top|premium)|فعاليات رياضية مميزة)", re.I)
_MATCH_VS = re.compile(r"(\bvs\.?\b|\bversus\b|\sضد\s|\s@\s)", re.I)
_MATCH_DASH = re.compile(r"^(.{2,45}?)\s[-–—]\s(.{2,45})$")
_EVENT_WORD = re.compile(
    r"(grand prix|qualifying|qualifiche|clasificación|classificação|"
    r"\brace\b|gara \d|carrera|corrida|\bfinal\b|finale|semifinal|"
    r"semi-final|quarterfinal|quarter-final|round of \d+|matchday|"
    r"jornada|giornata|journée|spieltag|session \d|sesión|sessione|"
    r"heat \d|main card|fight night|title fight|cup final|"
    r"نهائي|نصف النهائي|ربع النهائي|سباق|تصفيات|المباراة النهائية)", re.I)
_SPORTS_GROUPS = {"beIN Sports", "Alkass", "V Sport", "DAZN",
                  "رياضة", "رياضية كردية"}
_FAST_NAMES = {"dazn tv", "dazn ringside", "dazn combat",
               "dazn darts x pluto tv", "dazn heldinnen x pluto tv"}
_GENERAL_NAMES = {"srf zwei", "blue zoom d", "irib 3"}
_NON_SPORTS = re.compile(
    r"(news|أخبار|sky (cinema|serie|crime|documentaries|investigation|"
    r"arte|primafila)|canal\+ docs|bein (drama|movies|series|gourmet))", re.I)
_SPORTS_NAME = re.compile(
    r"(\bsports?\b|الرياضية|alkass|dazn|espn|nba tv|big ten|fanduel|"
    r"tv4 (tennis|hockey|motor|sport)|ziggo sport|prima sport|"
    r"premier sports|rmc sport|rai sport|racing|beIN 4K)", re.I)


def sports_tier(group, name):
    """None, or 'dedicated' / 'general' / 'fast' for a playlist channel."""
    base = re.sub(r"\s*\|\d{3,4}P\|(HD)?\s*$", "", name).strip()
    low = base.lower()
    if _NON_SPORTS.search(base):
        return None
    if low in _FAST_NAMES or low.startswith("tv4 sport live"):
        return "fast"
    if low in _GENERAL_NAMES:
        return "general"
    if group in _SPORTS_GROUPS:
        return "dedicated"
    if group == "SKY Italie" and low.startswith("sky sport"):
        return "dedicated"
    if group == "CANAL+" and re.search(r"canal\+ (foot|sport)", low):
        return "dedicated"
    if _SPORTS_NAME.search(base):
        return "dedicated"
    return None


def _is_match_text(text):
    if not text:
        return False
    if _MATCH_VS.search(text):
        return True
    m = _MATCH_DASH.match(text.strip())
    if m and all(re.search(r"[A-Za-z\u0600-\u06FF]", side)
                 and not _LIVE_HARD_NO.search(side)
                 and not _LIVE_SOFT_NO.search(side)
                 for side in m.groups()):
        return True
    return False


def is_live_sports_event(prog, tier, channel_name=""):
    if not tier or prog.find("previously-shown") is not None:
        return False
    title = (prog.findtext("title") or "").strip()
    sub = (prog.findtext("sub-title") or "").strip()
    desc = (prog.findtext("desc") or "").strip()
    cats = " ".join((c.text or "") for c in prog.findall("category"))
    head = f"{title} {sub}"
    if not title or _LIVE_HARD_NO.search(head) or _LIVE_HARD_NO.search(cats):
        return False
    # generic filler / channel-name-as-title is never an event
    if norm(title) and norm(title) == norm(channel_name):
        return False
    st, sp = parse_xmltv_time(prog.get("start")), parse_xmltv_time(prog.get("stop"))
    if st and sp and not (35 * 60 <= sp - st <= 8 * 3600):
        return False
    if re.search(r"\d{1,2}/\d{1,2}/\d{4}", title) or re.search(
            r"\b\d{1,2}\s+(يناير|فبراير|مارس|أبريل|ابريل|مايو|يونيو|يوليو|"
            r"أغسطس|اغسطس|سبتمبر|أكتوبر|اكتوبر|نوفمبر|ديسمبر|january|"
            r"february|march|april|may|june|july|august|september|"
            r"october|november|december)\b", title, re.I):
        return False  # dated title = recorded event (e.g. horse racing)
    explicit = bool(_LIVE_WORD.search(head))
    match = _is_match_text(title) or _is_match_text(sub)
    if tier == "general" and not explicit and not _is_match_text(title):
        match = False  # a dash in a general channel's sub-title is not a match
    if _LIVE_GENERIC.search(head) and not match:
        return False
    if _LIVE_SOFT_NO.search(head) and not (explicit and match):
        return False
    if tier == "fast":
        return explicit and (match or bool(_EVENT_WORD.search(head)))
    if explicit and (match or _EVENT_WORD.search(head)
                     or re.search(r"sport|football|soccer|tennis|golf|"
                                  r"basket|hockey|motori|calcio|الرياضة|"
                                  r"كرة|تنس|سباق", cats, re.I)):
        return True
    if match:
        return True
    if tier == "dedicated" and _EVENT_WORD.search(head):
        return True
    # competition title whose sub-title/desc names the two sides
    if tier == "dedicated" and _is_match_text(desc[:120]) \
            and re.search(r"cup|league|championship|tournament|كأس|دوري|"
                          r"بطولة|liga|coppa|coupe|pokal", title, re.I):
        return True
    return False


def main():
    # ---- playlist channels (in order) ----
    lines = open(M3U, encoding="utf-8").read().splitlines()
    entries = []  # (line_index, display_name)
    line_group = {}
    for i, ln in enumerate(lines):
        if ln.startswith("#EXTINF"):
            entries.append((i, ln.rsplit(",", 1)[-1].strip()))
            gm = re.search(r'group-title="([^"]*)"', ln)
            line_group[i] = gm.group(1) if gm else ""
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
    cid_tier = {}  # channel id -> sports tier for the LIVE badge
    _tier_rank = {"dedicated": 3, "general": 2, "fast": 1}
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
            tier = sports_tier(line_group.get(i, ""), name)
            if tier and _tier_rank[tier] > _tier_rank.get(cid_tier.get(cid), 0):
                cid_tier[cid] = tier
    print("matched:", len(matched), "of", len(entries),
          "| sports channels for LIVE badge:", len(cid_tier))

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
    print("programmes:", total_prog)

    # ---- LIVE badge detection on ORIGINAL text, before translation ----
    live_ids = set()
    _live_seen = {}  # (channel, title, sub) -> first start epoch
    for prog in sorted(tv.findall("programme"),
                       key=lambda p: parse_xmltv_time(p.get("start")) or 0):
        cid = prog.get("channel")
        if not is_live_sports_event(prog, cid_tier.get(cid), used.get(cid, "")):
            continue
        key = (cid, norm(prog.findtext("title") or ""),
               norm(prog.findtext("sub-title") or ""))
        st = parse_xmltv_time(prog.get("start")) or 0
        if key in _live_seen and st - _live_seen[key] < 20 * 3600:
            continue  # repeat showing of the same match, not live again
        _live_seen[key] = st
        live_ids.add(id(prog))
    print("live sports events labelled:", len(live_ids))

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
               "Animal.Planet.cz", "BBC.Earth.ENG.cz", "BBC.Earth.CZ.cz",
               "BBC.Earth.hu", "USBD1700001RW",
               "Discovery.Investigation.fr", "National.Geographic.Wild.cz",
               "Discovery.Channel.cz", "History.Channel.cz", "History2.cz",
               "ID.cz", "Viasat.Explore.cz", "Viasat.History.cz",
               "Spektrum.cz", "Love.Nature.cz",
               "Viasat.Nature.cz", "Asharq.Documentary.HD.ae",
               "Polsat.Viasat.History.HD.pl", "Polsat.Viasat.Explore.HD.pl",
               # Curiosity Now + History Hit: Arabic now/next/upcoming
               "465140",
               "6a1610bebdf296985fd95603-5f74cf83ffbe690040689f50",
               # Korean true-4K: Arabic now/next/upcoming priority
               "KRBC4500001A5", "KRAH2201403A",
               # Ocean Vibes true-4K: Arabic now/next/upcoming priority
               "AT2000008Q7",
               # Restored true-4K: Arabic now/next/upcoming priority
               "USBA3400003IP", "USBA3800005NI", "USAJ3400011A8",
               "IRIB1.ir",
               # INWILD: Arabic now/next/upcoming priority
               "INBA4900007JX",
               # Love the Planet: Arabic now/next/upcoming priority
               "GBBD500001F5",
               # Documentary+: Arabic now/next/upcoming priority
               "USAJ3504701A",
               # WaterBear: Arabic now/next/upcoming priority
               "GBBC300003UQ",
               # Terra Mater WILD: Arabic now/next/upcoming priority
               "GB700006X7",
               # DAZN box: Arabic now/next/upcoming priority
               "DAZN.1.es", "DAZN.3.es", "DAZN.F1.es", "DAZN.1.it.it",
               "647f07e74cfc2c0008a2e557", "65b14aae0cb1a100087a216e",
               "64d626ac9b414d000820e2fc", "64b67f0424ade50008a3be17",
               "64afe50c5dc16600087f3227",
               # SKY Italie: Arabic now/next/upcoming priority
               "Sky.Sport.Uno.it", "Sky.Sport.Calcio.it", "Sky.Sport.Max.it",
               "Sky.Sport.MotoGP.it", "Sky.Sport.Tennis.it", "Sky.Sport.NBA.it",
               "Sky.Cinema.Due.it", "Sky.Cinema.Action.it",
               "Sky.Cinema.Collection.it", "Sky.Cinema.Comedy.it",
               "Sky.Cinema.Drama.it", "Sky.Cinema.Family.it",
               "Sky.Cinema.Suspense.it", "Sky.Serie.it", "Sky.Crime.it",
               "Sky.Documentaries.it", "Sky.Investigation.it", "Sky.Arte.it",
               "Asharq.Discovery.HD.ae", "Nat.Geo.Abu.Dhabi.HD.ae",
               # CANAL+ box: Arabic now/next/upcoming priority
               "CANAL+FOOT.fr", "CANAL+SPORT.fr", "CANAL+SPORT360.fr",
               "Canal+.Sport.cz", "Canal+.Sport.2.cz", "CANAL+DOCS.fr",
               # Swiss additions: Arabic now/next/upcoming priority
               "CARAC.1.ch", "SRF.zwei.ch", "blue.Zoom.D.ch"}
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
    # Newest additions first (Hussein: Arabic EPG always, 2026-12-22):
    # their now/next/upcoming translate before the general queue, so a
    # translation-quota failure cannot leave a new channel in English.
    FIRST_CH = {"BBC.Earth.CZ.cz", "BBC.Earth.hu", "USBD1700001RW", "AT2000008Q7", "KRBC4500001A5", "KRAH2201403A",
                "INBA4900007JX", "GBBD500001F5", "GBBC300003UQ", "GB700006X7",
                "DAZN.1.es", "DAZN.3.es", "DAZN.F1.es", "DAZN.1.it.it",
                "647f07e74cfc2c0008a2e557", "65b14aae0cb1a100087a216e",
                "64d626ac9b414d000820e2fc", "64b67f0424ade50008a3be17",
                "64afe50c5dc16600087f3227",
                "465140",
                "6a1610bebdf296985fd95603-5f74cf83ffbe690040689f50",
                # eLife selections 2026-12-27: Arabic guide first
                "StarWorldMiddleEast.elcinema", "en:.Spacetoon.ae",
                "Jim.Jam.cz", "FastandfunBox.lu"}
    first, nn, prio, titles, descs = [], [], [], [], []
    for prog in sorted(tv.findall("programme"),
                       key=lambda p: parse_xmltv_time(p.get("start")) or 0):
        for tag in ("title", "sub-title", "desc"):
            for e in prog.findall(tag):
                if e.text and e.text.strip():
                    s = e.text.strip()
                    if prog.get("channel") == "IRIB1.ir":
                        FORCE_TRANSLATE.add(s)
                    if prog.get("channel") in FIRST_CH:
                        first.append(s)
                    elif id(prog) in nownext_ids:
                        nn.append(s)
                    elif prog.get("channel") in PRIO_CH:
                        prio.append(s)
                    elif tag == "title":
                        titles.append(s)
                    else:
                        descs.append(s)
    seen = set()
    todo = []
    for s in first + nn + prio + titles + descs:
        if s not in cache and s not in seen:
            seen.add(s)
            todo.append(s)
    for k, v in SEED_TRANSLATIONS.items():
        cache.setdefault(k, v)
    # tvN episode titles: seed pattern via cache keys present in todo
    for s_ in todo:
        m = re.match(r"어느 날 우리 집 현관으로 멸망이 들어왔다 (\d+)회", s_)
        if m:
            cache[s_] = f"ذات يوم وصل الدمار إلى باب منزلي الحلقة {m.group(1)}"
    todo = [s_ for s_ in todo if s_ not in cache]
    if todo:
        cache.update(translate_texts(todo, checkpoint=cache))
        json.dump(cache, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)
    applied = 0
    for prog in tv.findall("programme"):
        for tag in ("title", "sub-title", "desc"):
            for e in prog.findall(tag):
                if e.text and e.text.strip() in cache:
                    e.text = cache[e.text.strip()]
                    e.set("lang", "ar")
                    applied += 1
    print("arabic applied to elements:", applied, "| cache size:", len(cache))

    # ---- apply the LIVE badge after translation (never duplicated) ----
    badged = 0
    for prog in tv.findall("programme"):
        if id(prog) not in live_ids:
            continue
        t = prog.find("title")
        if t is None or not (t.text or "").strip():
            continue
        text = t.text.strip()
        while text.startswith(LIVE_PREFIX) or text.startswith("🟢 LIVE|"):
            text = text[len(LIVE_PREFIX):].lstrip() \
                if text.startswith(LIVE_PREFIX) else text[len("🟢 LIVE|"):].lstrip()
        t.text = LIVE_PREFIX + text
        badged += 1
    print("LIVE badge applied:", badged)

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
            lines[i] = ln.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-logo="{png_logo(icons[cid])}"', 1)
    # stamp pending ids (Primafila) so a future guide auto-fills them
    for i, name in entries:
        if i in matched:
            continue
        pid = PENDING_IDS.get(norm(re.sub(r"^\d+\.\s*", "", name)))
        if pid and "tvg-id=" not in lines[i]:
            lines[i] = lines[i].replace("#EXTINF:-1", f'#EXTINF:-1 tvg-id="{pid}"', 1)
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

    lines = [re.sub(r'(tvg-logo|group-logo)="([^"]*)"', lambda m: f'{m.group(1)}="{png_logo(m.group(2))}"', _l) if _l.startswith("#EXTINF") else _l for _l in lines]
    open(M3U, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("wrote", OUT, "and stamped", M3U)


if __name__ == "__main__":
    main()
