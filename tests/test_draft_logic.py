import pytest

from db_manager import DRAFT_SIZE, DraftError
from datetime import datetime

def _create_players(manager, count=6):
    players = []
    for i in range(1, count + 1):
        p = manager.add_player(f"Player {i}")
        assert p is not None, f"Failed to create Player {i}"
        players.append(p)
    return players


def test_draft_deals_three_unique_factions_per_player(manager):
    players = _create_players(manager, 4)
    game = manager.start_new_game_draft([p.id for p in players])

    all_drawn = []
    for p in game.participants:
        assert len(p.drafted_ids) == DRAFT_SIZE
        assert len(set(p.drafted_ids)) == DRAFT_SIZE
        all_drawn.extend(p.drafted_ids)

    assert len(all_drawn) == len(players) * DRAFT_SIZE
    assert len(set(all_drawn)) == len(players) * DRAFT_SIZE


def test_global_ban_excludes_last_finished_game_factions(manager):
    players = _create_players(manager, 4)
    factions = manager.get_all_factions()

    # Első, már lezárt meccs: 4 különböző fajt választanak
    chosen_ids = {factions[0].id, factions[1].id, factions[2].id, factions[3].id}
    manager.create_manual_game(
        date_obj=datetime.now(),
        player_faction_pairs=list(zip([p.id for p in players], chosen_ids)),
    )


    # Új sorsolás: az előző lezárt meccs fajai ne jelenjenek meg
    next_game = manager.start_new_game_draft([p.id for p in players])
    offered_in_next = {
        fid for part in next_game.participants for fid in part.drafted_ids
    }
    assert offered_in_next.isdisjoint(chosen_ids)


def test_player_ban_excludes_own_last_two_played(manager):
    players = _create_players(manager, 3)
    target = players[0]
    factions = manager.get_all_factions()

    dt = __import__("datetime").datetime
    manager.create_manual_game(dt(2026, 1, 1), [(target.id, factions[0].id), (players[1].id, factions[2].id), (players[2].id, factions[3].id)])
    manager.create_manual_game(dt(2026, 1, 2), [(target.id, factions[1].id), (players[1].id, factions[4].id), (players[2].id, factions[5].id)])

    game = manager.start_new_game_draft([p.id for p in players])
    offered = set(next(p for p in game.participants if p.player_id == target.id).drafted_ids)

    assert factions[0].id not in offered
    assert factions[1].id not in offered


def test_player_ban_excludes_recently_offered_and_chosen(manager):
    players = _create_players(manager, 3)
    target = players[0]

    # A target választ és a meccs lezárul, különben a következő sorsolás törli a drafot
    g_prev = manager.start_new_game_draft([p.id for p in players])
    prev_part = next(p for p in g_prev.participants if p.player_id == target.id)
    prev_offered = set(prev_part.drafted_ids)
    prev_chosen = prev_part.drafted_ids[0]
    manager.save_player_choice(prev_part.id, prev_chosen)
    manager.finalize_active_game()

    g_new = manager.start_new_game_draft([p.id for p in players])
    new_set = set(next(p for p in g_new.participants if p.player_id == target.id).drafted_ids)

    assert prev_chosen not in new_set
    assert new_set.isdisjoint(prev_offered)


def test_pick_pool_relaxes_constraints_when_pool_is_tight(manager):
    all_factions = manager.get_all_factions()
    # Csak 4 faj marad szabadon, miközben DRAFT_SIZE = 3
    allowed = set(all_factions[:4])
    banned = {f.id for f in all_factions[4:]}

    pool = manager._pick_pool(
        all_factions=all_factions,
        played=banned,
        offered=set(),
        global_ban=set(),
        taken=set(),
        who="TestPlayer",
    )
    assert len(pool) >= DRAFT_SIZE
    assert {f.id for f in pool} == {f.id for f in allowed}


def test_add_player_to_draft_keeps_existing_and_avoids_taken(manager):
    players = _create_players(manager, 4)
    game = manager.start_new_game_draft([p.id for p in players[:3]])

    before_drafts = {p.player_id: list(p.drafted_ids) for p in game.participants}
    already_taken = {fid for ids in before_drafts.values() for fid in ids}

    added_part = manager.add_player_to_draft(players[3].id)
    refreshed = manager.get_active_game()

    for p in refreshed.participants:
        if p.player_id in before_drafts:
            assert p.drafted_ids == before_drafts[p.player_id]

    assert len(added_part.drafted_ids) == DRAFT_SIZE
    assert set(added_part.drafted_ids).isdisjoint(already_taken)

    with pytest.raises(DraftError):
        manager.add_player_to_draft(players[3].id)


def test_finalize_active_game_removes_unselected_or_deletes_empty_game(manager):
    players = _create_players(manager, 3)

    # 1) Senki nem választ -> törlődik a játék (0)
    manager.start_new_game_draft([p.id for p in players])
    assert manager.finalize_active_game() == 0
    assert manager.get_active_game() is None

    # 2) Csak 1 játékos választ -> csak ő marad a lezárt meccsben (1)
    game = manager.start_new_game_draft([p.id for p in players])
    first_part = game.participants[0]
    manager.save_player_choice(first_part.id, first_part.drafted_ids[0])

    kept_count = manager.finalize_active_game()
    assert kept_count == 1
    finished = manager.get_finished_games()
    assert len(finished) == 1
    assert len(finished[0].participants) == 1
    assert finished[0].participants[0].player_id == first_part.player_id

def test_late_joiner_pool_is_relaxed_when_leftover_is_small(manager):
    """Utólag hozzáadott játékosnál az 'előző meccs' tiltás lazul, ha 6-nál kevesebb faj maradna."""
    all_factions = manager.get_all_factions()
    taken = {f.id for f in all_factions[:15]}
    global_ban = {f.id for f in all_factions[15:19]}
    played = {f.id for f in all_factions[19:22]}

    strict = manager._pick_pool(all_factions, played, set(), global_ban, taken, "X")
    late = manager._pick_pool(all_factions, played, set(), global_ban, taken, "X",
                              late_join=True)

    assert len(strict) == 3                      # normál szabály: kényszerített hármas
    assert len(late) == 7                        # késői játékos: a global ban lazul
    assert {f.id for f in late} & global_ban
    assert not {f.id for f in late} & taken      # a kiosztott fajok továbbra is tiltottak
    assert not {f.id for f in late} & played