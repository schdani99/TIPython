"""Adatbázis réteg a TI4 Draft Managerhez (SQLAlchemy + SQLite/PostgreSQL)."""
import json
import logging
import os
import random
from datetime import datetime
from collections import Counter

from sqlalchemy import (Boolean, Column, DateTime, ForeignKey, Integer, String,
                        create_engine, func)
from sqlalchemy.orm import (declarative_base, joinedload, relationship,
                            scoped_session, selectinload, sessionmaker)

log = logging.getLogger(__name__)

DRAFT_SIZE = 3  # ennyi fajt kap egy játékos a sorsoláson

FACTIONS = [
    "The Arborec", "The Barony of Letnev", "The Clan of Saar", "The Embers of Muaat",
    "The Emirates of Hacan", "The Federation of Sol", "The Ghosts of Creuss",
    "The L1Z1X Mindnet", "The Mentak Coalition", "The Naalu Collective",
    "The Nekro Virus", "The Sardakk N'orr", "The Universities of Jol-Nar",
    "The Winnu", "The Xxcha Kingdom", "The Yin Brotherhood", "The Yssaril Tribes",
    "The Argent Flight", "The Empyrean", "The Mahact Gene-Sorcerers",
    "The Naaz-Rokha Alliance", "The Nomad", "The Titans of Ul",
    "The Vuil'raith Cabal", "The Council Keleres",
]

Base = declarative_base()
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class DraftError(Exception):
    """Felhasználónak szánt (magyar) hibaüzenet."""


class Faction(Base):
    __tablename__ = 'factions'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)


class Player(Base):
    __tablename__ = 'players'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    active = Column(Boolean, default=True, nullable=False)


class Game(Base):
    __tablename__ = 'games'
    id = Column(Integer, primary_key=True)
    date = Column(DateTime, default=datetime.now, nullable=False)
    participants = relationship("GameParticipant", back_populates="game",
                                cascade="all, delete-orphan")
    is_active = Column(Boolean, default=True, nullable=False)
    winner_id = Column(Integer, ForeignKey('players.id'), nullable=True)
    winner = relationship("Player", foreign_keys=[winner_id])


class GameParticipant(Base):
    __tablename__ = 'game_participants'
    id = Column(Integer, primary_key=True)
    game_id = Column(Integer, ForeignKey('games.id'), nullable=False)
    player_id = Column(Integer, ForeignKey('players.id'), nullable=False)
    selected_faction_id = Column(Integer, ForeignKey('factions.id'), nullable=True)
    drafted_factions_json = Column(String)
    game = relationship("Game", back_populates="participants")
    player = relationship("Player")
    selected_faction = relationship("Faction")

    @property
    def drafted_ids(self):
        if not self.drafted_factions_json:
            return []
        try:
            return json.loads(self.drafted_factions_json)
        except (ValueError, TypeError):
            return []







def get_database_url(database_url=None):
    """Visszaadja a normalizált SQLAlchemy adatbázis URL-t."""
    url = database_url or os.environ.get('DATABASE_URL')
    if url:
        if url.startswith('postgres://'):
            url = url.replace('postgres://', 'postgresql://', 1)
        return url

    db_path = os.environ.get('TI_DB_PATH', os.path.join(BASE_DIR, 'ti_manager.db'))
    return f'sqlite:///{db_path}'


def create_db_engine(database_url=None):
    url = get_database_url(database_url)
    connect_args = {'check_same_thread': False} if url.startswith('sqlite:///') else {}
    return create_engine(url, pool_pre_ping=True, connect_args=connect_args)


engine = create_db_engine()
Session = scoped_session(sessionmaker(bind=engine))


def configure_engine(database_url=None, create_tables=False):
    """Újrakonfigurálja a modulszintű engine-t és Session-t (pl. tesztekhez)."""
    global engine, Session
    Session.remove()
    if engine is not None:
        engine.dispose()
    engine = create_db_engine(database_url)
    Session = scoped_session(sessionmaker(bind=engine))
    if create_tables:
        Base.metadata.create_all(engine)
    return engine, Session


