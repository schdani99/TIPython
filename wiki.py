"""Linkek a Twilight Imperium közösségi (Fandom) wikijére.

Fontos: ez egy rajongói wiki, nem hivatalos Fantasy Flight Games oldal.
"""
from urllib.parse import quote

WIKI_BASE = "https://twilight-imperium.fandom.com/wiki/"

# A wikin néhány faj oldala eltér a játékban használt névtől
# (a wiki saját szakaszcímei alapján: "Sardakk N'orr" névelő nélkül, "Vuil'Raith" nagy R-rel).
TITLE_OVERRIDES = {
    "The Sardakk N'orr": "Sardakk_N'orr",
    "The Vuil'raith Cabal": "The_Vuil'Raith_Cabal",
}


def wiki_url(faction_name):
    """'The Universities of Jol-Nar' -> .../wiki/The_Universities_of_Jol-Nar"""
    if not faction_name:
        return ""
    title = TITLE_OVERRIDES.get(faction_name, faction_name.strip().replace(" ", "_"))
    return WIKI_BASE + quote(title, safe="_-'()")