import logging
import os
import re
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from wiki import wiki_url
from flask import Flask, flash, redirect, render_template, request, url_for
import db_manager
from db_manager import DraftError, Session, TIManager

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
default_log = "/data/ti_manager.log" if os.path.isdir("/data") else "ti_manager.log"
LOG_PATH = os.getenv("TI_LOG_PATH", default_log)

log_dir = os.path.dirname(LOG_PATH)
if log_dir:
    os.makedirs(log_dir, exist_ok=True)
MAX_MANUAL_ROWS = 8

# --- Logolás (forgó logfájl, hogy ne nőjön a végtelenségig) ---
root = logging.getLogger()
for handler in list(root.handlers):
    root.removeHandler(handler)
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(message)s',
    handlers=[
        RotatingFileHandler(LOG_PATH, maxBytes=512_000, backupCount=2, encoding='utf-8'),
        logging.StreamHandler(sys.stderr),
    ],
)
log = logging.getLogger(__name__)

app = Flask(__name__)
# Élesben állítsd be a TI_SECRET_KEY környezeti változót!
app.secret_key = os.environ.get('TI_SECRET_KEY', 'szupertitkos_kulcs_ti4')

log.info("--- APP INDULÁSA... ---")
db = TIManager()

app.add_template_filter(wiki_url, 'wiki_url')

@app.teardown_appcontext
def close_session(_exc):
    db_manager.Session.remove()


_SLUG_STRIP = re.compile(r'[^a-z0-9\s]')


@app.template_filter('slugify_faction')
def slugify_faction(name):
    """'The Federation of Sol' -> 'the_federation_of_sol' (képfájl neve)."""
    if not name:
        return ""
    return _SLUG_STRIP.sub('', name.lower()).replace(' ', '_')


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ----------------------------------------------------------------------
# Főoldal
# ----------------------------------------------------------------------
@app.route('/')
def index():
    # Van aktív játék -> irány a draft (kivéve ha ?force=1)
    if not request.args.get('force') and db.get_active_game():
        return redirect(url_for('draft_view'))
    return render_template('index.html', players=db.get_all_players())


@app.route('/add_player', methods=['POST'])
def add_player():
    name = (request.form.get('name') or '').strip()
    if name:
        if db.add_player(name):
            flash(f"{name} hozzáadva!", "success")
        else:
            flash("Ez a játékos már létezik!", "error")
    return redirect(url_for('index', force=1))


# ----------------------------------------------------------------------
# Sorsolás
# ----------------------------------------------------------------------
@app.route('/start_draft', methods=['POST'])
def start_draft():
    player_ids = [i for i in map(_to_int, request.form.getlist('player_ids')) if i]
    if len(set(player_ids)) < 3:
        flash("Legalább 3 játékost válassz ki!", "error")
        return redirect(url_for('index', force=1))

    db.start_new_game_draft(player_ids)
    flash("Új sorsolás elindult!", "success")
    return redirect(url_for('draft_view'))


@app.route('/draft')
def draft_view():
    game = db.get_active_game()
    if not game:
        return redirect(url_for('index'))

    factions = {f.id: f for f in db.get_all_factions()}
    participants = sorted((
        {
            "id": p.id,
            "player_name": p.player.name,
            "options": [factions[i] for i in p.drafted_ids if i in factions],
            "selected_faction_id": p.selected_faction_id,
        }
        for p in game.participants
    ), key=lambda x: x["player_name"].lower())

    in_game = {p.player_id for p in game.participants}
    available_players = [p for p in db.get_all_players() if p.id not in in_game]
    unchosen = sum(1 for p in participants if not p["selected_faction_id"])

    return render_template('draft.html', participants=participants,
                           available_players=available_players, unchosen=unchosen)


@app.route('/draft/add_player', methods=['POST'])
def draft_add_player():
    """Utólag újabb játékos a már megkezdett sorsoláshoz."""
    new_name = (request.form.get('new_name') or '').strip()
    try:
        if new_name:
            player = db.add_player(new_name)
            if not player:
                raise DraftError("Ilyen nevű játékos már létezik, válaszd a listából.")
            player_id = player.id
        else:
            player_id = _to_int(request.form.get('player_id'))
            if not player_id:
                raise DraftError("Válassz ki egy játékost vagy írj be egy új nevet!")
        participant = db.add_player_to_draft(player_id)
        flash(f"{participant.player.name} hozzáadva a sorsoláshoz!", "success")
    except DraftError as e:
        flash(str(e), "error")
    return redirect(url_for('draft_view'))


@app.route('/select_faction/<int:participant_id>/<int:faction_id>', methods=['POST'])
def select_faction(participant_id, faction_id):
    try:
        db.save_player_choice(participant_id, faction_id)
    except DraftError as e:
        flash(str(e), "error")
    return redirect(url_for('draft_view'))


@app.route('/finalize_game', methods=['POST'])
def finalize_game():
    count = db.finalize_active_game()
    if count is None:
        return redirect(url_for('index'))
    if count == 0:
        flash("A játék törölve lett, mert senki nem választott fajt.", "warning")
        return redirect(url_for('index'))
    flash(f"Játék rögzítve! ({count} játékos választott)", "success")
    return redirect(url_for('history'))


# ----------------------------------------------------------------------
# Előzmények
# ----------------------------------------------------------------------
@app.route('/history')
def history():
    return render_template('history.html', games=db.get_finished_games(),
                           players=db.get_all_players(), factions=db.get_all_factions(),
                           manual_rows=MAX_MANUAL_ROWS)


@app.route('/set_winner/<int:game_id>/<int:player_id>', methods=['POST'])
def set_winner(game_id, player_id):
    db.set_game_winner(game_id, player_id)
    return redirect(url_for('history'))


@app.route('/delete_game/<int:game_id>', methods=['POST'])
def delete_game(game_id):
    if db.delete_game(game_id):
        flash("Meccs sikeresen törölve!", "success")
    else:
        flash("Hiba történt a törléskor.", "error")
    return redirect(url_for('history'))


@app.route('/add_manual_game', methods=['POST'])
def add_manual_game():
    try:
        date_str = request.form.get('game_date')
        game_date = datetime.strptime(date_str, '%Y-%m-%d') if date_str else datetime.now()

        pairs = []
        for i in range(1, MAX_MANUAL_ROWS + 1):
            p_id = _to_int(request.form.get(f'player_{i}'))
            f_id = _to_int(request.form.get(f'faction_{i}'))
            if p_id and f_id:
                pairs.append((p_id, f_id))

        if len({p for p, _ in pairs}) != len(pairs):
            flash("Egy játékos csak egyszer szerepelhet!", "error")
        elif len(pairs) < 3:
            flash("Legalább 3 játékost kell rögzítened!", "error")
        else:
            db.create_manual_game(game_date, pairs)
            flash("Kézi meccs sikeresen hozzáadva!", "success")
    except Exception as e:
        log.exception("Manual Add Error")
        flash(f"Hiba történt: {e}", "error")
    return redirect(url_for('history'))

# ----------------------------------------------------------------------
# Stats
# ----------------------------------------------------------------------
@app.route("/stats")
def stats():
    statistics = db.get_statistics(top_n=5)
    return render_template("stats.html", stats=statistics)





if __name__ == '__main__':
    # Debug mód (távoli kódfuttatást engedő debugger!) csak kérésre: TI_DEBUG=1
    app.run(debug=os.environ.get('TI_DEBUG') == '1', use_reloader=False,
            host='0.0.0.0', port=5000)