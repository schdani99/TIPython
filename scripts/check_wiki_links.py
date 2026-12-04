"""Egyszeri ellenőrzés: létezik-e mind a 25 faj wiki-oldala a Fandom API szerint?

Futtatás a projekt mappájából:  python scripts/check_wiki_links.py
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from db_manager import FACTIONS  # noqa: E402
from wiki import wiki_url  # noqa: E402

API_URL = "https://twilight-imperium.fandom.com/api.php"
HEADERS = {
    "User-Agent": "TI4-Draft-Manager-LinkCheck/1.0",
    "Accept": "application/json",
}


def title_from_wiki_url(url: str) -> str:
    path = urllib.parse.urlparse(url).path
    raw_title = path.rsplit("/wiki/", 1)[-1]
    return urllib.parse.unquote(raw_title).replace("_", " ")


def query_pages(titles: list[str]) -> dict:
    params = {
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "redirects": "1",
        "titles": "|".join(titles),
    }
    full_url = f"{API_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full_url, headers=HEADERS, method="GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data.get("query", {})


def main():
    faction_items = [(name, wiki_url(name)) for name in FACTIONS]
    titles = [title_from_wiki_url(url) for _, url in faction_items]

    try:
        query_data = query_pages(titles)
    except urllib.error.HTTPError as e:
        print(f"HIBA: API HTTP {e.code}")
        return 1
    except urllib.error.URLError as e:
        print(f"HIBA: hálózati hiba: {e.reason}")
        return 1

    # Átirányítások térképe: eredeti title -> cél title
    redirect_map = {
        item["from"]: item["to"]
        for item in query_data.get("redirects", [])
    }
    # Normalizálások térképe (pl. kis-/nagybetű vagy szóköz/aláhúzás)
    normalized_map = {
        item["from"]: item["to"]
        for item in query_data.get("normalized", [])
    }

    # Cím -> page info szótár
    pages_by_title = {}
    for page in query_data.get("pages", []):
        if "title" in page:
            pages_by_title[page["title"]] = page

    bad = 0
    for name, url in faction_items:
        raw_title = title_from_wiki_url(url)
        norm_title = normalized_map.get(raw_title, raw_title)
        final_title = redirect_map.get(norm_title, norm_title)
        page = pages_by_title.get(final_title) or pages_by_title.get(norm_title)

        missing = not page or bool(page.get("missing"))
        if missing:
            bad += 1
            print(f"HIÁNYZIK  {name:<30} -> {final_title} ({url})")
        elif final_title != norm_title:
            print(f"ÁTIRÁNYÍT {name:<30} -> {final_title} ({url})")
        else:
            print(f"OK        {name:<30} {url}")

    print(f"\n{len(FACTIONS) - bad}/{len(FACTIONS)} oldal létezik a wikiben")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
