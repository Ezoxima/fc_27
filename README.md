# FC 27 Ultimate Team — base de cartes + outils d'évolutions

Base de données locale des cartes EA SPORTS FC 27 Ultimate Team (scrapée sur
**fut.gg**), plus un ensemble d'outils pour savoir quels joueurs sont
éligibles à quelle évolution, simuler leurs stats avant/après (y compris en
chaînant plusieurs évolutions, paliers et options Pathway compris), et suivre
lesquelles tu as déjà utilisées (la plupart sont à usage unique par compte).

L'état d'avancement de la reprise du projet est dans `PLAN_REPRISE.md`.

## Installation

```bash
pip install -r requirements.txt     # requests, beautifulsoup4, openpyxl
```

Les tests (`tests/`) utilisent `pytest`, qui n'est pas dans `requirements.txt`.

## Fichiers

### Base de données

- **`fut27.db`** (SQLite, non versionnée : voir `.gitignore`) — la base
  elle-même. Contient :
  - `players` : ~19 900 cartes (ratings, poste, rareté, club/ligue/nation,
    playstyles, stats principales PAC/SHO/PAS/DRI/DEF/PHY...)
  - `player_attributes` : le détail des sous-stats par carte
    (Acceleration, Finishing, Vision, etc. — comme sur Futbin)
  - `evolutions` : les évolutions connues (conditions, gains par sous-stat
    avec plafond, paliers et options dans `levels_json`, coût, playstyle(s)
    accordé(s), nombre d'usages autorisés, date de fin, `last_seen_at`). Les
    expirées sont **conservées** avec `active = 0` pour ne pas casser
    l'historique.
  - `used_evolutions` : historique des évolutions réellement appliquées, avec
    le palier atteint (`level`, `max_level`) et les options choisies
    (`path_choices`). Alimentée par `record_evolution.py`, par le serveur
    `record_server.py` (bouton « Enregistrer ») et par `fetch_my_evolutions.py`.

### Scripts de collecte (à relancer périodiquement)

| Script | Rôle | Fréquence |
|---|---|---|
| `scrape_players.py` | Récupère/actualise toutes les cartes (`--delay`, `--max-pages`, `--only-new` : ne re-scrape que les paliers d'overall dont le nombre de cartes a changé) | Après chaque mise à jour du jeu |
| `scrape_evolutions.py` | Récupère les évolutions actives (conditions, gains, paliers/options, coût, playstyle accordé, usages autorisés) et marque comme expirées celles qui ont disparu de fut.gg. `--skip-objectives` saute la découverte des évolutions récompenses d'objectifs (plus rapide) | Tous les 1-2 jours |
| `scrape_player_details.py` | Récupère les sous-stats carte par carte (une requête par carte, long pour toute la base ; options `--delay`, `--limit`, `--min-overall`, `--max-overall`). Ne traite que les cartes sans sous-stats et reprend où il s'est arrêté | Quand de nouvelles cartes sont arrivées |
| `fetch_my_evolutions.py` | Importe les évolutions réellement appliquées sur ton club via GG Club (voir ci-dessous) | Après chaque évolution faite en jeu |

```bash
python scrape_players.py --out fut27.db
python scrape_evolutions.py --out fut27.db
python scrape_player_details.py --db fut27.db
```

`scrape_evolutions.py` a un **garde-fou** : si fut.gg ne renvoie aucune
évolution, ou si le nombre d'évolutions actives chute sous 50 % de celui déjà
en base, rien n'est marqué expiré et le script s'arrête en erreur (probable
changement de mise en page du site). Si la chute est réelle (fin de promotion
qui expire plus de la moitié des évolutions actives), relance avec
`--force-expire` : la chute sous 50 % est alors acceptée et un message indique
combien d'évolutions expirent. « Aucune évolution trouvée » reste refusé même
avec l'option. Il fait une pause entre les requêtes ; ne le lance pas en boucle.

### Import de ton club (GG Club)

`fetch_my_evolutions.py` lit les évolutions appliquées sur ton club via le
« GG Club » de fut.gg.

- **Prérequis** : être connecté à fut.gg, avoir lié ton compte EA dans GG Club
  (<https://www.fut.gg/gg-club/>) et fait au moins une synchro.
- **Identifiants** : `FUTGG_IDENTIFIER` et `FUTGG_PASSWORD` dans un fichier
  `.env` (copie `.env.example`). `.env` est ignoré par git et n'est jamais servi
  par `record_server.py`. Ne le partage pas.

```bash
python fetch_my_evolutions.py                    # affiche les évolutions trouvées (lecture seule)
python fetch_my_evolutions.py --sync             # relance d'abord une synchro du club
python fetch_my_evolutions.py --sync --record    # enregistre les nouvelles dans used_evolutions
python fetch_my_evolutions.py --dump-dir club_dump   # sauvegarde les réponses brutes
python fetch_my_evolutions.py --from-dump club_dump  # rejoue depuis un dump, sans réseau
python fetch_my_evolutions.py --login-only       # teste seulement la connexion
```

Autres options : `--env` (chemin du fichier `.env`), `--db`, `--game`.
`club_dump/` est ignoré par git.

### Outils d'analyse

- **`evolution_report.py`** — le cœur de la logique (éligibilité, projection
  des stats avec plafonds et poids EA, paliers/options, gestion des usages).
  Génère aussi le rapport Excel.

  ```bash
  python evolution_report.py --db fut27.db --list                    # évolutions actives + usages restants
  python evolution_report.py --db fut27.db --list --include-inactive # + les expirées (retrouver un id)
  python evolution_report.py --db fut27.db --evolution 2507 --out rapport.xlsx
  python evolution_report.py --db fut27.db --all --out rapport_evolutions.xlsx   # un onglet par évolution active
  ```

  Option `--position` pour filtrer par poste.

- **`simulate_evolution.py`** — simulation rapide en ligne de commande sur un
  seul joueur, sans repasser par Excel.

  ```bash
  python simulate_evolution.py --db fut27.db --evolution 2507 --player "Simon Sohm"
  ```

  Option `--ea-id` pour désigner la carte exacte.

- **`record_evolution.py`** — enregistre une évolution que tu as **réellement
  réalisée** dans le jeu. Une fois enregistrée, une évolution à usage unique
  disparaît des rapports (Excel, simulateur web, CLI).

  ```bash
  python record_evolution.py --evolution 2507 --player "Simon Sohm" --notes "optionnel"
  python record_evolution.py --history
  python record_evolution.py --undo 4      # supprime l'enregistrement n°4 (erreur de saisie)
  ```

  Option `--ea-id` pour désigner la carte exacte.

- **`validate_replay.py`** — compare le rejeu des évolutions à la carte réelle
  de ton club (dump GG Club) et affiche chaque écart. Sert à contrôler la
  justesse des simulations.

  ```bash
  python validate_replay.py --db fut27.db --dump club_dump [--all]
  ```

- **`optimize.py`** — ancien outil qui ne regarde que TON club, fourni via un
  CSV (voir `my_club_example.csv`). **Sa logique diverge de
  `evolution_report.py`** (voir « Limites connues ») : à utiliser avec
  prudence.

  ```bash
  python optimize.py --club mon_club.csv --db fut27.db
  python optimize.py --club mon_club.csv --weights "pace=2,dribbling=1.5,shooting=1"
  ```

  Options `--evolution` et `--top`.

- **`export_xlsx.py`** — export complet de la base (toutes les cartes, toutes
  les colonnes) façon Futbin, sans lien avec les évolutions.

  ```bash
  python export_xlsx.py --db fut27.db --out export_complet.xlsx
  python export_xlsx.py --db fut27.db --out export_st.xlsx --position ST --min-overall 80
  ```

  Options `--min-overall`, `--max-overall`, `--position`.

Modules internes : `evo_levels.py` (paliers et options Pathway),
`playstyles.py` (noms des playstyles).

### Simulateur interactif (page web)

`simulateur.html` peut s'ouvrir de deux façons :

- **En double-clic** (aucun serveur requis) : la page s'ouvre en lecture
  seule sur le snapshot figé embarqué au dernier `build_webapp.py`. Tout
  fonctionne sauf les actions qui écrivent dans la base (Enregistrer, Annuler).
- **Via `record_server.py`** (recommandé si tu veux enregistrer tes
  évolutions directement depuis la page) :

  ```bash
  python record_server.py            # options : --port (défaut 8765), --db (défaut fut27.db)
  ```

  puis ouvre `http://localhost:8765/simulateur.html`.

**API du serveur** (bindé sur `127.0.0.1` uniquement) :

| Route | Rôle |
|---|---|
| `GET /api/usage` | usages par évolution (y compris les expirées, champ `active`) |
| `POST /api/record` | enregistre une évolution (même insertion que `record_evolution.py`) |
| `GET /api/history` | historique des évolutions enregistrées |
| `DELETE /api/history/<id>` | annule un enregistrement |

Restrictions : seuls `/` et `/simulateur.html` sont servis en statique (tout
autre fichier, dont `.env` et `fut27.db`, répond 404) ; l'en-tête `Host` doit
être `127.0.0.1` ou `localhost` avec le bon port ; `POST` et `DELETE` refusent
un `Origin` étranger (403).

Le simulateur permet de :

- chercher un joueur par nom (recherche + Entrée pour prendre le premier résultat)
- construire une **chaîne** de plusieurs évolutions (ajoutées dans l'ordre,
  chacune calculée à partir du résultat de la précédente), avec choix des
  options pour les évolutions à paliers/Pathway
- **rejouer automatiquement l'historique** d'un joueur déjà évolué, depuis sa
  carte de base
- voir l'éligibilité (bandeau vert/rouge avec le détail des raisons si refusé)
- voir les cartes de stats avant/après façon fut.gg
- voir si une évolution est payante, épuisée (usages restants) ou expirée, et
  afficher/masquer les épuisées/expirées avec le bouton « Afficher
  épuisées/expirées »
- filtrer sur les « Joueurs déjà évolués »
- consulter l'onglet **« Mes évolutions »** (historique, détail par joueur,
  bouton **Annuler** pour supprimer un enregistrement)
- **si le serveur tourne** : « Enregistrer cette évolution » écrit dans
  `used_evolutions` et rafraîchit aussitôt usages et sélecteur, sans recharger
  la page. Sans serveur, le clic affiche un message d'erreur discret.

Pour régénérer la page après une mise à jour de la base :

```bash
python export_web_data.py --db fut27.db --out webapp_data.json
python build_webapp.py
```

(`simulateur_template.html` est le code source ; `simulateur.html` est le
fichier final avec les données embarquées. `webapp_data.json` et
`simulateur.html` sont générés et ignorés par git. Seule l'API `/api/usage`
reflète l'état live.)

## Workflow quotidien conseillé

```bash
python scrape_evolutions.py --out fut27.db           # évolutions actives
python fetch_my_evolutions.py --sync --record        # ce que j'ai fait en jeu
python export_web_data.py --db fut27.db --out webapp_data.json
python build_webapp.py
python record_server.py                              # puis http://localhost:8765/simulateur.html
```

## Limites connues

- **`optimize.py` diverge de `evolution_report.py`** : il inclut les
  évolutions expirées, ignore `used_evolutions`, et ne gère ni les postes
  alternatifs ni les plafonds. Le réécrire sur `evolution_report` ou le retirer
  reste à faire (PLAN_REPRISE 5.4).
- **`scrape_player_details.py` ne re-scrape jamais une carte déjà traitée**
  (il ne prend que les cartes sans sous-stats) et `players` n'a pas de colonne
  `scraped_at` : les sous-stats d'une carte dynamique restent donc périmées
  (PLAN_REPRISE 5.1 : option `--refresh-details` pas encore faite).
- **`fetch_my_evolutions.py`** : la déduplication des enregistrements repose
  sur `(evolution_id, ea_id)`, donc une ligne saisie à la main sans `ea_id`
  peut être doublonnée à l'import (PLAN_REPRISE 5.3, ouvert). La connexion se
  fait uniquement par identifiant/mot de passe : la connexion par jeton pour
  les comptes liés à Google n'est pas codée (5.5, ouvert).
- **Stats principales** : Pace, Shooting, etc. sont calculées avec des poids
  par sous-stat (`CATEGORY_WEIGHTS` dans `evolution_report.py`) ajustés pour
  coller aux cartes réelles du club (`validate_replay.py` : 5 cartes sur 6
  identiques lors de la dernière validation du 05/10 ; la 6e, Carlos Espí,
  dépend de l'évolution 2494, introuvable sur fut.gg). Les poids exacts d'EA ne
  sont pas publics : un écart d'1 point reste possible.
- **Garde-fou « tout expire »** (`scrape_evolutions.py`) : une vraie fin de
  promotion qui expire plus de la moitié des évolutions actives est d'abord
  refusée ; il faut relancer avec `--force-expire` après avoir vérifié que la
  liste de fut.gg n'est pas simplement cassée.
- **Données communautaires** : elles viennent de fut.gg, pas d'EA : fiables en
  pratique, mais pas garanties, et le format peut changer sans préavis.
  `repeatability_count` (usages autorisés) vient d'un champ interne du site
  (`repeatabilityCount`), pas d'une API documentée ; les endpoints GG Club sont
  eux aussi non documentés.
- **`robots.txt` de fut.gg** : il interdit `/api/*`, or les scrapers et
  `fetch_my_evolutions.py` appellent précisément ces routes. Usage personnel
  uniquement, délais entre requêtes et User-Agent identifiable ; ne les lance
  pas en boucle serrée.
