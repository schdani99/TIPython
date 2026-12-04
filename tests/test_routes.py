import pytest
import re


@pytest.fixture
def client(manager):
    """Flask teszt kliens. A `manager` fixture már a teszt-adatbázisra állította a Session-t."""
    import app as app_module
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def _start_draft(client, manager, count=4):
    # Azonosítókat adunk vissza: a kérések végén a Session lezárul, az objektumok leválnak.
    ids = [manager.add_player(f"P{i}").id for i in range(1, count + 1)]
    client.post("/start_draft", data={"player_ids": ids})
    return ids


def test_state_changing_routes_reject_get(client, manager):
    _start_draft(client, manager)
    for url in ("/finalize_game", "/select_faction/1/1", "/set_winner/1/1", "/delete_game/1"):
        assert client.get(url).status_code == 405


def test_start_draft_needs_at_least_three_players(client, manager):
    ids = [manager.add_player(f"P{i}").id for i in range(1, 3)]
    resp = client.post("/start_draft", data={"player_ids": ids})
    assert resp.status_code == 302
    assert manager.get_active_game() is None


def test_late_join_via_route_adds_one_participant(client, manager):
    _start_draft(client, manager, 4)
    newcomer_id = manager.add_player("Latecomer").id
    before = len(manager.get_active_game().participants)

    resp = client.post("/draft/add_player", data={"player_id": newcomer_id})

    assert resp.status_code == 302
    assert len(manager.get_active_game().participants) == before + 1


def test_late_join_with_new_name_creates_player(client, manager):
    _start_draft(client, manager, 4)
    client.post("/draft/add_player", data={"new_name": "Brand New"})
    names = {p.player.name for p in manager.get_active_game().participants}
    assert "Brand New" in names


def test_late_join_same_player_twice_is_rejected(client, manager):
    player_ids = _start_draft(client, manager, 4)
    resp = client.post("/draft/add_player", data={"player_id": player_ids[0]},
                       follow_redirects=True)
    assert b"szerepel" in resp.data
    assert len(manager.get_active_game().participants) == 4


def test_select_faction_only_accepts_offered_faction(client, manager):
    _start_draft(client, manager, 3)
    part = manager.get_active_game().participants[0]
    not_offered = next(f.id for f in manager.get_all_factions() if f.id not in part.drafted_ids)
    client.post(f"/select_faction/{part.id}/{not_offered}")
    assert manager.get_active_game().participants[0].selected_faction_id is None

