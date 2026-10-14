"""Garde-fou « tout expire » de scrape_evolutions.py (PLAN_REPRISE 5.2).

Toutes les bases sont des fichiers SQLite temporaires (tmp_path) : jamais fut27.db.
Aucun acces reseau : les fonctions de scraping sont remplacees par des stubs et
requests.Session par une classe qui refuse toute requete.
"""
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import scrape_evolutions as se

OLD_SCHEMA_EVOLUTIONS = """
CREATE TABLE evolutions (
    id INTEGER PRIMARY KEY, slug TEXT, name TEXT, description TEXT,
    requirements_text TEXT, requirements_json TEXT, upgrades_text TEXT,
    upgrades_json TEXT, coin_cost INTEGER, point_cost INTEGER,
    granted_playstyles TEXT, repeatability_count INTEGER,
    active INTEGER DEFAULT 1, url TEXT
)
"""


class NoNetworkSession:
    def get(self, *args, **kwargs):
        raise AssertionError("requete reseau interdite dans les tests")


def make_db(path, active_ids, inactive_ids=()):
    """Cree une base de test avec des evolutions actives et expirees."""
    conn = sqlite3.connect(path)
    conn.executescript(se.SCHEMA)
    se.ensure_level_columns(conn)
    se.ensure_last_seen_column(conn)
    for evo_id in list(active_ids) + list(inactive_ids):
        conn.execute(
            "INSERT INTO evolutions (id, slug, name, active, url, levels_json, end_time) "
            "VALUES (?, ?, ?, ?, ?, '[]', '2099-01-01T00:00:00Z')",
            (evo_id, f"evo-{evo_id}", f"Evo {evo_id}", int(evo_id in active_ids), f"u{evo_id}"),
        )
    conn.commit()
    conn.close()


def active_map(path):
    conn = sqlite3.connect(path)
    rows = dict(conn.execute("SELECT id, active FROM evolutions"))
    conn.close()
    return rows


@pytest.fixture
def run_main(monkeypatch, tmp_path):
    """Lance main() sur une base temporaire avec une liste de cartes simulee."""
    db = tmp_path / "test.db"

    def run(cards_ids, *, detail_fails=(), extra_args=()):
        cards = [
            {"id": i, "slug": f"evo-{i}", "name": f"Evo {i}", "url": f"u{i}",
             "coin_cost": 0, "point_cost": 0, "req_container": None, "upg_container": None}
            for i in cards_ids
        ]

        def fake_extras(url, session):
            if int(url[1:]) in detail_fails:
                raise RuntimeError("page detail en echec")
            return [], 1, None, None

        def fake_build_record(card, granted_ps, repeatability_count, levels=None, end_time=None):
            return {
                "id": card["id"], "slug": card["slug"], "name": card["name"],
                "description": None, "requirements_text": None, "requirements_json": "{}",
                "upgrades_text": None, "upgrades_json": "[]", "levels_json": None,
                "end_time": None, "coin_cost": 0, "point_cost": 0,
                "granted_playstyles": "[]", "repeatability_count": repeatability_count,
                "active": 1, "url": card["url"],
            }

        monkeypatch.setattr(se.requests, "Session", NoNetworkSession)
        monkeypatch.setattr(se, "list_evolution_cards", lambda session: cards)
        monkeypatch.setattr(se, "scrape_detail_page_extras", fake_extras)
        monkeypatch.setattr(se, "build_record", fake_build_record)
        monkeypatch.setattr(se.time, "sleep", lambda s: None)
        argv = ["scrape_evolutions.py", "--out", str(db), "--skip-objectives", *extra_args]
        monkeypatch.setattr(sys, "argv", argv)
        se.main()

    run.db = db
    return run


# --- fonction pure : decision du garde-fou ---------------------------------

def test_guard_refuse_zero_trouvee():
    with pytest.raises(se.ExpirationGuardError, match="aucune evolution"):
        se.check_expiration_safe(previously_active=5, found=0)