class TIManager:
    def __init__(self, database_url=None, create_tables=True):
        if database_url is not None:
            configure_engine(database_url=database_url, create_tables=create_tables)
        elif create_tables:
            Base.metadata.create_all(engine)

        self._init_factions()
        Session.remove()
        log.info("DB Manager: kész (%s)", engine.url.render_as_string(hide_password=True))

    @property
    def session(self):
        return Session()

    # ------------------------------------------------------------------
    # Inicializálás
    # ------------------------------------------------------------------
    def _init_factions(self):
        existing = {name for (name,) in self.session.query(Faction.name)}
        missing = [n for n in FACTIONS if n not in existing]
        if missing:
            self.session.add_all(Faction(name=n) for n in missing)
            self.session.commit()
            log.info("DB: %d új faj mentve: %s", len(missing), ", ".join(missing))

    # ------------------------------------------------------------------
    # Játékosok
    # ------------------------------------------------------------------
    def add_player(self, name):
        """Új játékos felvétele. Visszaadja a Player-t, vagy None-t, ha már létezik."""
        name = (name or '').strip()
        if not name:
            return None
        exists = self.session.query(Player.id).filter(
            func.lower(Player.name) == name.lower()).first()
        if exists:
            return None
        player = Player(name=name)
        self.session.add(player)
        self.session.commit()
        return player

    def get_all_players(self):
        return (self.session.query(Player).filter_by(active=True)
                .order_by(Player.name).all())

    # ------------------------------------------------------------------
    # Játékok lekérdezése
    # ------------------------------------------------------------------
    def get_active_game(self):
        """Az éppen zajló (nem véglegesített) sorsolás, vagy None."""
        return (self.session.query(Game).filter_by(is_active=True)
                .order_by(Game.date.desc(), Game.id.desc())
                .options(selectinload(Game.participants).options(
                    joinedload(GameParticipant.player),
                    joinedload(GameParticipant.selected_faction)))
                .first())

    def get_finished_games(self):
        return (self.session.query(Game).filter_by(is_active=False)
                .order_by(Game.date.desc(), Game.id.desc())
                .options(selectinload(Game.participants).options(
                    joinedload(GameParticipant.player),
                    joinedload(GameParticipant.selected_faction)))
                .all())

    def get_all_factions(self):
        return self.session.query(Faction).order_by(Faction.name).all()

    # ------------------------------------------------------------------
    # Egyszerű műveletek
    # ------------------------------------------------------------------
    def save_player_choice(self, participant_id, faction_id):
        part = self.session.get(GameParticipant, participant_id)
        if not part:
            return False
        if faction_id not in part.drafted_ids:
            raise DraftError("Ezt a fajt nem kínálták fel ennek a játékosnak.")
        part.selected_faction_id = faction_id
        self.session.commit()
        return True

    def delete_game(self, game_id):
        game = self.session.get(Game, game_id)
        if not game:
            return False
        self.session.delete(game)
        self.session.commit()
        log.info("DB: játék törölve (ID: %s)", game_id)
        return True

    def create_manual_game(self, date_obj, player_faction_pairs):
        """Kézi, már lezárt játék rögzítése: [(player_id, faction_id), ...]"""
        game = Game(date=date_obj, is_active=False)
        game.participants = [
            GameParticipant(player_id=p, selected_faction_id=f)
            for p, f in player_faction_pairs
        ]
        self.session.add(game)
        self.session.commit()
        return game

    def set_game_winner(self, game_id, player_id):
        """Győztes beállítása; ugyanarra újra kattintva törli (toggle)."""
        game = self.session.get(Game, game_id)
        if not game:
            return False
        if player_id not in {p.player_id for p in game.participants}:
            return False
        game.winner_id = None if game.winner_id == player_id else player_id
        self.session.commit()
        return True

    # ------------------------------------------------------------------
    # Lezárás
    # ------------------------------------------------------------------
    def _finalize(self, game):
        """Lezárja a játékot: aki nem választott, kikerül. Visszaadja a maradók számát."""
        keep = [p for p in game.participants if p.selected_faction_id]
        if not keep:
            self.session.delete(game)
            return 0
        game.participants = keep
        game.is_active = False
        return len(keep)

    def finalize_active_game(self):
        """Visszaadja a rögzített játékosok számát (0 = a játék törölve lett),
        vagy None-t, ha nincs aktív játék."""
        game = self.get_active_game()
        if not game:
            return None
        count = self._finalize(game)
        self.session.commit()
        return count

    # ------------------------------------------------------------------
    # Sorsolás
    # ------------------------------------------------------------------
    def _global_ban_ids(self):
        """Az utolsó lezárt meccs összes fajtája."""
        last = (self.session.query(Game).filter_by(is_active=False)
                .order_by(Game.date.desc(), Game.id.desc())
                .options(selectinload(Game.participants)).first())
        if not last:
            return set()
        return {p.selected_faction_id for p in last.participants if p.selected_faction_id}

    def _player_ban_ids(self, player_id):
        """(utolsó 2 lezárt meccsén játszott fajok, utolsó 2 sorsoláson látott fajok)"""
        base = (self.session.query(GameParticipant)
                .filter(GameParticipant.player_id == player_id)
                .join(Game))
        last_played = (base.filter(Game.is_active.is_(False))
                       .order_by(Game.date.desc(), Game.id.desc()).limit(2).all())
        last_offered = (base.order_by(Game.date.desc(), Game.id.desc()).limit(2).all())

        played = {m.selected_faction_id for m in last_played if m.selected_faction_id}
        offered = set()
        for m in last_offered:
            offered.update(m.drafted_ids)
        return played, offered

    @staticmethod
    def _pick_pool(all_factions, played, offered, global_ban, taken, who, late_join=False):
        """Egyre lazább szabályokkal keres elég nagy kalapot.

        Utólag hozzáadott játékosnál (late_join) a kalap eleve a "maradék", ezért ha
        kevesebb mint 2*DRAFT_SIZE faj marad, először az 'előző meccs fajai' tiltás
        lazul, hogy ne jöjjön ki szinte mindig ugyanaz a három."""
        if late_join:
            tiers = [
                (played | offered | taken | global_ban, 2 * DRAFT_SIZE, None),
                (played | offered | taken, DRAFT_SIZE,
                 "'előző meccs fajai' tiltás feloldva"),
                (played | taken, DRAFT_SIZE,
                 "'utolsó 2 sorsolásban látott' szabály is feloldva"),
                (taken, DRAFT_SIZE, "'saját utolsó 2 választás' tiltás is feloldva"),
            ]
        else:
            tiers = [
                (played | offered | taken | global_ban, DRAFT_SIZE, None),
                (played | taken | global_ban, DRAFT_SIZE,
                 "'utolsó 2 sorsolásban látott' szabály feloldva"),
                (played | taken, DRAFT_SIZE, "'előző meccs fajai' tiltás feloldva"),
                (taken, DRAFT_SIZE, "'saját utolsó 2 választás' tiltás feloldva"),
            ]
        for banned, min_size, warning in tiers:
            pool = [f for f in all_factions if f.id not in banned]
            if len(pool) >= min_size:
                if warning:
                    log.warning("   %s: kevés a faj -> %s", who, warning)
                return pool
        log.critical("   %s: nincs elég egyedi faj, minden faj kalapba kerül!", who)
        return list(all_factions)

    def _draft_for(self, game, player, all_factions, global_ban, taken,
                   late_join=False):
        """Kisorsol DRAFT_SIZE fajt a játékosnak és létrehozza a résztvevőt.
        A `taken` halmazt frissíti a kisorsolt fajokkal."""
        played, offered = self._player_ban_ids(player.id)
        pool = self._pick_pool(all_factions, played, offered, global_ban, taken,
                               player.name, late_join)
        drawn = random.sample(pool, DRAFT_SIZE)
        taken.update(f.id for f in drawn)

        participant = GameParticipant(
            player_id=player.id,
            drafted_factions_json=json.dumps([f.id for f in drawn]),
        )
        game.participants.append(participant)
        self.session.flush()
        log.info("   %s -> %s (kalap: %d faj)", player.name,
                 ", ".join(f.name for f in drawn), len(pool))
        return participant

    def start_new_game_draft(self, player_ids):
        previous = self.get_active_game()
        if previous:
            log.info("Előző nyitott játék (ID: %s) lezárása", previous.id)
            self._finalize(previous)
            self.session.flush()

        players = {p.id: p for p in
                   self.session.query(Player).filter(Player.id.in_(set(player_ids)))}
        order = [players[i] for i in dict.fromkeys(player_ids) if i in players]
        random.shuffle(order)

        all_factions = self.session.query(Faction).all()
        global_ban = self._global_ban_ids()

        log.info("ÚJ SORSOLÁS %d játékossal", len(order))
        game = Game()
        self.session.add(game)
        self.session.flush()

        taken = set()
        for player in order:
            self._draft_for(game, player, all_factions, global_ban, taken)
        self.session.commit()
        return game

    def add_player_to_draft(self, player_id):
        """Utólag hozzáad egy játékost a most zajló sorsoláshoz."""
        game = self.get_active_game()
        if not game:
            raise DraftError("Nincs aktív sorsolás.")
        player = self.session.get(Player, player_id)
        if not player:
            raise DraftError("Ismeretlen játékos.")
        if any(p.player_id == player_id for p in game.participants):
            raise DraftError(f"{player.name} már szerepel ebben a sorsolásban.")

        taken = set()
        for p in game.participants:
            taken.update(p.drafted_ids)

        log.info("UTÓLAGOS HOZZÁADÁS: %s (Game %s)", player.name, game.id)
        participant = self._draft_for(
            game, player, self.session.query(Faction).all(),
            self._global_ban_ids(), taken,late_join=True)
        self.session.commit()
        return participant

    # ------------------------------------------------------------------
    # Stats
    # ------------------------------------------------------------------
    def get_statistics(self, top_n: int = 5) -> dict:
        rejected_counter = Counter()
        played_counter = Counter()
        won_faction_counter = Counter()
        winner_player_counter = Counter()

        all_factions = self.get_all_factions()
        faction_names = {f.id: f.name for f in all_factions}
        player_names = {p.id: p.name for p in self.session.query(Player).all()}

        all_games = self.session.query(Game).options(selectinload(Game.participants)).all()
        finished_games = self.get_finished_games()

        for game in finished_games:
            for participant in game.participants:
                fid = participant.selected_faction_id
                pid = participant.player_id

                # 1. Felajánlott, de nem választott (poolban maradt) fajok
                for offered_id in participant.drafted_ids:
                    if offered_id != fid:
                        rejected_counter[offered_id] += 1

                # 2. Lejátszott fajok
                if fid:
                    played_counter[fid] += 1

                # 3. Győztes játékos és győztes faj
                if game.winner_id is not None and pid == game.winner_id:
                    winner_player_counter[pid] += 1
                    if fid:
                        won_faction_counter[fid] += 1

        def format_factions(counter: Counter):
            return [
                {
                    "id": item_id,
                    "name": faction_names.get(item_id, f"ID #{item_id}"),
                    "count": count,
                }
                for item_id, count in counter.most_common(top_n)
            ]

        def format_players(counter: Counter):
            return [
                {
                    "id": item_id,
                    "name": player_names.get(item_id, f"ID #{item_id}"),
                    "count": count,
                }
                for item_id, count in counter.most_common(top_n)
            ]

        return {
            "total_games": len(all_games),
            "finished_games_count": len(finished_games),
            "most_rejected_factions": format_factions(rejected_counter),
            "most_played_factions": format_factions(played_counter),
            "most_won_factions": format_factions(won_faction_counter),
            "top_winners": format_players(winner_player_counter),
        }


