"""Conservative duplicate guard for adding new channels to a generated M3U."""
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

_ID = re.compile(r'\btvg-id="([^"]*)"', re.IGNORECASE)
_NAME_PREFIX = re.compile(r"^\s*\d+\.\s+")
_QUALITY_SUFFIX = re.compile(
    r"(?:\s+|\s*(?=\())(?:\((?:\d{3,4}[pi]|[48]k|f?hd|uhd|sd)\)|"
    r"(?:\d{3,4}[pi]|[48]k|f?hd|uhd|sd))\s*$",
    re.IGNORECASE,
)


def name_key(name):
    name = _NAME_PREFIX.sub("", unicodedata.normalize("NFKC", name)).casefold().strip()
    while (base := _QUALITY_SUFFIX.sub("", name).strip()) != name:
        name = base
    # Keep meaningful distinctions such as '+' and a regional edition.
    return " ".join(re.sub(r"[^\w+]+", " ", name).split())


def stream_key(url):
    url = url.strip()
    try:
        p = urlsplit(url)
        if not p.scheme or not p.hostname:
            return url
        return urlunsplit((p.scheme.lower(), p.netloc.lower() if p.username is None else p.netloc,
                           p.path, p.query, p.fragment))
    except ValueError:
        return url


def _keys(info, url):
    m = _ID.search(info)
    # These IDs are from generation inputs, before any EPG matcher stamps aliases.
    return (m[1].strip() if m else "", stream_key(url), name_key(info.rsplit(",", 1)[-1]))


def _entries(lines):
    info = None
    for line in lines:
        line = line.strip()
        if line.startswith("#EXTINF:"):
            info = line
        elif info and line and not line.startswith("#"):
            yield info, line
            info = None


def unique_additions(existing_lines, proposed_pairs):
    """Return only new pairs; never remove or rewrite the existing rows."""
    seen = (set(), set(), set())

    def remember(keys):
        for index, key in zip(seen, keys):
            if key:
                index.add(key)

    for entry in _entries(existing_lines):
        remember(_keys(*entry))
    for pair in proposed_pairs:
        keys = _keys(*pair)
        if any(key and key in index for index, key in zip(seen, keys)):
            continue
        remember(keys)
        yield pair


if __name__ == "__main__":
    import unittest

    def record(name, url, cid=""):
        return f'#EXTINF:-1 tvg-id="{cid}",{name}', url

    class TestUniqueAdditions(unittest.TestCase):
        def test_id_url_name_each_prevents_new_duplicate(self):
            primary = record("Al-Sharqiya HD (720p)", "https://media.example/live?feed=11", "iq.sharqiya")
            cases = (
                record("Alternate display", "https://mirror.example/stream", "iq.sharqiya"),
                record("Unrelated spelling", "HTTPS://MEDIA.EXAMPLE/live?feed=11"),
                record("Al Sharqiya (1080p)", "https://mirror.example/hq", "unmatched"),
            )
            rows = [primary[0], "#EXTVLCOPT:http-user-agent=Example", primary[1]]
            self.assertEqual(list(unique_additions(rows, cases)), [])

        def test_respects_existing_rows_and_preserves_editions(self):
            base = record("MBC Drama (United Arab Emirates)", "https://example.net/drama?edition=ae")
            current = [*base, *base]  # deliberate test: an existing repeat is not deleted
            editions = (
                record("MBC Drama (USA)", "https://example.net/drama?edition=us"),
                record("MBC+ Drama", "https://example.net/drama?edition=plus"),
                record("MBC Drama", "https://example.net/drama?edition=main"),
            )
            self.assertEqual(list(unique_additions(current, editions)), list(editions))
            self.assertEqual(current, [*base, *base])

        def test_duplicate_within_one_batch_is_skipped(self):
            first = record("Animaux HD (720p)", "https://example.net/a", "Animaux.fr")
            second = record("Animaux (1080p)", "https://example.net/b")
            self.assertEqual(list(unique_additions(["#EXTM3U"], (first, second))), [first])

    unittest.main()