def test_guard_refuse_zero_trouvee_meme_sans_actives():
    with pytest.raises(se.ExpirationGuardError):
        se.check_expiration_safe(previously_active=0, found=0)


def test_guard_refuse_chute_anormale():
    # 4 actives avant, 1 trouvee : moins de la moitie -> refus
    with pytest.raises(se.ExpirationGuardError, match="chute"):
        se.check_expiration_safe(previously_active=4, found=1)


def test_guard_accepte_exactement_la_moitie():
    se.check_expiration_safe(previously_active=4, found=2)


def test_guard_accepte_cas_normal_et_croissance():
    se.check_expiration_safe(previously_active=10, found=9)
    se.check_expiration_safe(previously_active=3, found=8)
    se.check_expiration_safe(previously_active=0, found=3)


def test_guard_message_cite_les_chiffres_et_le_seuil():
    with pytest.raises(se.ExpirationGuardError) as exc:
        se.check_expiration_safe(previously_active=10, found=2)
    msg = str(exc.value)
    assert "2" in msg and "10" in msg and "50%" in msg


def test_guard_message_de_chute_mentionne_l_option():
    with pytest.raises(se.ExpirationGuardError, match="--force-expire"):
        se.check_expiration_safe(previously_active=10, found=2)


def test_guard_force_accepte_la_chute_et_le_signale():
    assert se.check_expiration_safe(previously_active=10, found=2, force=True) is True


def test_guard_force_sans_chute_ne_signale_rien():
    assert se.check_expiration_safe(previously_active=10, found=9, force=True) is False
    assert se.check_expiration_safe(previously_active=10, found=9) is False


def test_guard_force_refuse_toujours_zero_trouvee():
    with pytest.raises(se.ExpirationGuardError, match="aucune evolution"):
        se.check_expiration_safe(previously_active=5, found=0, force=True)


# --- migration -------------------------------------------------------------

def test_migration_last_seen_at_idempotente(tmp_path):
    db = tmp_path / "old.db"
    conn = sqlite3.connect(db)
    conn.execute(OLD_SCHEMA_EVOLUTIONS)
    conn.execute("INSERT INTO evolutions (id, name, active) VALUES (1, 'A', 1)")
    conn.commit()

    se.ensure_last_seen_column(conn)
    se.ensure_last_seen_column(conn)  # deuxieme appel : ne doit pas echouer

    cols = [r[1] for r in conn.execute("PRAGMA table_info(evolutions)")]
    assert cols.count("last_seen_at") == 1
    assert conn.execute("SELECT name, last_seen_at FROM evolutions").fetchall() == [("A", None)]
    conn.close()


def test_migration_sans_table_evolutions(tmp_path):
    conn = sqlite3.connect(tmp_path / "vide.db")
    se.ensure_last_seen_column(conn)  # table absente : pas d'erreur
    conn.close()


# --- main() de bout en bout, base temporaire --------------------------------

def test_main_zero_trouvee_ne_change_rien(run_main, capsys):
    make_db(run_main.db, active_ids=[1, 2, 3], inactive_ids=[9])
    before = active_map(run_main.db)

    with pytest.raises(SystemExit) as exc:
        run_main([])

    assert exc.value.code != 0
    assert active_map(run_main.db) == before == {1: 1, 2: 1, 3: 1, 9: 0}
    assert "aucune evolution" in capsys.readouterr().err


def test_main_toutes_les_pages_detail_en_echec_ne_change_rien(run_main):
    make_db(run_main.db, active_ids=[1, 2])
    with pytest.raises(SystemExit):
        run_main([1, 2], detail_fails={1, 2})
    assert active_map(run_main.db) == {1: 1, 2: 1}


