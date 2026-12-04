import pytest

from db_manager import FACTIONS
from wiki import TITLE_OVERRIDES, WIKI_BASE, wiki_url


def test_example_url_matches_the_wiki_pattern():
    assert wiki_url("The Universities of Jol-Nar") == (
        "https://twilight-imperium.fandom.com/wiki/The_Universities_of_Jol-Nar"
    )


def test_known_wiki_title_differences_are_overridden():
    assert wiki_url("The Sardakk N'orr") == WIKI_BASE + "Sardakk_N'orr"
    assert wiki_url("The Vuil'raith Cabal") == WIKI_BASE + "The_Vuil'Raith_Cabal"


def test_overrides_only_reference_existing_factions():
    assert set(TITLE_OVERRIDES) <= set(FACTIONS)


@pytest.mark.parametrize("name", FACTIONS)
def test_every_faction_gets_a_clean_url(name):
    url = wiki_url(name)
    assert url.startswith(WIKI_BASE)
    assert " " not in url
    assert url != WIKI_BASE


def test_empty_name_gives_empty_url():
    assert wiki_url("") == ""
    assert wiki_url(None) == ""