def test_main_chute_anormale_ne_desactive_rien(run_main, capsys):
    make_db(run_main.db, active_ids=[1, 2, 3, 4])

    with pytest.raises(SystemExit) as exc:
        run_main([1])  # 1 trouvee sur 4 actives

    assert exc.value.code != 0
    assert active_map(run_main.db) == {1: 1, 2: 1, 3: 1, 4: 1}
    assert "chute" in capsys.readouterr().err


def test_main_chute_anormale_refus_mentionne_l_option(run_main, capsys):
    make_db(run_main.db, active_ids=[1, 2, 3, 4])
    with pytest.raises(SystemExit):
        run_main([1])
    assert "--force-expire" in capsys.readouterr().err


def test_main_force_expire_applique_la_chute(run_main, capsys):
    make_db(run_main.db, active_ids=[1, 2, 3, 4], inactive_ids=[9])

    run_main([1], extra_args=["--force-expire"])  # 1 trouvee sur 4 actives

    assert active_map(run_main.db) == {1: 1, 2: 0, 3: 0, 4: 0, 9: 0}
    out = capsys.readouterr().out
    assert "garde-fou contourne" in out
    assert "3 evolutions expirees" in out


def test_main_force_expire_sans_chute_ne_parle_pas_de_contournement(run_main, capsys):
    make_db(run_main.db, active_ids=[1, 2, 3, 4])

    run_main([1, 2, 3], extra_args=["--force-expire"])  # 4 disparue : cas normal

    assert active_map(run_main.db) == {1: 1, 2: 1, 3: 1, 4: 0}
    assert "contourne" not in capsys.readouterr().out


def test_main_force_expire_zero_trouvee_reste_refuse(run_main, capsys):
    make_db(run_main.db, active_ids=[1, 2, 3], inactive_ids=[9])

    with pytest.raises(SystemExit) as exc:
        run_main([], extra_args=["--force-expire"])

    assert exc.value.code != 0
    assert active_map(run_main.db) == {1: 1, 2: 1, 3: 1, 9: 0}
    assert "aucune evolution" in capsys.readouterr().err


def test_main_force_expire_toutes_pages_detail_en_echec_reste_refuse(run_main):
    make_db(run_main.db, active_ids=[1, 2])
    with pytest.raises(SystemExit):
        run_main([1, 2], detail_fails={1, 2}, extra_args=["--force-expire"])
    assert active_map(run_main.db) == {1: 1, 2: 1}


def test_main_cas_normal_expire_les_disparues(run_main):
    make_db(run_main.db, active_ids=[1, 2, 3, 4], inactive_ids=[9])

    run_main([1, 2, 3, 5])  # 4 disparue, 5 nouvelle

    assert active_map(run_main.db) == {1: 1, 2: 1, 3: 1, 4: 0, 5: 1, 9: 0}


def test_main_cas_normal_renseigne_last_seen_at(run_main):
    make_db(run_main.db, active_ids=[1, 2], inactive_ids=[9])

    run_main([1, 5])

    conn = sqlite3.connect(run_main.db)
    seen = dict(conn.execute("SELECT id, last_seen_at FROM evolutions"))
    conn.close()
    assert seen[1] is not None and seen[5] is not None
    assert seen[1].endswith("Z") and len(seen[1]) == 20  # AAAA-MM-JJTHH:MM:SSZ
    assert seen[2] is None  # disparue : jamais revue
    assert seen[9] is None


def test_main_migre_une_ancienne_base(run_main):
    conn = sqlite3.connect(run_main.db)
    conn.execute(OLD_SCHEMA_EVOLUTIONS)
    conn.execute("INSERT INTO evolutions (id, slug, name, active, url) VALUES (1, 'evo-1', 'A', 1, 'u1')")
    conn.commit()
    conn.close()

    run_main([1])

    conn = sqlite3.connect(run_main.db)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(evolutions)")}
    seen = conn.execute("SELECT last_seen_at FROM evolutions WHERE id = 1").fetchone()[0]
    conn.close()
    assert "last_seen_at" in cols
    assert seen is not None
