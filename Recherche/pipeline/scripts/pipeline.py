#!/usr/bin/env python3
"""Pipeline emploi - etat partage et synchro tracker.

Usage (depuis le dossier Recherche) :
  python3 pipeline/scripts/pipeline.py sync [--dry-run]   pipeline.db -> tracker Excel (export, lecture seule) + miroir state.json
  python3 pipeline/scripts/pipeline.py migrate              import unique de l'ancien format state*.json dans pipeline.db
  python3 pipeline/scripts/pipeline.py dedupe <candidats.json>  filtre les offres deja connues
  python3 pipeline/scripts/pipeline.py prefiltre <candidats.json>   eliminatoires sans modele (criteres.yaml > prefiltre), lecture seule
  python3 pipeline/scripts/pipeline.py add-prospects <candidats.json> [--from-veille]  ajoute au state (etape Prospect ; prefiltre applique)
  python3 pipeline/scripts/pipeline.py ats <id> <cv.docx>               couverture des mots-cles de drafts/<id>/matrice.json
  python3 pipeline/scripts/pipeline.py score <id> <evaluation.json>   score /100 + verdict (criteres.yaml)
  python3 pipeline/scripts/pipeline.py set <id> cle=valeur [...]       modifie une offre (valeur JSON ou texte)
  python3 pipeline/scripts/pipeline.py set <id> --from <fichier.json>  idem, valeurs lues dans un fichier (tout texte venu d'une offre)
  python3 pipeline/scripts/pipeline.py applied <id> [AAAA-MM-JJ]      date de candidature + relances J+5/J+10/J+20 + « Écarter » J+25
  python3 pipeline/scripts/pipeline.py done <id> <J+5|J+10|J+20|Écarter>  marque une relance (ou l'echeance Écarter) faite
  python3 pipeline/scripts/pipeline.py due                            relances en retard/du jour + entretiens < 48 h + entretiens passes a debriefer
  python3 pipeline/scripts/pipeline.py show <id>
  python3 pipeline/scripts/pipeline.py find <texte> [...]            cherche les offres (entreprise, poste, contacts, ref., notes ; sans accents), lecture seule
  python3 pipeline/scripts/pipeline.py progres <start|done|wait|fail> "<palier>" [detail]  journal des paliers
  python3 pipeline/scripts/pipeline.py export-dashboard   pipeline/dashboard/pipeline.json (un seul fichier, colonne `table`)
  python3 pipeline/scripts/pipeline.py geo-apply <selection.json> [--dry-run]  zones de l'editeur Geographie -> criteres.yaml (diff affichee)
  python3 pipeline/scripts/pipeline.py geo-zones                niveau par pays visé (JSON), lu en direct par la carte du tableau de bord
  python3 pipeline/scripts/pipeline.py stats [--md]       entonnoir par source, pays, tranche de score, langue (--md : pipeline/stats/stats_<date>.md)
  python3 pipeline/scripts/pipeline.py gmail-query [jours] requete Gmail sur les contacts des offres actives
  python3 pipeline/scripts/pipeline.py reponses <fichier.json>  reponses classees -> decisions en attente
  python3 pipeline/scripts/pipeline.py reponse-ok <thread>      decision prise sur une reponse
  python3 pipeline/scripts/pipeline.py check <docx|md> [source.docx ...] [--offre offre.md]  controle qualite (chiffres hors sources ; l'offre n'est pas une source)
  python3 pipeline/scripts/pipeline.py validate <fichier.json> [type]  contrat d'un fichier d'echange (pipeline/schemas/ ;
                                     type deduit du nom : evaluation, matrice, set, prospection, reponses), lecture seule
  python3 pipeline/scripts/pipeline.py brief <id> <evaluation|cv>   contexte compact d'un sous-agent (JSON), lecture seule
  python3 pipeline/scripts/pipeline.py check-criteres     criteres.yaml lisible (YAML valide), lecture seule
  python3 pipeline/scripts/pipeline.py check-data         coherence de la base (etapes, statuts, dates, numeros, miroir), lecture seule
  python3 pipeline/scripts/pipeline.py restore [<copie.db>]  sans argument : liste les copies ; avec : remet la copie (base actuelle sauvee)

Regles :
- Source unique : pipeline/pipeline.db (SQLite, depuis 0.3.0). state.json n'est que le miroir lu par le mod ;
  le tracker Excel n'est qu'un export protege (lecture seule), regenere par `sync`.
- Aucune colonne du tracker n'est supprimee ; seules les colonnes V a Z sont ajoutees.
- Sauvegardes dans pipeline/backups/ : tracker avant chaque export, base une fois par jour (20 gardees).
"""
import contextlib
import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import unicodedata
import zipfile
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # db.py et geo.py, voisins de ce script
import db  # noqa: E402
import pays  # noqa: E402
import schemas  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))  # dossier Recherche
PIPE = os.path.join(ROOT, 'pipeline')
DB = os.path.join(PIPE, 'pipeline.db')  # source unique depuis 0.3.0 (SQLite) ; state.json n'en est que le miroir
STATE = os.path.join(PIPE, 'state.json')
ARCHIVE = os.path.join(PIPE, 'state_archive.json')  # ancien format (avant 0.3.0) : lu seulement par `migrate`
BASES = os.path.join(PIPE, 'state_base.json')       # ancien format (avant 0.3.0) : lu seulement par `migrate`
UTILISATEUR = os.path.join(PIPE, 'utilisateur.json')  # config locale non versionnee (modele : utilisateur.example.json)


def _utilisateur():
    """Configuration de l'utilisateur (nom, e-mail, tracker...) : utilisateur.json, sinon le modele, sinon vide."""
    for p in (UTILISATEUR, os.path.join(PIPE, 'utilisateur.example.json')):
        if os.path.exists(p):
            with open(p, encoding='utf-8-sig') as f:
                return json.load(f)
    return {}


USER = _utilisateur()
TRACKER = os.path.join(ROOT, USER.get('tracker') or 'Recherche_Tracker.xlsx')
# criteres.yaml est personnel (non versionne) : a defaut, le modele generique criteres.example.yaml
CRITERES = next((p for p in (os.path.join(PIPE, 'criteres.yaml'), os.path.join(PIPE, 'criteres.example.yaml'))
                 if os.path.exists(p)), os.path.join(PIPE, 'criteres.yaml'))
SEEN = os.path.join(ROOT, 'Veille', 'seen.md')
CANDIDATURES = os.path.join(ROOT, 'Candidatures')
SHEET = 'Opportunities'
HEADER_ROW = 3
BACKUPS_KEPT = 20

# Contacté avant Candidaté dans l'ordre du funnel : contact pris avant de postuler
STAGES = ['Prospect', 'Évalué', 'CV prêt', 'Contacté', 'Candidaté', 'Entretien', 'Offre', 'Refus', 'Écartée']
# Refus = candidature ou entretien sans suite ; Écartée = offre jamais candidatée (NO-GO, annulée, abandonnée)
CLOSED_STATUSES = {'Rejected', 'Cancelled', 'Discarded'}


STATUSES = ['To review', 'In progress', 'Applied', 'Interview', 'Offer', 'Rejected', 'Cancelled', 'Discarded']

# en-tete tracker -> cle state. Les colonnes ajoutees sont en fin d'onglet.
COLS = [
    ('#', 'no'), ('Role', 'role'), ('Company', 'company'), ('Location', 'location'),
    ('Country', 'country'), ('Language', 'language'), ('Fit (1-5)', 'fit5'), ('Status', 'status'),
    ('Work permit / route', 'permit'), ('Date found', 'date_found'), ('Applied on', 'applied_on'),
    ('Next action', 'next_action'), ('Notes', 'notes'), ('Link', 'link'),
    ('Follow-up contacts', 'contacts_text'), ('Follow-up on', 'followup_on'),
    ('Contact channel', 'contact_channel'), ('Follow-up message', 'followup_message'),
    ('Follow-up sent', 'followup_sent'), ('Salary (posted)', 'salary'),
    ('Salary sort (k€ base, approx.)', 'salary_sort'),
    ('Pipeline stage', 'stage'), ('Score /100', 'score'), ('Pipeline files', 'folder'),
    ('Salary (estimated)', 'salary_est'), ('À discuter', 'discuter'),
]
NEW_COLS = ['Pipeline stage', 'Score /100', 'Pipeline files', 'Salary (estimated)', 'À discuter']
DATE_KEYS = {'date_found', 'applied_on', 'followup_on'}
FOLLOWUPS = [('J+5', 5), ('J+10', 10), ('J+20', 20), ('Écarter', 25)]
# « Écarter » (J+25) n'est pas une relance : `due` propose de passer l'offre en Écartée, décision de l'utilisateur
# (puis `set <id> stage=Écartée status=Discarded` et `done <id> Écarter`). Ignorée au stade Entretien.
DISCARD_KIND = 'Écarter'
CLOSED = {'Refus', 'Écartée'}  # étapes closes : ni relance ni échéance


# ---------- utilitaires ----------
try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo(USER['fuseau']) if USER.get('fuseau') else None  # clé fuseau de utilisateur.json ; sinon heure du système
except Exception:  # pragma: no cover
    TZ = None


def _now():
    return datetime.now(TZ).replace(tzinfo=None) if TZ else datetime.now()


def now():
    return _now().isoformat(timespec='seconds')


def today():
    return _now().date()


def norm(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def job_ref(link):
    """Identifiant d'offre a partir d'un lien (LinkedIn jobs/view/...-123, jk=..., ou nombre 8+ chiffres)."""
    if not link:
        return None
    s = str(link)
    m = re.search(r'jk=([0-9a-f]{8,})', s) or re.search(r'(\d{8,})', s)
    return m.group(1) if m else None


def to_json(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return v


def _read_json(path, default=None, encoding='utf-8'):
    if not os.path.exists(path):
        return default
    with open(path, encoding=encoding) as f:
        return json.load(f)


def _read_text(path, encoding='utf-8'):
    with open(path, encoding=encoding) as f:
        return f.read()


def _yaml(path=None):
    import yaml  # chargé à la demande : la plupart des commandes n'en ont pas besoin
    return yaml.safe_load(_read_text(path or CRITERES))


def _print(data, indent=1):
    print(json.dumps(data, ensure_ascii=False, indent=indent))


def _write_json(path, data, indent=None):
    """Ecrit en JSON compact ; ne touche pas au fichier si son contenu est deja identique (moins d'E/S, dossier synchronisé au repos)."""
    txt = json.dumps(data, ensure_ascii=False, indent=indent, separators=(',', ':') if indent is None else None)
    try:
        with open(path, encoding='utf-8') as f:
            if f.read() == txt:
                return False
    except OSError:
        pass
    _write_text(path, txt)
    return True


def _replace(tmp, path):
    """os.replace avec nouvelles tentatives : un dossier synchronisé (ou un lecteur) verrouille parfois le fichier un instant."""
    for attempt in range(8):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 7:
                with contextlib.suppress(OSError):
                    os.remove(tmp)
                raise
            time.sleep(0.25 * (attempt + 1))


def _write_text(path, txt, newline=None):
    """Ecriture atomique : fichier temporaire dans le meme dossier puis os.replace. Une erreur en cours d'ecriture
    laisse l'ancien fichier intact (jamais de fichier tronque)."""
    tmp = f'{path}.{os.getpid()}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8', newline=newline) as f:
            f.write(txt)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    _replace(tmp, path)


def _save_workbook(wb, path):
    """wb.save atomique : un caractere refuse par openpyxl au milieu de l'ecriture ne tronque plus le vrai tracker."""
    root, ext = os.path.splitext(path)
    tmp = f'{root}.{os.getpid()}.tmp{ext}'
    try:
        wb.save(tmp)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    _replace(tmp, path)


def load_state_json():
    """Ancien format (avant 0.3.0) : state.json (actives) + state_archive.json (closes) + bases de fusion."""
    st = _read_json(STATE, {'version': 1, 'updated_at': None, 'synced_at': None, 'offers': {}, 'log': []})
    st.pop('archived_counts', None)
    for oid, o in _read_json(ARCHIVE, {}).items():
        st['offers'].setdefault(oid, o)
    for oid, b in _read_json(BASES, {}).items():
        if oid in st['offers'] and 'base' not in st['offers'][oid]:
            st['offers'][oid]['base'] = b
    return st


def load_state():
    """Etat complet en memoire, lu dans pipeline.db (SQLite)."""
    if not os.path.exists(DB):
        raise SystemExit('pipeline.db introuvable : lancer `pipeline.py migrate` (import de state*.json).')
    st = db.load(DB)
    st.pop('schema', None)
    return st


def next_id(st):
    """Prochain identifiant numerique libre (jamais reutilise) : au-dela des offres, du tracker et du dernier attribue."""
    n = max([int(k) for k in st['offers'] if str(k).isdigit()] + [st.get('max_no', 0)]) + 1
    st['max_no'] = n
    return str(n)


def resolve_id(oid):
    """Identifiant actuel d'une offre : suit les alias laisses par une renumerotation (ancien P-... -> numero)."""
    st = _read_json(STATE, {})  # le miroir porte les alias : pas besoin d'ouvrir la base
    alias = st.get('alias') or {}
    seen = set()
    while oid in alias and oid not in seen:
        seen.add(oid)
        oid = alias[oid]
    return oid


def is_archivable(o):
    return o.get('stage') in CLOSED


def save_state(st):
    """Ecrit la base (une transaction), puis le miroir state.json leger lu par le mod (offres actives + nombre de closes).
    Copie de secours de la base une fois par jour dans backups/ (BACKUPS_KEPT gardees)."""
    st['updated_at'] = now()
    st['log'] = st.get('log', [])[-200:]
    db.save(DB, st)
    active, counts = {}, {}
    for oid, o in st['offers'].items():
        if is_archivable(o):
            counts[o['stage']] = counts.get(o['stage'], 0) + 1
        else:
            active[oid] = o
    _write_json(STATE, {**{k: v for k, v in st.items() if k != 'offers'}, 'archived_counts': counts, 'offers': active})
    backup_db()


def _backups():
    d = os.path.join(PIPE, 'backups')
    os.makedirs(d, exist_ok=True)
    return d


def _rotate(d, pattern):
    """Ne garde que les BACKUPS_KEPT copies les plus récentes dont le nom suit `pattern` (horodatage triable)."""
    for f in sorted(f for f in os.listdir(d) if re.fullmatch(pattern, f))[:-BACKUPS_KEPT]:
        os.remove(os.path.join(d, f))


def backup_db():
    d = _backups()
    dst = os.path.join(d, f"pipeline_{today().strftime('%Y%m%d')}.db")
    if os.path.exists(dst):
        return None
    db.backup(DB, dst)
    _rotate(d, r'pipeline_\d{8}\.db')
    return dst


def migrate():
    """Import unique de l'ancien format (state*.json) dans pipeline.db ; les anciens fichiers vont dans backups/avant-sqlite/."""
    if os.path.exists(DB):
        raise SystemExit('pipeline.db existe deja : rien a migrer.')
    st = load_state_json()
    for o in st['offers'].values():
        o.pop('base', None)  # base de la fusion a 3 voies : inutile, le tracker n'est plus qu'un export
    st.pop('tracker_sig', None)
    n = len(st['offers'])
    log(st, f'migration vers pipeline.db : {n} offres')
    save_state(st)
    check = load_state()
    if len(check['offers']) != n:
        raise SystemExit(f'Migration incomplete : {len(check["offers"])} offres relues sur {n}.')
    d = os.path.join(PIPE, 'backups', 'avant-sqlite')
    os.makedirs(d, exist_ok=True)
    for f in (ARCHIVE, BASES):
        if os.path.exists(f):
            shutil.move(f, os.path.join(d, os.path.basename(f)))
    _print({'migre': n, 'base': DB, 'anciens_fichiers': d})


def log(st, msg):
    st.setdefault('log', []).append(f'{now()} {msg}')


def backup_tracker():
    d = _backups()
    base = os.path.splitext(os.path.basename(TRACKER))[0]
    dst = os.path.join(d, f"{base}_{datetime.now().strftime('%Y%m%d-%H%M%S')}.xlsx")
    shutil.copy2(TRACKER, dst)
    _rotate(d, re.escape(base) + r'_\d{8}-\d{6}\.xlsx')
    return dst


def compute_followups(o):
    """Cree les relances J+5/J+10/J+20 et l'echeance « Écarter » (J+25) a partir de applied_on,
    sans perdre celles deja faites. Offre close (Refus, Écartée) : aucune relance."""
    if o.get('stage') in CLOSED:
        o['followups'] = done_followups(o)  # plus de relance a venir, mais l'historique des relances faites reste
        return
    if not o.get('applied_on') or not o.get('pipeline_managed'):
        return  # lignes historiques : on garde la date « Follow-up on » choisie dans le tracker
    base = date.fromisoformat(o['applied_on'][:10])
    have = {f['kind']: f for f in o.get('followups', [])}
    kinds = {k for k, _ in FOLLOWUPS}
    o['followups'] = [have.get(k) or {'kind': k, 'due': (base + timedelta(days=d)).isoformat(), 'done': False}
                      for k, d in FOLLOWUPS] + [f for f in done_followups(o) if f['kind'] not in kinds]  # relances hors J+n (mail, LinkedIn) gardees


def done_followups(o):
    """Relances deja faites."""
    return [f for f in o.get('followups') or [] if f.get('done')]


def next_followup(o):
    for f in o.get('followups', []):
        if not f.get('done'):
            return f
    return None


# ---------- sync ----------
def tracker_sig():
    """Empreinte du fichier tracker (taille + date de modification)."""
    s = os.stat(TRACKER)
    return f'{s.st_size}:{s.st_mtime_ns}'


# refuses par Excel ou openpyxl (copier-coller de PDF, U+FFFE/U+FFFF, demi-paires UTF-16 isolees) : bloqueraient sync
CTRL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]')
XL_MAX = 32767  # longueur maximale d'une cellule Excel
RESERVED_KEYS = {'id', 'no', 'no_tracker', 'stage', 'status', 'interviews', 'followups', 'followup_on', 'applied_on',
                 'approche_directe', 'pipeline_managed', 'score', 'verdict', 'discuter', 'created_at', 'updated_at'}


def _cell(k, v):
    if k in DATE_KEYS and v:
        return datetime.fromisoformat(str(v)[:10])
    if isinstance(v, (dict, list, tuple, set)):  # valeur composee venue d'un fichier d'agent : texte JSON
        v = json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, str):
        v = CTRL.sub(' ', v)[:XL_MAX]
    elif v is not None and not isinstance(v, (int, float, bool, date, datetime)):
        v = CTRL.sub(' ', str(v))[:XL_MAX]
    return v


def _set_cell(c, v):
    """Ecrit une valeur ; un texte venu d'une offre n'est jamais une formule (« =WEBSERVICE(...) » exfiltrerait le tracker)."""
    c.value = v
    if isinstance(v, str) and v.startswith('='):
        c.data_type = 's'


def sync(dry=False):
    """Export de la base vers le tracker Excel (lecture seule) : numero attribue aux nouvelles offres evaluees,
    valeurs reecrites seulement si elles ont change, nouvelles lignes ajoutees. Excel n'est ouvert que si
    l'export differe du precedent ou si le fichier a ete remplace. Tracker ouvert dans Excel : export reporte."""
    st = load_state()
    offers = st['offers']
    # 1) numero de ligne pour les offres evaluees qui n'en ont pas (les prospects n'entrent pas au tracker)
    next_no = max([int(k) for k in offers if k.isdigit()]
                  + [o['no'] for o in offers.values() if isinstance(o.get('no'), int)] + [st.get('max_no', 0)]) + 1
    for oid in list(offers):
        o = offers[oid]
        if o.get('no') is not None or o.get('stage') == 'Prospect' or o.get('no_tracker'):
            continue
        new_id = oid if oid.isdigit() else str(next_no)  # id numerique attribue a la creation : garde tel quel
        o['no'] = int(new_id)
        o.setdefault('status', 'To review')
        o.setdefault('date_found', today().isoformat())
        if new_id != oid:
            o['id'] = new_id
            offers[new_id] = offers.pop(oid)
            old_d, new_d = os.path.join(PIPE, 'drafts', oid), os.path.join(PIPE, 'drafts', new_id)
            # un identifiant comme « ../Candidatures » sortirait de drafts/ : seuls lettres, chiffres, _ et - sont suivis
            if not dry and re.fullmatch(r'[\w-]+', oid) and os.path.isdir(old_d) and not os.path.exists(new_d):
                os.rename(old_d, new_d)  # brouillons suivent le nouvel identifiant
            st.setdefault('alias', {})[oid] = new_id  # l'ancien identifiant reste utilisable (show, set, score...)
        log(st, f'numero tracker #{new_id} ({o.get("company")} - {o.get("role")}) ex-{oid}')
        next_no = max(next_no, int(new_id)) + 1
    st['max_no'] = max(st.get('max_no', 0), next_no - 1)

    # 2) lignes a exporter, par numero
    rows_out = {o['no']: [o.get(k) for _, k in COLS] for o in offers.values()
                if isinstance(o.get('no'), int) and not o.get('no_tracker')}
    sig = hashlib.sha1(json.dumps(sorted(rows_out.items()), ensure_ascii=False, default=str).encode(), usedforsecurity=False).hexdigest()  # signature de changement, pas de sécurité
    etat, written, added, bk = 'inchange', 0, 0, None
    if dry:
        etat = 'simulation'
    elif st.get('export_sig') != sig or st.get('tracker_sig') != tracker_sig():
        try:
            written, added, bk = export_tracker(rows_out)
            st['export_sig'], st['tracker_sig'] = sig, tracker_sig()
            etat = 'exporte'
        except PermissionError:
            etat = 'verrouille'
    st['synced_at'] = now()
    if not dry:
        save_state(st)
    _print({'dry_run': dry, 'offers': len(offers), 'tracker': etat, 'cellules_ecrites': written,
            'lignes_ajoutees': added, 'backup': bk,
            **({'note': 'Tracker ouvert dans Excel : export reporte au prochain sync.'} if etat == 'verrouille' else {})})


def export_tracker(rows_out):
    """Ecrit les lignes dans l'onglet Opportunities (styles, colonnes, autres onglets intacts), protege la feuille."""
    import openpyxl
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = openpyxl.load_workbook(TRACKER)
    ws = wb[SHEET]
    headers = {ws.cell(HEADER_ROW, c).value: c for c in range(1, ws.max_column + 1) if ws.cell(HEADER_ROW, c).value}
    last = max(headers.values())
    for name in NEW_COLS:  # colonnes ajoutees en fin d'onglet, meme style que l'en-tete existant
        if name not in headers:
            last += 1
            cell = ws.cell(HEADER_ROW, last, name)
            cell._style = ws.cell(HEADER_ROW, last - 1)._style
            ws.column_dimensions[cell.column_letter].width = {'Pipeline files': 28, 'Salary (estimated)': 30, 'À discuter': 34}.get(name, 18)
            headers[name] = last
    missing = [h for h, _ in COLS if h not in headers]
    if missing:
        raise SystemExit(f'Colonnes introuvables dans le tracker: {missing} - arret, rien n\'est ecrit.')
    rows = {}
    for r in range(HEADER_ROW + 1, ws.max_row + 1):
        no = ws.cell(r, headers['#']).value
        if isinstance(no, (int, float)):
            rows[int(no)] = r
    written, added = 0, 0
    next_row = max(rows.values(), default=HEADER_ROW) + 1
    for no in sorted(rows_out):
        vals = rows_out[no]
        r = rows.get(no)
        if r is None:
            r, next_row, added = next_row, next_row + 1, added + 1
            for h, _ in COLS:
                ws.cell(r, headers[h])._style = ws.cell(r - 1, headers[h])._style
        for (h, k), v in zip(COLS, vals, strict=True):
            c = ws.cell(r, headers[h])
            if to_json(c.value) != to_json(v):
                if v is None and c.hyperlink:
                    c.hyperlink = None  # sinon openpyxl remet la cible du lien comme valeur
                _set_cell(c, _cell(k, v))
                written += 1
    if added:  # listes deroulantes etendues aux nouvelles lignes
        for dv in ws.data_validations.dataValidation:
            if 'H4' in str(dv.sqref):
                dv.sqref = openpyxl.worksheet.cell_range.MultiCellRange('H4:H600')
            if 'S4' in str(dv.sqref):
                dv.sqref = openpyxl.worksheet.cell_range.MultiCellRange('S4:S600')
    col_v = ws.cell(HEADER_ROW, headers['Pipeline stage']).column_letter
    stage_dv = [dv for dv in ws.data_validations.dataValidation if col_v + '4' in str(dv.sqref)]
    for dv in stage_dv:  # liste tenue dans l'ordre de STAGES
        dv.formula1 = '"' + ','.join(STAGES) + '"'
    if not stage_dv:
        dv = DataValidation(type='list', formula1='"' + ','.join(STAGES) + '"', allow_blank=True)
        dv.add(f'{col_v}4:{col_v}600')
        ws.add_data_validation(dv)
    # Lecture seule : feuille protegee (sans mot de passe), filtres et tri permis
    ws.cell(2, 1).value = (f"Export du pipeline du {_now().strftime('%d/%m/%Y %H:%M')} - lecture seule : "
                           "toute modification passe par Claude (pipeline.py set). Source : pipeline/pipeline.db.")
    p = ws.protection
    p.sheet, p.autoFilter, p.sort, p.formatColumns, p.formatRows = True, False, False, False, False
    bk = backup_tracker()
    _save_workbook(wb, TRACKER)
    return written, added, bk


# ---------- dedupe / prospects ----------
def first(company):
    """Premier mot significatif du nom (Exemple / Exemple Staffing Solutions -> exemple)."""
    w = [x for x in norm(company).split() if len(x) > 2 and x not in ('the', 'les', 'groupe', 'group', 'via')]
    return w[0] if w else ''


STOP_ROLE = {'h', 'f', 'hf', 'm', 'w', 'de', 'du', 'des', 'la', 'le', 'les', 'et', 'and', 'of', 'the', 'en', 'pour', 'a', 'un', 'une'}


def employer(company):
    """Employeur reel : le client nomme dans « Cabinet (client : X) », sinon l'entreprise. Premier mot significatif."""
    m = re.search(r'client\s*:\s*([^)]+)', str(company or ''), re.IGNORECASE)
    return first(m.group(1) if m else company)


def role_tokens(role):
    return {w for w in norm(role).split() if len(w) > 2 and w not in STOP_ROLE}


def city(loc):
    w = [x for x in norm(loc).split() if len(x) > 2]
    return ' '.join(w[:2])


def probable_duplicate(c, known):
    """Id d'une offre connue qui est probablement le meme poste : meme employeur reel, meme ville et intitule proche
    (Jaccard >= 0,3), ex. un poste republie par un cabinet sous un autre nom (ex. #1 / #2)."""
    e, v, t = employer(c.get('company')), city(c.get('location')), role_tokens(c.get('role'))
    if not e or not t:
        return None
    for oid, (e2, v2, t2) in known.items():
        if e == e2 and (not v or not v2 or v == v2) and t2 and len(t & t2) / len(t | t2) >= 0.3:
            return oid
    return None


def known_keys(st, use_seen=True):
    refs, pairs = set(), set()
    for o in st['offers'].values():
        if o.get('job_ref'):
            refs.add(o['job_ref'])
        r = job_ref(o.get('link'))
        if r:
            refs.add(r)
        pairs.add((norm(o.get('company')), norm(o.get('role'))))
        pairs.add((first(o.get('company')), norm(o.get('role'))))
        pairs.add((employer(o.get('company')), norm(o.get('role'))))
    if use_seen and os.path.exists(SEEN):
        for line in _read_text(SEEN).splitlines():
            parts = [p.strip() for p in line.split('|')]
            if len(parts) >= 5:
                pairs.add((norm(parts[1]), norm(parts[2])))
                r = job_ref(parts[4])
                if r:
                    refs.add(r)
    return refs, pairs


LAST_DUPS = []


# ---------- contrats des fichiers d'echange (pipeline/schemas/) ----------
CALCULES = {'adequation_parcours', 'concurrence'}  # criteres recalcules par score : leur note d'agent est remplacee


def _lire_echange(path):
    """JSON d'un fichier d'echange, ou SystemExit lisible (fichier absent, JSON casse)."""
    if not os.path.exists(path):
        raise SystemExit(f'Fichier introuvable : {path}')
    try:
        return _read_json(path, encoding='utf-8-sig')
    except ValueError as e:
        raise SystemExit(f'{path} : JSON illisible ({e}).') from None


def controle(kind, data):
    """(erreurs, avertissements) : schema du type + controles croises (criteres.yaml, cles reservees)."""
    err, warn = schemas.erreurs(kind, data), []
    if kind == 'evaluation' and isinstance(data, dict) and isinstance(data.get('criteres'), dict):
        crit = (_yaml() or {}).get('criteres') or {}
        notes = data['criteres']
        manq = [k for k in crit if k not in notes]
        if manq:
            err.append(f'$.criteres : critère(s) de criteres.yaml manquant(s) : {", ".join(manq)}')
        inconnus = [k for k in notes if k not in crit]
        if inconnus:
            warn.append(f'$.criteres : clé(s) absente(s) de criteres.yaml, ignorée(s) par score : {", ".join(inconnus)}')
        for k, c in crit.items():
            n = (notes.get(k) or {}).get('note') if isinstance(notes.get(k), dict) else None
            paliers = [float(x) for x in (c or {}).get('bareme') or {}]
            if k not in CALCULES and paliers and isinstance(n, (int, float)) and not any(abs(n - p) < 1e-9 for p in paliers):
                warn.append(f'$.criteres.{k}.note : {n} hors palier du barème {sorted(paliers)}')
        s = data.get('salaire')
        if isinstance(s, dict) and s.get('min') is None and s.get('max') is None:
            warn.append('$.salaire : ni min ni max (estimation attendue si non publié)')
    if kind == 'matrice' and isinstance(data, list):
        if not 8 <= len(data) <= 15:
            warn.append(f'$ : {len(data)} exigences (8 à 15 attendues)')
        prio = [r.get('priorite') for r in data if isinstance(r, dict)]
        if 'nice' in prio and 'must' in prio[prio.index('nice'):]:
            warn.append('$ : un « must » suit un « nice » (must d’abord)')
    if kind == 'set' and isinstance(data, dict):
        res = sorted(k for k in data if k in SCRIPT_KEYS)
        if res:
            err.append(f'$ : clé(s) fixée(s) par les scripts, refusée(s) : {", ".join(res)}')
    return err, warn


def exiger(kind, data, path):
    """Arrete la commande, sans rien ecrire, si le fichier ne respecte pas son contrat."""
    err, _ = controle(kind, data)
    if err:
        raise SystemExit(f'{path} ne respecte pas le format {kind} (pipeline/schemas/{kind}.schema.json) :\n- '
                         + '\n- '.join(err[:15]) + ('\n- …' if len(err) > 15 else '')
                         + f'\nCorriger le fichier puis relancer (contrôle : pipeline.py validate {path}).')


def elements_valides(kind, items):
    """Fichier-liste (prospection, reponses) : (elements conformes, motifs des elements ecartes)."""
    if not isinstance(items, list):
        raise SystemExit(f'Liste JSON attendue (format {kind}), reçu : {type(items).__name__}.')
    ok, ko = [], []
    for i, x in enumerate(items):
        e = schemas.erreurs_element(kind, x, i)
        if e:
            ko.append('; '.join(e[:3]))
        else:
            ok.append(x)
    return ok, ko


def validate(path, kind=None):
    kind = kind or schemas.kind_de(path)
    if not kind:
        raise SystemExit(f'Type introuvable pour {path} : le préciser ({", ".join(schemas.KINDS)}).')
    err, warn = controle(kind, _lire_echange(path))
    _print({'fichier': path, 'type': kind, 'ok': not err, 'erreurs': err[:30], 'avertissements': warn})
    sys.exit(1 if err else 0)


# ---------- brief : contexte compact d'un sous-agent (au lieu de criteres.yaml et des fichiers d'etape entiers) ----------
OFFRE_BRIEF = ('company', 'role', 'location', 'country', 'language', 'link', 'job_ref', 'applicants', 'salary', 'source',
               'posted', 'stage', 'status', 'score', 'verdict', 'folder')
MATRICE_REGLES = [
    '8 à 15 exigences, must d’abord ; priorite = must (exigé, « required », « impératif ») ou nice',
    'citation = mots exacts de l’offre ; preuve = faits du seul profil (chiffres tels quels) ; source = career_profile',
    'couverture : 1 preuve chiffrée, 0,5 partielle ou indirecte, 0 rien (écart assumé, jamais comblé)',
    'mot_cle_ATS = terme de l’offre, variantes séparées par « | »',
]


def brief(oid, etape):
    """Contexte d'un sous-agent en un JSON compact : evaluation (evaluateur) ou cv (redacteur-cv)."""
    st = load_state()
    o = st['offers'].get(oid)
    if o is None:
        raise SystemExit(f'Offre #{oid} inconnue : l’ajouter d’abord (add-prospects).')
    offre = {k: o[k] for k in OFFRE_BRIEF if o.get(k) not in (None, '')}
    rel = f'pipeline/drafts/{oid}'
    py = 'py -3 pipeline/scripts/pipeline.py' if os.name == 'nt' else 'python3 pipeline/scripts/pipeline.py'
    if etape == 'evaluation':
        crit = _yaml() or {}
        criteres = {}
        for k, c in (crit.get('criteres') or {}).items():
            c = c or {}
            if k in CALCULES:
                criteres[k] = {'libelle': c.get('libelle'), 'calcule_par_score': True}
                continue
            criteres[k] = {x: c[x] for x in ('libelle', 'regle', 'visa', 'bareme', 'exemples') if c.get(x) not in (None, '', [], {})}
        out = {'id': oid, 'offre': offre, 'offre_md_existe': os.path.exists(os.path.join(PIPE, 'drafts', oid, 'offre.md')),
               'profil': '../CV/career_profile.md', 'criteres': criteres,
               'eliminatoires': crit.get('eliminatoires') or [], 'bonus': crit.get('bonus') or {},
               'matrice': MATRICE_REGLES,
               'ecrire': [f'{rel}/offre.md', f'{rel}/evaluation.json', f'{rel}/matrice.json'],
               'formats': 'pipeline/schemas/evaluation.schema.json, matrice.schema.json',
               'controle': [f'{py} validate {rel}/evaluation.json', f'{py} validate {rel}/matrice.json']}
    elif etape == 'cv':
        mp = os.path.join(PIPE, 'drafts', oid, 'matrice.json')
        if not os.path.exists(mp):
            raise SystemExit(f'Matrice absente : {rel}/matrice.json (étape Évaluation).')
        rows = _lire_echange(mp)
        exiger('matrice', rows, mp)
        nom = str(USER.get('nom_famille') or 'NOM').upper()
        out = {'id': oid, 'offre': offre, 'langue': o.get('language'),
               'exigences': [{k: r.get(k) for k in ('exigence', 'priorite', 'couverture', 'preuve', 'mot_cle_ATS')} for r in rows],
               'must_resume': [r.get('exigence') for r in rows if r.get('priorite') == 'must'][:3],
               'ecarts_story_bank': [r.get('exigence') for r in rows if float(r.get('couverture') or 0) < 1],
               'fichiers': {'matrice': f'Recherche/{rel}/matrice.json', 'offre': f'Recherche/{rel}/offre.md',
                            'changements': f'Recherche/{rel}/changements.md',
                            'nommage': f'{nom}_<Entreprise>_<Poste>_<FR|EN>[_Lettre|_Cover_Letter]'},
               'controle_ats': f'{py.split(" pipeline/")[0]} Recherche/pipeline/scripts/pipeline.py ats {oid} <cv.docx>'}
    else:
        raise SystemExit(f'Étape inconnue pour brief : {etape} (evaluation ou cv).')
    print(json.dumps(out, ensure_ascii=False, separators=(',', ':'), default=str))


LAST_INVALID = []


def dedupe(path, quiet=False, use_seen=True):
    global LAST_INVALID
    st = load_state()
    cands = _lire_echange(path)
    if isinstance(cands, list):  # valeurs ramenées à des scalaires d'abord (un objet ferait échouer sync), puis contrat
        cands = [{_sans_surrogates(str(k)): _scalaire(v) for k, v in c.items()} if isinstance(c, dict) else c for c in cands]
    cands, LAST_INVALID = elements_valides('prospection', cands)
    refs, pairs = known_keys(st, use_seen)
    known = {oid: (employer(o.get('company')), city(o.get('location')), role_tokens(o.get('role'))) for oid, o in st['offers'].items()}
    new, dup = [], []
    seen_now = set()
    for c in cands:
        r = c.get('job_ref') or job_ref(c.get('link'))
        p = (norm(c.get('company')), norm(c.get('role')))
        twin = probable_duplicate(c, known)
        if twin:
            c['doublon_de'] = twin
        if (r and r in refs) or p in pairs or (first(c.get('company')), p[1]) in pairs or (employer(c.get('company')), p[1]) in pairs \
                or twin or (r or p) in seen_now:
            dup.append(c)
        else:
            c['job_ref'] = r
            new.append(c)
            seen_now.add(r or p)
    global LAST_DUPS
    LAST_DUPS = dup
    if not quiet:
        _print({'new': new, 'duplicates': [f"{d.get('company')} - {d.get('role')}"
                                           + (f" (doublon probable de #{d['doublon_de']})" if d.get('doublon_de') else '')
                                           for d in dup], **({'format_invalide': LAST_INVALID} if LAST_INVALID else {})})
    return new


# ---------- prefiltre deterministe (avant tout modele) ----------
def _has(text, term):
    return f' {norm(term)} ' in f' {norm(text)} '


def _applicants(v):
    m = re.search(r'\d+', str(v or '').replace(' ', ''))
    return int(m.group()) if m else None


def _pays_de(country):
    """Libellés de pays reconnus dans un champ pays : chaque segment (« USA (Texas) », « Texas, US »), chaque sigle
    en capitales pris comme mot entier, sigles à points (« U.S.A. ») recollés. Table : norm_country (index + alias)."""
    norm_country('')  # charge la table
    s = str(country or '')
    segs = [x for x in re.split(r'[,;/|()\[\]]+', s) if x.strip()] + re.findall(r'\b[A-Z]{2,3}\b', s)
    out = set()
    for x in segs:
        n = norm(x)
        for k in (n, n.replace(' ', '') if re.fullmatch(r'(?:[a-z] )*[a-z]', n) else None):
            if k and k in _PAYS:
                out.add(_PAYS[k])
    return out


def _meme_pays(country, p):
    """Le champ pays désigne-t-il le pays exclu p ? Codes et noms comparés en mots entiers, après normalisation."""
    if norm(country) == norm(p) or (len(norm(p)) > 3 and _has(country, p)):
        return True
    cible = _pays_de(p)
    return bool(cible and cible & _pays_de(country))


def prefilter_reason(c, rules):
    """Raison du rejet d'une offre candidate, ou None si elle passe. Regles : criteres.yaml > prefiltre."""
    role = c.get('role') or ''
    n = _applicants(c.get('applicants'))
    if rules.get('max_candidats') and n is not None and n > rules['max_candidats']:
        return f'{n} candidats (> {rules["max_candidats"]})'
    country = str(c.get('country') or '')
    for p in rules.get('pays_exclus') or []:
        if country and _meme_pays(country, p):
            return f'pays exclu : {country}'
    sauf = rules.get('pays_exclus_sauf') or {}
    if country and any(_meme_pays(country, p) for p in sauf.get('pays') or []):
        blob = ' '.join(str(c.get(k) or '') for k in ('role', 'company', 'notes', 'description'))
        if not any(_has(blob, m) for m in sauf.get('mots') or []):
            return f'pays exclu hors secteur visé : {country}'
    for lieu in rules.get('lieux_exclus') or []:
        if _has(c.get('location') or '', lieu):
            return f'lieu exclu : {lieu}'
    lang = str(c.get('language') or '').strip().upper()
    ok_lang = [x.upper() for x in rules.get('langues_acceptees') or []]
    if lang and ok_lang and not any(x in re.split(r'[^A-Z]+', lang) for x in ok_lang):
        return f'langue de travail : {lang}'
    strong = any(_has(role, t) for t in rules.get('titres_forts') or [])
    for t in ([] if strong else rules.get('titres_exclus') or []):
        if _has(role, t):
            return f'titre hors cible : « {t} »'
    sal = c.get('salary_sort')
    if rules.get('salaire_min_k') and isinstance(sal, (int, float)) and 0 < sal < rules['salaire_min_k']:
        return f'salaire {sal:g} k€ < {rules["salaire_min_k"]} k€'
    req = rules.get('titres_requis') or []
    if req and role and not any(_has(role, t) for t in req):
        return 'titre sans aucun des intitulés requis'
    blob = ' '.join(str(c.get(k) or '') for k in ('role', 'notes', 'description', 'company'))
    for t in rules.get('textes_exclus') or []:
        if _has(blob, t):
            return f'éliminatoire : « {t} »'
    return None


def prefilter_rules():
    return (_yaml() or {}).get('prefiltre') or {}


def prefiltre(path):
    rules = prefilter_rules()
    cands, invalides = elements_valides('prospection', _lire_echange(path))
    if invalides:
        _print({'format_invalide': invalides})
    kept, rejected = [], []
    for c in cands:
        r = prefilter_reason(c, rules)
        (rejected.append({**c, 'raison': r}) if r else kept.append(c))
    _print({'gardees': len(kept), 'rejetees': [f"{c.get('company')} - {c.get('role')} : {c['raison']}" for c in rejected]})
    return kept, rejected


def add_prospects(path, use_seen=True):
    """--from-veille : offres deja signalees par la veille (seen.md) acceptees, dedoublonnage contre tracker/state seulement.
    Le prefiltre ecarte d'abord, sans modele, les offres qui touchent un eliminatoire (gardees en Écartée, hors tracker)."""
    rules = prefilter_rules()
    new = dedupe(path, quiet=True, use_seen=use_seen)
    passed, rejected = [], []
    for c in new:
        r = prefilter_reason(c, rules)
        (rejected.append((c, r)) if r else passed.append(c))
    passed = passed[:20]
    st = load_state()
    ids, out = [], []
    for c, reason in [(c, None) for c in passed] + rejected:
        oid = next_id(st)  # identifiant definitif des la creation : le meme dans le tracker, drafts/<id>/ et le tableau de bord
        # un fichier de candidats (ecrit par un agent) ne fixe ni numero, ni etape, ni relances, ni entretiens
        # valeurs scalaires seulement (un objet ferait echouer sync) et sans demi-paires UTF-16 (refusees par SQLite)
        c = {_sans_surrogates(str(k)): _scalaire(v) for k, v in c.items() if k not in RESERVED_KEYS}
        o = {**c, 'id': oid, 'stage': 'Prospect', 'date_found': today().isoformat(), 'created_at': now()}
        if reason:
            o.update({'stage': 'Écartée', 'status': 'Discarded', 'no_tracker': True, 'notes': f'Préfiltre : {reason}'})
            out.append(f"{c.get('company')} - {c.get('role')} : {reason}")
        else:
            ids.append(oid)
        st['offers'][oid] = o
    log(st, f'{len(ids)} prospects ajoutes, {len(out)} ecartes par le prefiltre')
    save_state(st)
    _print({'added': ids, 'prefiltre_ecartees': out,
            'doublons': [f"{d.get('company')} - {d.get('role')}"
                         + (f" : doublon probable de #{d['doublon_de']}" if d.get('doublon_de') else ' : deja connue')
                         for d in LAST_DUPS], **({'format_invalide': LAST_INVALID} if LAST_INVALID else {})})


# ---------- ATS : couverture des mots-cles de la matrice d'exigences ----------
def ats(oid, path):
    """Mots-cles ATS de drafts/<id>/matrice.json presents dans le CV. Code retour 1 si un must-have manque."""
    mp = os.path.join(PIPE, 'drafts', oid, 'matrice.json')
    if not os.path.exists(mp):
        raise SystemExit(f'Matrice absente : {mp} (produite a l\'etape Evaluation).')
    rows = _lire_echange(mp)
    exiger('matrice', rows, mp)
    text = doc_text(path)
    found, missing = [], []
    for r in rows:
        kw = r.get('mot_cle_ATS') or ''
        if not kw:
            continue
        alts = [k for k in re.split(r'\s*\|\s*', kw) if k]  # « gestion de projet | project management » : une des variantes suffit
        (found if any(_has(text, k) for k in alts) else missing).append({'mot_cle': kw, 'priorite': r.get('priorite')})
    total = len(found) + len(missing)
    must_missing = [m['mot_cle'] for m in missing if m['priorite'] == 'must']
    _print({'fichier': path, 'couverture': f'{len(found)}/{total}',
            'pourcentage': round(100 * len(found) / total) if total else None,
            'must_manquants': must_missing, 'nice_manquants': [m['mot_cle'] for m in missing if m['priorite'] != 'must']})
    sys.exit(1 if must_missing else 0)


# ---------- score ----------
def adequation_matrice(oid, conf):
    """(note au dixieme, preuve) depuis drafts/<id>/matrice.json, ou None si pas de matrice."""
    mp = os.path.join(PIPE, 'drafts', oid, 'matrice.json')
    if not os.path.exists(mp):
        return None
    pond = conf.get('ponderation') or {'must': 3, 'nice': 1}
    rows = _lire_echange(mp)
    exiger('matrice', rows, mp)
    num = den = 0.0
    cnt = {}
    for r in rows:
        prio = r.get('priorite', 'nice')
        w = float(pond.get(prio, pond.get('nice', 1)))
        cov = max(0.0, min(1.0, float(r.get('couverture', 0))))
        num += w * cov
        den += w
        c = cnt.setdefault(prio, [0, 0.0])
        c[0] += 1
        c[1] += cov
    if not den:
        return None
    note = round(num / den, 1)
    parts = [f'{p} {c[1]:g}/{c[0]} (x{pond.get(p, 1)})' for p, c in cnt.items()]
    return note, f'Calcul matrice : {" ; ".join(parts)} -> {num / den:.2f} -> {note}'


def salaire_texte(sal):
    """« 40–50 k EUR fixe (estimé, confiance faible) » depuis le bloc salaire d'evaluation.json."""
    if not isinstance(sal, dict) or sal.get('min') in (None, ''):
        return ''
    rng = f"{sal['min']}–{sal['max']}" if sal.get('max') not in (None, '') else f"{sal['min']}+"
    srcs = ' '.join(map(str, sal.get('sources') or []))
    qui = [w for w in ('utilisateur', 'user', USER.get('initiales'), USER.get('nom_famille')) if w]
    confirme = any(re.search(rf'\b{re.escape(w)}\b', srcs, re.IGNORECASE) for w in qui)
    nat = 'publié' if sal.get('publie') else ("confirmé par l'utilisateur" if confirme else 'estimé')
    conf = f", confiance {sal['confiance']}" if sal.get('confiance') and nat == 'estimé' else ''
    return f"{rng} k {sal.get('devise', 'EUR')} {sal.get('base', 'fixe')} ({nat}{conf})"[:120]


CONCURRENCE_MAX = 100  # au-dela, note 0


def concurrence_note(n, directe=False):
    """1 = seul candidat, 0 = CONCURRENCE_MAX candidats ou plus, lineaire entre les deux ; inconnu = 0,5.
    Approche directe (recruteur ou chasseur qui aborde l'utilisateur) : meme courbe ramenee
    entre 0,5 (beaucoup de candidats) et 1 (peu de candidats) ; inconnu = 0,75."""
    if n is None:
        base = 0.5
    elif n <= 1:
        base = 1.0
    else:
        base = max(0.0, (CONCURRENCE_MAX - n) / (CONCURRENCE_MAX - 1))
    return round(0.5 + base / 2, 2) if directe else round(base, 2)


def _vrai(v):
    return v is True or str(v).strip().lower() in ('true', 'oui', 'yes', '1')


def approche_directe(o, ev=None):
    """Offre où un recruteur ou un chasseur de têtes a abordé l'utilisateur : champ `approche_directe` de l'offre
    (`set <id> approche_directe=true`) ou de drafts/<id>/evaluation.json."""
    return _vrai(o.get('approche_directe')) or _vrai((ev or {}).get('approche_directe'))


def nb_candidats(oid, o):
    """(nombre, source) : ligne « Candidats » de drafts/<id>/offre.md (lue a l'evaluation), sinon champ applicants
    du state. « moins de 25 » / « first 25 » -> 25 (borne haute) ; sans chiffre (« non visible ») -> source suivante."""
    vals = []
    p = os.path.join(PIPE, 'drafts', oid, 'offre.md')
    if os.path.exists(p):
        for line in _read_text(p, 'utf-8-sig').splitlines():
            if re.match(r'\s*[-*]?\s*\**candidats', line, re.IGNORECASE):
                vals.append((line.split(':', 1)[-1], 'offre.md'))
                break
    vals.append((o.get('applicants'), 'tracker'))
    for txt, src in vals:
        # le texte entre parentheses est un commentaire (« non visible (approche directe le JJ/MM) ») : sa date
        # ne doit pas compter comme un nombre de candidats
        txt = re.sub(r'\([^)]*\)', '', str(txt)) if txt not in (None, '') else txt
        if txt not in (None, '') and re.search(r'\d', str(txt)):
            return _applicants(txt), src
    return None, 'non visible'


def score(oid, path):
    crit = _yaml()
    ev = _lire_echange(path)  # {"criteres": {cle: {"note": 0-1, "preuve": "..."}}, "eliminatoires": [..], "salaire": {..}}
    exiger('evaluation', ev, path)  # format refusé (ancien format sans enveloppe compris) : rien n'est écrit
    st = load_state()
    o = st['offers'][oid]
    total_w = sum(c['poids'] for c in crit['criteres'].values())
    pts, detail, missing = 0.0, [], []
    for key, c in crit['criteres'].items():
        e = ev.get('criteres', {}).get(key)
        if e is None:
            missing.append(key)
            continue
        note = max(0.0, min(1.0, float(e['note'])))
        pts += note * c['poids']
        detail.append({'critere': key, 'poids': c['poids'], 'note': note,
                       'points': round(note * c['poids'] * 100 / total_w, 1), 'preuve': e.get('preuve', '')})
    if missing:
        raise SystemExit(f'Criteres non evalues: {missing}')

    def calcule(key, note, preuve):
        """Remplace la note donnée par l'évaluateur pour un critère calculé par le script."""
        nonlocal pts
        poids = crit['criteres'][key]['poids']
        for d in detail:
            if d['critere'] == key:
                pts += (note - d['note']) * poids
                d.update({'note': note, 'points': round(note * poids * 100 / total_w, 1), 'preuve': preuve})

    # concurrence : calculee depuis le nombre de candidats (1 = seul candidat, 0 = 100 et plus)
    if crit['criteres'].get('concurrence'):
        n, src = nb_candidats(oid, o)
        directe = approche_directe(o, ev)
        note = concurrence_note(n, directe)
        ad = ' ; approche directe (0,5 à 1)' if directe else ''
        calcule('concurrence', note, f'{n} candidats ({src}){ad} -> {note}' if n is not None
                else f'Nombre de candidats non visible ({src}){ad} -> {note}')
    # adequation_parcours : calculee depuis la matrice si elle existe (moyenne ponderee must/nice, au dixieme)
    adeq = adequation_matrice(oid, crit['criteres'].get('adequation_parcours', {}))
    if adeq:
        calcule('adequation_parcours', *adeq)
    s = round(pts * 100 / total_w)
    # bonus : points ajoutés hors barème, plafonnés par criteres.yaml > bonus, score total plafonné à 100
    bcfg = crit.get('bonus', {}) or {}
    bonus = [b for b in ev.get('bonus', []) if isinstance(b, dict) and b.get('points')]
    bpts = min(float(bcfg.get('max', 0)), sum(float(b['points']) for b in bonus)) if bonus else 0.0
    if bpts:
        s = min(100, round(pts * 100 / total_w + bpts))
    ko = [k for k in ev.get('eliminatoires', []) if k]
    seuils = crit['seuils']
    verdict = 'NO-GO' if ko or s < seuils['a_discuter'] else ('GO' if s >= seuils['go'] else 'À DISCUTER')
    fit5 = 5 if s >= 85 else 4 if s >= 70 else 3 if s >= 55 else 2 if s >= 40 else 1
    if ev.get('salaire'):
        o['salary_est'] = salaire_texte(ev['salaire'])
    o.update({'score': s, 'verdict': verdict, 'score_detail': detail, 'knockouts': ko,
              'fit5_suggested': fit5, 'evaluated_at': now()})
    if bpts:
        o['score_bonus'] = {'points': bpts, 'detail': bonus}
    else:
        o.pop('score_bonus', None)
    o.setdefault('first_evaluated_at', o['evaluated_at'])  # date de la premiere evaluation, jamais ecrasee par un rescoring
    if o.get('stage') == 'Prospect':
        o['stage'] = 'Évalué'
    log(st, f'score {oid}: {s}/100 {verdict}')
    save_state(st)
    # notes hors palier (criteres calcules exclus) : signalees pour que l'evaluateur revienne a un palier du bareme
    calc = {'adequation_parcours', 'concurrence'}
    hors = [f"{d['critere']}={d['note']} (paliers {sorted(float(x) for x in crit['criteres'][d['critere']].get('bareme', {}))})"
            for d in detail if d['critere'] not in calc and crit['criteres'][d['critere']].get('bareme')
            and not any(abs(float(x) - d['note']) < 1e-9 for x in crit['criteres'][d['critere']]['bareme'])]
    _print({'id': oid, 'score': s, 'verdict': verdict, 'fit5': fit5, 'eliminatoires': ko,
            **({'bonus': bpts} if bpts else {}), **({'hors_palier': hors} if hors else {}), 'detail': detail})


# ---------- edition ----------
# nom de dossier sous Candidatures/ : lettres, chiffres, espace, . & ' - ; un seul niveau, « / » final permis
FOLDER_RE = re.compile(r"(?!\.)[\w .&'-]+/?")
# cles qu'un fichier --from ne fixe jamais (attribuees ou calculees par les scripts : applied, score, done, sync)
SCRIPT_KEYS = RESERVED_KEYS - {'stage', 'status', 'interviews', 'followup_on', 'approche_directe'}
SURROGATES = re.compile(r'[\ud800-\udfff]')


def _sans_surrogates(v):
    """Retire les demi-paires UTF-16 isolees (JSON « \\udc80 ») : SQLite et Excel les refusent."""
    if isinstance(v, str):
        return SURROGATES.sub('', v)
    if isinstance(v, list):
        return [_sans_surrogates(x) for x in v]
    if isinstance(v, dict):
        return {_sans_surrogates(str(k)): _sans_surrogates(x) for k, x in v.items()}
    return v


def _scalaire(v):
    """Valeur d'un fichier de candidats ramenee a un scalaire : objet ou liste -> texte JSON ; texte sans demi-paires."""
    if isinstance(v, (dict, list, tuple)):
        v = json.dumps(v, ensure_ascii=False, default=str)
    elif v is not None and not isinstance(v, (str, int, float, bool)):
        v = str(v)
    return _sans_surrogates(v)


def _valider(k, v):
    """Controle commun a `set` et `set --from`. Renvoie la valeur (eventuellement normalisee) ou arrete le script."""
    if k in ('id', 'no'):
        raise SystemExit(f"{k} ne se change pas par set (attribue par le script)")
    if not re.fullmatch(r'[A-Za-z_][\w]*', k):
        raise SystemExit(f'Cle invalide : {k!r}')
    if k == 'stage' and v not in STAGES:
        raise SystemExit(f'Etape inconnue: {v} (attendu: {STAGES})')
    if k == 'status' and v not in STATUSES:
        raise SystemExit(f'Statut inconnu: {v} (attendu: {STATUSES})')
    if k == 'folder' and v not in (None, ''):
        f = re.sub(r'^Candidatures/', '', str(v).strip().replace('\\', '/'))
        if '..' in f or not FOLDER_RE.fullmatch(f):
            raise SystemExit(f"Dossier refuse : {v!r} (un seul nom sous Candidatures/, ex. « Acme/ » : "
                             "lettres, chiffres, espace, . & ' -, sans « .. », lecteur ni sous-dossier)")
        v = f
    if k == 'interviews' and not (isinstance(v, list) and all(isinstance(x, dict) for x in v)):
        raise SystemExit('interviews : liste d\'objets attendue ([{"at": "AAAA-MM-JJTHH:MM", ...}])')
    return _sans_surrogates(v)


def _appliquer(oid, items, origine='set'):
    st = load_state()
    o = st['offers'][oid]
    for k, v in items:
        o[k] = _valider(k, v)
    if o.get('stage') in CLOSED:  # offre close : plus aucune relance à venir ; les faites restent
        o['followups'] = done_followups(o)
        o['followup_on'] = None
        o['discuter'] = None
    if o.get('no_tracker') and o.get('stage') != 'Écartée':
        o.pop('no_tracker')  # écartée par le préfiltre puis rétablie : elle retourne dans l'export Excel
    o['updated_at'] = now()
    log(st, f'{origine} {oid} ' + ' '.join(k for k, _ in items))
    save_state(st)
    print(json.dumps({k: o.get(k) for k, _ in items}, ensure_ascii=False))


def set_fields(oid, pairs):
    items = []
    for p in pairs:
        k, v = p.split('=', 1)
        try:
            v = json.loads(v)
        except ValueError:
            pass
        items.append((k, v))
    _appliquer(oid, items)


def set_from(oid, path):
    """`set <id> --from <fichier.json>` : valeurs lues dans un fichier ecrit par l'outil Write, jamais sur la ligne de
    commande (un texte venu d'une offre entre guillemets doubles y executerait « $(...) »). Memes controles que set,
    plus le refus des cles fixees par les scripts (numero, score, verdict, relances, dates de candidature...)."""
    data = _lire_echange(path)
    if not isinstance(data, dict) or not data:
        raise SystemExit(f'{path} : objet JSON {{"cle": valeur, ...}} non vide attendu.')
    interdites = sorted(k for k in data if k in SCRIPT_KEYS)
    if interdites:
        raise SystemExit(f'Cles refusees dans --from (fixees par les scripts) : {interdites}')
    exiger('set', data, path)
    _appliquer(oid, list(data.items()), origine='set --from')


def applied(oid, d=None):
    st = load_state()
    o = st['offers'][oid]
    o['applied_on'] = d or today().isoformat()
    o['pipeline_managed'] = True
    o['status'] = 'Applied'
    o['stage'] = 'Candidaté'
    compute_followups(o)
    o['followup_on'] = next_followup(o)['due']
    log(st, f'candidature {oid} le {o["applied_on"]}')
    save_state(st)
    print(json.dumps(o['followups'], ensure_ascii=False))


def done(oid, kind):
    st = load_state()
    o = st['offers'][oid]
    for f in o.get('followups', []):
        if f['kind'] == kind:
            f['done'] = True
            f['done_on'] = today().isoformat()
    nf = next_followup(o)
    o['followup_on'] = nf['due'] if nf else None
    save_state(st)
    print(json.dumps(o['followups'], ensure_ascii=False))


ACTIVE = {'Candidaté', 'Contacté', 'Entretien'}


def due():
    st = load_state()
    t = today()
    late, today_l, itw, debrief = [], [], [], []
    for o in st['offers'].values():
        if o.get('stage') in ACTIVE:
            fus = list(o.get('followups') or [])
            # Relance posee a la main (set followup_on=...) alors que la liste est soldee :
            # la prendre quand meme, sinon le tableau de bord l'affiche et due l'ignore.
            if o.get('followup_on') and not any(not f.get('done') for f in fus):
                fus.append({'kind': 'Follow-up on', 'due': o['followup_on'][:10], 'done': False})
            for f in fus:
                if not f.get('done'):
                    if f['kind'] == DISCARD_KIND and o.get('stage') == 'Entretien':
                        break  # en entretien : pas de proposition d'ecarter
                    d = date.fromisoformat(f['due'])
                    item = {'id': o['id'], 'company': o.get('company'), 'role': o.get('role'),
                            'kind': f['kind'], 'due': f['due'], 'days_late': (t - d).days}
                    if f['kind'] == DISCARD_KIND:
                        item['proposal'] = "stage=Écartée status=Discarded (sans réponse à J+25), décision de l'utilisateur"
                    if d < t:
                        late.append(item)
                    elif d == t:
                        today_l.append(item)
                    break  # une seule relance active par offre
        for i in o.get('interviews', []):
            try:
                at = datetime.fromisoformat(i['at'])
            except (KeyError, ValueError):
                continue
            if datetime.now() <= at <= datetime.now() + timedelta(hours=48):
                itw.append({'id': o['id'], 'company': o.get('company'), 'at': i['at'], 'with': i.get('with')})
            # Entretien passé (fin estimée +1 h) sans compte rendu : à débriefer (étape 8, point 5, Granola)
            elif (o.get('stage') in ACTIVE and at + timedelta(hours=1) < datetime.now()
                  and at >= datetime.now() - timedelta(days=30) and not i.get('statut')):
                debrief.append({'id': o['id'], 'company': o.get('company'), 'at': i['at'], 'with': i.get('with')})
    _print({'late': sorted(late, key=lambda x: -x['days_late']), 'today': today_l,
            'interviews_48h': itw, 'a_debriefer': debrief})


# ---------- controle qualite d'un document ----------
# plan a 90 jours, plan a 12 mois ; autres nombres admis sans source : cle nombres_autorises de utilisateur.json
PLAN_NUMS = {'1', '30', '31', '60', '61', '90', '12'} | {str(n) for n in USER.get('nombres_autorises') or []}
# formules interdites : cle formules_interdites de utilisateur.json (anciens chiffres, tournures a eviter)
BANNED = [str(b).lower() for b in USER.get('formules_interdites') or []]
AI_WORDS = ['leverage', 'robust', 'seamless', 'crucial', 'comprehensive', 'foster', 'landscape', 'streamline',
            'elevate', 'empower', 'notably', 'delve', 'synergy', 'passionate']
# tics de lettre type et structures reperables sans modele : skill humanizer-candidature, source unique
TICS = os.path.join(ROOT, '..', '.claude', 'skills', 'humanizer-candidature', 'tics.json')
_TICS = None


def _tics():
    """(motifs lexicaux compiles, {nom: motif de structure}) de tics.json ; vide si le skill est absent."""
    global _TICS
    if _TICS is None:
        d = _read_json(TICS, {}, encoding='utf-8')
        lex = [re.compile(p, re.IGNORECASE) for k in ('fr', 'en') for p in d.get(k) or []]
        st = {n: re.compile(p, re.IGNORECASE | re.MULTILINE) for n, p in (d.get('structures') or {}).items()}
        _TICS = (lex, st)
    return _TICS


CV_DIR = os.path.join(ROOT, '..', 'CV')
_BASE = None


def textes_de_base():
    """Texte des CV de base (CV/*.docx|md et CV/Versions_FR/), validés par l'utilisateur : leurs tournures sont admises."""
    global _BASE
    if _BASE is None:
        parts = []
        for d in (CV_DIR, os.path.join(CV_DIR, 'Versions_FR')):
            for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                if f.startswith('~$') or not f.lower().endswith(('.docx', '.md')) or f == 'SOURCES.md':
                    continue
                with contextlib.suppress(Exception, SystemExit):
                    parts.append(doc_text(os.path.join(d, f)))
        _BASE = ' '.join(parts).replace('’', "'").lower()
    return _BASE


def tics(texte):
    """Tics de candidature : (formules de lettre type, structures, tirets en trop, tics admis car deja dans un CV de base).
    Tirets : tiret long ou moyen dans une phrase (ligne de 12 mots et plus, hors intervalle de nombres, hors tiret
    d'etiquette dans les 5 premiers mots, hors ligne d'objet), au-dela d'un par page de 450 mots."""
    t = texte.replace('’', "'")
    lex, st = _tics()
    base = textes_de_base()
    trouves, admis = [], []
    for r in lex:
        m = r.search(t)
        if m:
            (admis if m.group(0).strip().lower() in base else trouves).append(m.group(0).strip())
    structures = [f'{n} : « {m.group(0).strip()[:60]} »' for n, r in st.items() for m in [r.search(t)]
                  if m and m.group(0).strip().lower() not in base]
    pages = max(1, len(t.split()) // 450)
    tirets = 0
    for ligne in t.split('\n'):
        mots = ligne.split()
        if len(mots) < 12 or re.match(r'\s*(objet|subject|re|réf\.?|ref\.?)\s*:', ligne, re.IGNORECASE):
            continue
        # tiret d'étiquette (« Jours 1 à 30 – Comprendre : … ») permis : seuls comptent ceux après le 5e mot
        suite = ' '.join(mots[5:])
        tirets += len(re.findall(r'(?<!\d)\s[—–]\s(?!\d)|—', suite))
    return trouves, structures, (tirets if tirets > pages else 0), admis


def doc_text(path):
    """Texte d'un .docx sans dependance (sans pandoc ni autre outil externe) : paragraphes de document.xml."""
    if path.lower().endswith('.docx'):
        with zipfile.ZipFile(path) as z:
            xml = z.read('word/document.xml').decode('utf-8')
        paras = re.findall(r'<w:p[ >].*?</w:p>', xml, flags=re.DOTALL)
        text = '\n'.join(''.join(re.findall(r'<w:t(?: [^>]*)?>([^<]*)</w:t>', p)) for p in paras)
        if not text.strip():
            raise SystemExit(f'Texte vide extrait de {path} : controle impossible.')
        return html.unescape(text)
    return _read_text(path)


# nombre : groupes de milliers (espace, espace insecable, point ou virgule) puis decimales eventuelles
NUM_RE = re.compile(r'\d{1,3}(?:[ \u00a0\u202f.,]\d{3})+(?:[.,]\d+)?(?!\d)|\d+(?:[.,]\d+)?')
# telephones (+33 6 12 34 56 78, 06.12.34.56.78) et dates (03/12/2026) : retires avant de compter les chiffres
PHONE_TXT = re.compile(r'\+\d{1,3}[\s.]?(?:\(0\)\s?)?\d(?:[\s.-]?\d{1,4}){3,}|\b0\d(?:[\s.-]?\d{2}){4}\b')
DATE_TXT = re.compile(r'\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b')


def nombre(tok):
    """Forme canonique d'un nombre : « 1 200 », « 1,200 », « 1.200 » -> 1200 ; « 4,5 » -> 4.5 ; « 007 » -> 7."""
    s = re.sub(r'[\s\u00a0\u202f]', '', tok)
    if '.' in s and ',' in s:  # le dernier separateur est la virgule decimale
        dec = max(s.rfind('.'), s.rfind(','))
        s = re.sub(r'[.,]', '', s[:dec]) + '.' + s[dec + 1:]
    elif re.fullmatch(r'\d{1,3}(?:[.,]\d{3})+', s):  # groupes de trois chiffres : milliers
        s = re.sub(r'[.,]', '', s)
    else:
        s = s.replace(',', '.')
    ent, _, dec = s.partition('.')
    ent, dec = ent.lstrip('0') or '0', dec.rstrip('0')
    return f'{ent}.{dec}' if dec else ent


def nombres(texte):
    """Ensemble des nombres (forme canonique) d'un texte, telephones et dates exceptes."""
    texte = DATE_TXT.sub(' ', PHONE_TXT.sub(' ', texte or ''))
    return {nombre(t) for t in NUM_RE.findall(texte)}


def chiffres_hors_sources(texte, sources):
    """Nombres du document absents, comme nombres entiers (pas comme sous-chaine), de l'ensemble des sources."""
    admis = nombres(sources) | {nombre(n) for n in PLAN_NUMS}
    return sorted(n for n in nombres(texte) - admis if not re.fullmatch(r'(?:19|20)\d\d', n))


def check_doc(path, *sources):
    """Chiffres absents des sources, formules interdites, marqueurs IA, tics de candidature (tics.json). Code retour 1 si probleme.
    Sources de faits : Story Bank, Modeles_CV.md, career_profile.md et les fichiers passes en argument.
    Le texte de l'offre (--offre <offre.md>, ou tout fichier nomme offre.md) n'est jamais une source de faits :
    ses chiffres repris dans le document sont seulement listes (chiffres_de_l_offre) pour verification."""
    offres, autres, args = [], [], list(sources)
    while args:
        p = args.pop(0)
        if p == '--offre' and args:
            offres.append(args.pop(0))
        elif os.path.basename(p).lower() == 'offre.md':
            offres.append(p)
        else:
            autres.append(p)
    refs = [os.path.join(ROOT, '..', '.claude', 'references', 'story-bank.md'),
            os.path.join(ROOT, '..', 'CV', 'Modeles_CV.md'), os.path.join(ROOT, '..', 'CV', 'career_profile.md')]
    srcs = [*refs, *autres]
    if not os.path.exists(refs[0]):
        print('Story Bank introuvable : controle impossible.', file=sys.stderr)
        sys.exit(2)
    src = ' '.join(doc_text(p) for p in srcs if os.path.exists(p))
    t = doc_text(path)
    nums = chiffres_hors_sources(t, src)
    offre = nombres(' '.join(doc_text(p) for p in offres if os.path.exists(p)))
    low = t.lower()
    lettre, structures, tirets, admis = tics(t)
    issues = {'chiffres_hors_sources': nums,
              'chiffres_de_l_offre': [n for n in nums if n in offre],  # admis seulement s'ils decrivent l'offre (reference...)
              'formules_interdites': [b.strip() for b in BANNED if b in low],
              'marqueurs_ia': [w for w in AI_WORDS if w in low],
              'tics_lettre': lettre,              # un seul suffit (humanizer-candidature)
              'structures': structures,
              'tirets_en_trop': tirets,           # tirets longs ou moyens au-delà d'un par page
              'tics_admis_cv_de_base': admis,     # déjà dans un CV de base validé : signalés, pas bloquants
              'tirets_longs': t.count('—')}
    ok = (not nums and not issues['formules_interdites'] and len(issues['marqueurs_ia']) < 2
          and not lettre and not structures and not tirets)
    _print({'fichier': path, 'ok': ok, **issues})
    sys.exit(0 if ok else 1)


# ---------- tableau de bord (artifact Dashboard) ----------
def progres(state, step, detail=''):
    """Journalise un palier (start|done|wait|fail) pour le tableau de bord."""
    st = load_state()
    st.setdefault('progress', []).append({'at': now(), 'state': state, 'step': step, 'detail': detail})
    st['progress'] = st['progress'][-30:]
    save_state(st)
    print('ok')


RADAR_LABEL = {'poste': 'Poste', 'secteur': 'Secteur', 'taille': 'Taille', 'actionnariat': 'Actionnariat',
               'geographie': 'Géographie', 'seniorite_remuneration': 'Rémunération', 'adequation_parcours': 'Adéquation',
               'concurrence': 'Concurrence'}  # libelles courts des axes du radar (sinon `court`, puis `libelle` de criteres.yaml)


def criteres_rows(ids):
    """Notes 0-1 par critere de criteres.yaml pour chaque offre evaluee (drafts/<id>/evaluation.json), pour le radar
    du tableau de bord. adequation_parcours vient de la matrice, comme dans `score`."""
    crit = _yaml()['criteres']
    offers = load_state()['offers']
    out = []
    for oid in ids:
        p = os.path.join(PIPE, 'drafts', oid, 'evaluation.json')
        if not os.path.exists(p):
            continue
        try:
            ev = _read_json(p, encoding='utf-8-sig')
        except (ValueError, OSError):
            continue
        notes = ev.get('criteres') if isinstance(ev.get('criteres'), dict) else ev  # anciens fichiers sans enveloppe
        if not all(isinstance(notes.get(k), dict) for k in crit):
            continue
        adeq = adequation_matrice(oid, crit.get('adequation_parcours', {}))
        conc = concurrence_note(nb_candidats(oid, offers.get(oid, {}))[0], approche_directe(offers.get(oid, {}), ev))
        for ordre, (k, c) in enumerate(crit.items()):
            note = adeq[0] if k == 'adequation_parcours' and adeq else conc if k == 'concurrence' else notes[k].get('note', 0)
            note = max(0.0, min(1.0, float(note or 0)))
            out.append({'id': oid, 'ordre': ordre, 'critere': k, 'libelle': c.get('court') or RADAR_LABEL.get(k) or c.get('libelle', k), 'poids': c['poids'],
                        'note': note, 'points': round(note * c['poids'], 1)})
    return out


def parametres_rows():
    """Paramètres de la recherche pour la page Paramètres du tableau de bord : criteres.yaml en entier, cibles.yaml sans
    les contacts nominatifs (données personnelles, fichier local). Une ligne = {section, groupe, cle, valeur, poids, ordre}."""
    c = _yaml() or {}
    out = []
    def add(section, cle, valeur='', groupe='', poids=None):
        if isinstance(valeur, (list, tuple)):
            valeur = ', '.join(str(v) for v in valeur)
        out.append({'section': section, 'groupe': groupe, 'cle': str(cle), 'valeur': '' if valeur is None else str(valeur),
                    'poids': poids, 'ordre': len(out)})
    s = c.get('seuils') or {}
    if 'go' in s:
        add('seuil', 'GO', f"score ≥ {s['go']}", poids=s['go'])
    if 'a_discuter' in s:
        add('seuil', 'À DISCUTER', f"{s['a_discuter']} à {s.get('go', 100) - 1}", poids=s['a_discuter'])
        add('seuil', 'NO-GO', f"score < {s['a_discuter']}", poids=0)
    for k, cr in (c.get('criteres') or {}).items():
        add('critere', cr.get('libelle', k), cr.get('regle', ''), groupe=k, poids=cr.get('poids'))
        for note, txt in (cr.get('bareme') or {}).items():
            add('palier', f"{float(note):.1f}", txt, groupe=k)
        for note, txt in (cr.get('exemples') or {}).items():
            add('exemple', f"{float(note):.1f}", txt, groupe=k)
        visa_lbl = {'sans_visa': 'Pas de visa nécessaire', 'sponsor': 'Solution de sponsor', 'demarches_seul': 'Démarches à faire soi-même'}
        for vk, vv in (cr.get('visa') or {}).items():  # coefficient de l'offre, multiplié à la note de zone
            add('visa', visa_lbl.get(vk, vk), vv, groupe=vk)
        if cr.get('ponderation'):
            add('regle', 'Pondération', ' ; '.join(f"{a} × {b}" for a, b in cr['ponderation'].items()), groupe=k)
    for e in c.get('eliminatoires') or []:
        add('eliminatoire', e)
    p = c.get('prospection') or {}
    for k, lbl in (('max_offres_par_passage', 'Offres max. par passage'), ('fenetre_heures', 'Fenêtre de publication (heures)'),
                   ('veille_quotidienne', 'Veille quotidienne')):
        if k in p:
            add('prospection', lbl, p[k])
    for t in p.get('postes') or []:
        add('poste', t)
    for k in sorted(k for k in p if k.startswith('mots_cles')):  # mots_cles, mots_cles_<pays>
        add('prospection', ('Mots-clés ' + k[len('mots_cles'):].replace('_', ' ')).strip(), p[k])
    for nom_pays, txt in (p.get('pays') or {}).items():
        add('pays', nom_pays.replace('_', ' '), txt)
    lbl = {'max_candidats': 'Candidats max.', 'pays_exclus': 'Pays exclus', 'pays_exclus_sauf': 'Pays exclus sauf secteur visé','lieux_exclus': 'Lieux exclus', 'langues_acceptees': 'Langues acceptées',
           'titres_exclus': 'Titres exclus', 'titres_requis': 'Titres requis (un au moins)', 'titres_forts': 'Titres forts (neutralisent les exclusions)',
           'salaire_min_k': 'Fixe minimal affiché (k€)', 'textes_exclus': 'Textes exclus'}
    for k, v in (c.get('prefiltre') or {}).items():
        add('prefiltre', lbl.get(k, k), v)
    try:  # niveau effectif par pays, pour la carte (bloc geographie_zones de criteres.yaml)
        import geo
        for z in geo.zone_rows():
            add('zone', z['cle'], z['valeur'], groupe=z['groupe'])
    except Exception as e:  # la carte n'empêche jamais l'export
        print(f"zones geographiques ignorees : {e}", file=sys.stderr)
    cib = os.path.join(PIPE, 'cibles.yaml')
    if os.path.exists(cib):
        cb = _yaml(cib) or {}
        for e in cb.get('entreprises') or []:
            add('entreprise', e.get('nom', ''), e.get('statut', ''), groupe=e.get('secteur', ''))
        for e in cb.get('cabinets') or []:  # sans `contacts`
            add('cabinet', e.get('nom', ''), f"{len(e.get('offres') or [])} offre(s) ; dernier contact {e.get('dernier_contact', '')} ; relance {e.get('prochaine_relance', '')}")
    return out


PREP_DOC = re.compile(r'carte|r[ée]ponse|prep|entretien|pitch|plan.?90|questions', re.IGNORECASE)


def dossier_candidature(o):
    """Dossier de l'offre sous Candidatures/ : champ folder (avec ou sans le prefixe Candidatures/), sinon le nom de l'entreprise."""
    f = (o.get('folder') or '').strip().replace('\\', '/')
    f = re.sub(r'^Candidatures/', '', f).strip('/')
    # rester sous Candidatures/ : ni chemin absolu (« C:/... »), ni remontée (« .. »)
    if re.match(r'^[A-Za-z]:', f) or '..' in f.split('/'):
        f = ''
    if f and os.path.isdir(os.path.join(CANDIDATURES, f)):
        return f
    co = first(o.get('company') or '')
    if co and os.path.isdir(CANDIDATURES):
        for d in sorted(os.listdir(CANDIDATURES)):
            if norm(d).replace(' ', '').startswith(co) and os.path.isdir(os.path.join(CANDIDATURES, d)):
                return d
    return ''


def docs_prep(dossier):
    """Documents de préparation d'entretien du dossier (carte mentale, réponses, pitch…) : un nom par document, le PDF en priorité."""
    if not dossier:
        return []
    noms = {}
    for n in sorted(os.listdir(os.path.join(CANDIDATURES, dossier))):
        base, ext = os.path.splitext(n)
        if ext.lower() not in ('.pdf', '.docx', '.html', '.md') or not PREP_DOC.search(base) or n.startswith('~'):
            continue
        if base not in noms or ext.lower() == '.pdf':
            noms[base] = n
    return list(noms.values())


def entretiens_rows(st):
    """Entretiens des 14 derniers jours et des 30 prochains, avec dossier et documents de préparation (onglet « Agenda »)."""
    t, maint = today(), now()[:16]
    rows = []
    for o in st['offers'].values():
        itws = o.get('interviews') or []
        if not itws:
            continue
        dos = dossier_candidature(o)
        docs = docs_prep(dos)
        for i in itws:
            at = str(i.get('at') or '')
            if not at or not ((t - timedelta(days=14)).isoformat() <= at[:10] <= (t + timedelta(days=30)).isoformat()):
                continue
            statut = i.get('statut') or ''
            passe = at[:16].replace(' ', 'T') < maint if len(at) > 10 else at[:10] < t.isoformat()
            rows.append({'id': str(o['id']), 'entreprise': o.get('company') or '', 'poste': o.get('role') or '', 'etape': o.get('stage') or '',
                         'at': at[:16].replace('T', ' '), 'avec': i.get('with') or '', 'format': i.get('format') or '',
                         'statut': statut, 'bilan': i.get('bilan') or '',
                         'a_debriefer': bool(passe and statut in ('', 'prévu')),
                         'dossier': f'Recherche/Candidatures/{dos}' if dos else '', 'documents': ' | '.join(docs),
                         'action': o.get('next_action') or ''})
    return sorted(rows, key=lambda r: r['at'])


PALIER_FR = {'start': 'en cours', 'done': 'fait', 'wait': 'en attente', 'fail': 'échec'}


def _offre_dashboard(o, st, jour):
    """Ligne « offre » du tableau de bord : carte du kanban, fiche offre et filtres.
    Les prospects sans entreprise (carte LinkedIn muette) restent visibles, sinon ils échappent au tri."""
    # entretien affiché : le prochain à venir, sinon le dernier passé
    itv = sorted(o.get('interviews') or [], key=lambda i: i.get('at', ''))
    nxt = next((i for i in itv if i.get('at', '')[:10] >= jour), None) or (itv[-1] if itv else None)
    return {'id': str(o.get('id')), 'entreprise': o.get('company') or '(entreprise inconnue)', 'poste': o.get('role') or '',
            'pays': o.get('country') or '', 'etape': o.get('stage') or '', 'statut': o.get('status') or '',
            'score': o.get('score'), 'verdict': o.get('verdict') or '',
            'relance': (o.get('followup_on') or '')[:10], 'action': o.get('next_action') or '',
            'entretien': nxt['at'][:16].replace('T', ' ') if nxt else '',
            'entretien_avec': (nxt.get('with') or '') if nxt else '',
            'pays_n': norm_country(o.get('country')), 'source': norm_source(o.get('source')), 'langue': o.get('language') or '',
            'candidature': (o.get('applied_on') or '')[:10], 'lien': o.get('link') or '', 'dossier': o.get('folder') or '',
            # catégorie « À discuter » ; jamais pour une offre close
            'discuter': (o.get('discuter') or '') if o.get('stage') not in CLOSED else '',
            'jours_sans_action': _days_since(o.get('updated_at') or o.get('applied_on') or o.get('date_found')),
            'mail': mail_etat(o, st) if o.get('stage') == 'Candidaté' else '',
            'relances': ' '.join(f"{f['kind']}:{'fait' if f.get('done') else f['due']}" for f in o.get('followups') or [])}


def _echeances(o, jour):
    """Relance d'une offre active et entretiens à venir."""
    if o.get('stage') in ACTIVE and o.get('followup_on'):
        yield {'date': o['followup_on'][:10], 'type': 'Relance', 'id': str(o['id']),
               'entreprise': o.get('company') or '', 'detail': o.get('next_action') or ''}
    for i in o.get('interviews', []):
        # un entretien qui a un statut (fait, reporté…) n'est plus une échéance, même le jour même (comme `due` → a_debriefer)
        if i.get('at', '')[:10] >= jour and not i.get('statut'):
            yield {'date': i['at'][:16].replace('T', ' '), 'type': 'Entretien', 'id': str(o['id']),
                   'entreprise': o.get('company') or '', 'detail': f"{i.get('with', '')} {i.get('format', '')}".strip()}


def export_dashboard():
    """Ecrit pipeline/dashboard/pipeline.json : une ligne par enregistrement, colonne `table` (offre, echeance, palier,
    reponse, stat, critere, parametre, entretien), a partir de la base."""
    st = load_state()
    out = os.path.join(PIPE, 'dashboard')
    os.makedirs(out, exist_ok=True)
    jour = today().isoformat()
    offres = [_offre_dashboard(o, st, jour) for o in st['offers'].values()]
    depuis = (today() - timedelta(days=30)).isoformat()
    ech = sorted((e for o in st['offers'].values() for e in _echeances(o, jour) if e['date'][:10] >= depuis),
                 key=lambda e: e['date'])
    pal = [{'heure': p['at'].replace('T', ' ')[:16], 'etat': PALIER_FR.get(p['state'], p['state']), 'palier': p['step'],
            'detail': p.get('detail', '')} for p in reversed(st.get('progress', []))]
    rep = [{'thread': r.get('thread') or '', 'id': r.get('id') or '', 'entreprise': r.get('company') or '',
            'type': r.get('type') or '', 'resume': r.get('summary') or '', 'date': (r.get('date') or '')[:10],
            'proposition': r.get('proposal') or ''}
           for r in st.get('responses', []) if not r.get('handled')]
    itw_rows = entretiens_rows(st)
    s = stats_rows(st)
    crit_rows = criteres_rows([o['id'] for o in offres])
    # Un seul fichier, une ligne par enregistrement, `table` dit lequel : un seul envoi par mise a jour du tableau de bord.
    rows = ([{'table': 'offre', **o} for o in offres] + [{'table': 'echeance', **e} for e in ech] +
            [{'table': 'palier', **p} for p in pal] + [{'table': 'reponse', **r} for r in rep] + [{'table': 'stat', **x} for x in s] +
            [{'table': 'critere', **c} for c in crit_rows] + [{'table': 'parametre', **x} for x in parametres_rows()] +
            [{'table': 'entretien', **e} for e in itw_rows])
    _write_text(os.path.join(out, 'pipeline.json'), json.dumps(rows, ensure_ascii=False))
    print(json.dumps({'offres': len(offres), 'echeances': len(ech), 'paliers': len(pal), 'reponses': len(rep), 'stats': len(s),
                      'fichier': os.path.join(out, 'pipeline.json')}))


# ---------- statistiques de conversion ----------
_PAYS = None


def norm_country(c):
    """Un seul libellé par pays (index géographique + `pays_alias` de utilisateur.json) ; précisions entre parenthèses (hybride, sur site, région...) ignorées."""
    global _PAYS
    if _PAYS is None:
        _PAYS = pays.table(USER.get('pays_alias') or {})
    c = re.sub(r'\s*\(.*$', '', str(c or '')).strip()
    return _PAYS.get(norm(c), c or '?')


def norm_source(s):
    n = norm(s)
    if not n:
        return 'Tracker (historique)'
    if 'approche' in n or 'chasseur' in n:  # recruteur ou entreprise venu vers l'utilisateur, quel que soit son nom
        return 'Approche directe'
    if n.startswith('veille') or any(k in n for k in ('websearch', *[norm(x) for x in USER.get('sources_veille') or []])):  # outils de la veille
        return 'Veille quotidienne'
    if 'linkedin' in n:  # offres sauvegardées, alertes, recherches : une seule catégorie
        return 'LinkedIn Jobs'
    return s.strip()


def _days_since(d):
    try:
        return (today() - date.fromisoformat(str(d)[:10])).days
    except (TypeError, ValueError):
        return None


def score_band(s):
    if not isinstance(s, (int, float)):
        return 'non noté'
    return '85+' if s >= 85 else '70–84' if s >= 70 else '55–69' if s >= 55 else '< 55'


def _funnel(offers):
    ev = [o for o in offers if o.get('stage') != 'Prospect']
    # candidatures ET approches directes (cabinet ou entreprise venu chercher l'utilisateur), comme le Sankey du tableau de bord :
    # date de candidature, ou étape Candidaté/Entretien/Offre, ou un entretien, ou une approche directe.
    # Contacté précède Candidaté : un contact sans candidature n'est plus compté ici.
    ap = [o for o in ev if o.get('applied_on') or o.get('stage') in ('Candidaté', 'Entretien', 'Offre') or o.get('interviews') or approche_directe(o)]
    rp = [o for o in ap if o.get('stage') in ('Entretien', 'Offre', 'Refus') or o.get('interviews') or o.get('responded')]
    it = [o for o in ap if o.get('stage') in ('Entretien', 'Offre') or o.get('interviews')]
    of = [o for o in ap if o.get('stage') == 'Offre']
    pct = lambda a, b: round(100 * len(a) / len(b)) if b else None
    return {'evaluees': len(ev), 'candidatures': len(ap), 'reponses': len(rp), 'entretiens': len(it), 'offres': len(of),
            'taux_reponse': pct(rp, ap), 'taux_entretien': pct(it, ap)}


def stats_rows(st):
    """Lignes plates : une par (dimension, valeur) avec l'entonnoir de conversion."""
    offers = list(st['offers'].values())
    rows = [{'dimension': 'total', 'valeur': 'Toutes', **_funnel(offers)}]
    dims = {'source': lambda o: norm_source(o.get('source')), 'pays': lambda o: norm_country(o.get('country')),
            'score': lambda o: score_band(o.get('score')), 'langue': lambda o: (o.get('language') or '?').upper()[:2]}
    for d, key in dims.items():
        groups = {}
        for o in offers:
            groups.setdefault(key(o), []).append(o)
        for v, g in sorted(groups.items(), key=lambda x: -len(x[1])):
            f = _funnel(g)
            if f['evaluees']:
                rows.append({'dimension': d, 'valeur': v, **f})
    return rows


def stats(md=False):
    st = load_state()
    rows = stats_rows(st)
    if not md:
        _print(rows)
        return
    out = os.path.join(PIPE, 'stats')
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f'stats_{today().isoformat()}.md')
    lines = [f'# Statistiques du pipeline – {today().strftime("%d/%m/%Y")}', '',
             'Réponse = entretien, offre ou refus après candidature. Petits effectifs : lire les taux avec prudence.', '']
    for d in ('total', 'source', 'pays', 'score', 'langue'):
        lines += [f'## {d.capitalize()}', '', '| Valeur | Offres vues | Candidatures | Réponses | Entretiens | Taux réponse | Taux entretien |', '|---|---|---|---|---|---|---|']
        for r in rows:
            if r['dimension'] == d:
                t = lambda x: '—' if x is None else f'{x} %'
                lines.append(f"| {r['valeur']} | {r['evaluees']} | {r['candidatures']} | {r['reponses']} | {r['entretiens']} | {t(r['taux_reponse'])} | {t(r['taux_entretien'])} |")
        lines.append('')
    _write_text(path, '\n'.join(lines))
    print(path)


# ---------- reponses Gmail ----------
EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
# messageries personnelles : domaines mondiaux + clé domaines_mail_perso de utilisateur.json
FREEMAIL = {'gmail.com', 'outlook.com', 'hotmail.com', 'yahoo.com', 'live.com', 'icloud.com', 'proton.me', 'protonmail.com',
            *[str(d).lower() for d in USER.get('domaines_mail_perso') or []]}


def gmail_query(days=3):
    """Requete Gmail sur les adresses et domaines des contacts des offres actives (Candidaté, Contacté, Entretien)."""
    st = load_state()
    terms, index = set(), {}
    for o in st['offers'].values():
        if o.get('stage') not in ACTIVE:
            continue
        for e in EMAIL_RE.findall(' '.join(str(o.get(k) or '') for k in ('contacts_text', 'contact_channel', 'notes'))):
            e = e.lower().rstrip('.')
            dom = e.split('@')[1]
            t = e if dom in FREEMAIL else dom
            terms.add(t)
            index.setdefault(t, set()).add(o['id'])
    q = f"newer_than:{days}d -from:me ({' OR '.join(f'from:{t}' for t in sorted(terms))})" if terms else ''
    avec_adresse = set().union(*index.values())
    _print({'query': q, 'index': {k: sorted(v) for k, v in sorted(index.items())},
            'sans_adresse': sorted(o['id'] for o in st['offers'].values()
                                   if o.get('stage') in ACTIVE and o['id'] not in avec_adresse)})


REPLY_TYPES = {'refus', 'invitation', 'question', 'accuse', 'autre'}


def mail_etat(o, st):
    """Offre à l'étape Candidaté : 'reponse' (📨) si un refus, une invitation ou une question est arrivé,
    'contacte' (✉️) si une relance est faite ou un message envoyé (followup_sent « Yes – … »), sinon ''.
    Recalculé à chaque export, donc suit les mises à jour (/reponses, done, set). Même règle que mailState() du mod."""
    oid = str(o.get('id'))
    if o.get('responded') or any(str(r.get('id')) == oid and r.get('type') in ('invitation', 'question', 'refus') for r in st.get('responses', [])):
        return 'reponse'
    if str(o.get('followup_sent') or '').lower().startswith('yes') or any(f.get('done') and f.get('kind') != 'Écarter' for f in o.get('followups') or []):
        return 'contacte'
    return ''


def reponses(path):
    """Ajoute les reponses classees (drafts/_reponses_<date>.json) aux decisions en attente, sans doublon de fil."""
    new = _lire_echange(path)
    exiger('reponses', new, path)
    st = load_state()
    have = {r.get('thread') for r in st.get('responses', [])}
    added = []
    for r in new:
        if r.get('thread') in have or r.get('type') not in REPLY_TYPES or r.get('type') == 'autre':
            continue
        r['added_at'] = now()
        o = st['offers'].get(str(r.get('id')))
        # accuse de reception, ou invitation deja traduite dans l'etape : rien a decider
        if r['type'] == 'accuse' or (r['type'] == 'invitation' and o and o.get('stage') in ('Entretien', 'Offre')):
            r['handled'] = now()
        st.setdefault('responses', []).append(r)
        if o and r['type'] in ('refus', 'invitation', 'question'):  # Gmail ou messagerie LinkedIn (thread « linkedin:… »)
            o['responded'] = True
        added.append(r)
    st['responses'] = st.get('responses', [])[-100:]
    log(st, f'{len(added)} reponses ajoutees')
    save_state(st)
    _print({'a_decider': [f"#{r.get('id')} {r.get('company')} : {r['type']}" for r in added if not r.get('handled')],
            'classees_sans_decision': sum(1 for r in added if r.get('handled'))})


def reponse_ok(thread):
    st = load_state()
    for r in st.get('responses', []):
        if r.get('thread') == thread:
            r['handled'] = now()
    save_state(st)
    print('ok')


# ---------- contrôle et restauration de la base ----------
def _date_ok(v, heure=False):
    if v in (None, ''):
        return True
    try:
        (datetime.fromisoformat if heure else date.fromisoformat)(str(v)[:16] if heure else str(v)[:10])
        return True
    except ValueError:
        return False


def check_data_rows(st, db_path=None):
    """Contrôles de cohérence, lecture seule : (problèmes, avertissements), chacun une liste de textes."""
    pb, av = [], []
    if db_path and os.path.exists(db_path):
        con = sqlite3.connect(db_path)
        try:
            r = con.execute('PRAGMA integrity_check').fetchone()[0]
        finally:
            con.close()
        if r != 'ok':
            pb.append(f'base SQLite abîmée : {r} (voir `restore`)')
    nos = {}
    for oid, o in st['offers'].items():
        t = f"#{oid} {o.get('company') or '?'}"
        if str(o.get('id', oid)) != str(oid):
            pb.append(f"{t} : id interne {o.get('id')} différent de la clé")
        if o.get('stage') not in STAGES:
            pb.append(f"{t} : étape inconnue {o.get('stage')!r}")
        if o.get('status') and o['status'] not in STATUSES:
            pb.append(f"{t} : statut inconnu {o['status']!r}")
        elif o.get('status') in CLOSED_STATUSES and o.get('stage') not in CLOSED:
            av.append(f"{t} : statut {o['status']} mais étape {o.get('stage')}")
        elif o.get('stage') in CLOSED and o.get('status') and o['status'] not in CLOSED_STATUSES:
            av.append(f"{t} : étape {o['stage']} mais statut {o['status']}")
        if o.get('no') is not None:
            nos.setdefault(o['no'], []).append(oid)
        sc = o.get('score')
        if sc is not None and not (isinstance(sc, (int, float)) and 0 <= sc <= 100):
            pb.append(f"{t} : score hors 0-100 ({sc!r})")
        for k in ('applied_on', 'date_found', 'followup_on'):
            if not _date_ok(o.get(k)):
                av.append(f"{t} : date illisible {k}={o.get(k)!r}")
        for f in o.get('followups') or []:
            if not _date_ok(f.get('due')):
                pb.append(f"{t} : relance {f.get('kind')} sans date lisible ({f.get('due')!r})")
        for i in o.get('interviews') or []:
            if not _date_ok(i.get('at'), heure=True):
                pb.append(f"{t} : entretien sans date lisible ({i.get('at')!r})")
        if o.get('stage') not in CLOSED and o.get('folder') and not dossier_candidature(o):
            av.append(f"{t} : dossier introuvable {o['folder']!r}")
    for no, ids in nos.items():
        if len(ids) > 1:
            pb.append(f"numéro de tracker {no} porté par {', '.join('#' + i for i in ids)}")
    mirror = _read_json(STATE, None)
    if mirror is None:
        av.append('miroir state.json absent : lancer `sync`')
    else:
        actives = {k for k, o in st['offers'].items() if not is_archivable(o)}
        if set(mirror.get('offers', {})) != actives:
            av.append('miroir state.json en retard sur la base : lancer `sync`')
    return pb, av


def check_data():
    st = load_state()
    pb, av = check_data_rows(st, DB)
    _print({'ok': not pb, 'offres': len(st['offers']), 'problemes': pb, 'avertissements': av})


def restore(name=None):
    """Sans argument : liste les copies de la base. Avec un nom : remet cette copie en place,
    après avoir sauvé la base actuelle sous backups/pipeline_avant-restore_<horodatage>.db, puis régénère le miroir."""
    d = os.path.join(PIPE, 'backups')
    copies = sorted((f for f in os.listdir(d) if f.startswith('pipeline_') and f.endswith('.db')), reverse=True)         if os.path.isdir(d) else []
    if not name:
        out = []
        for f in copies:
            try:
                n = len(db.load(os.path.join(d, f))['offers'])
            except Exception as e:  # copie illisible : la signaler sans s'arrêter
                n = f'illisible ({e.__class__.__name__})'
            out.append({'fichier': f, 'offres': n, 'modifie': datetime.fromtimestamp(os.path.getmtime(os.path.join(d, f))).isoformat(timespec='minutes')})
        _print({'base_actuelle': len(load_state()['offers']) if os.path.exists(DB) else None, 'copies': out})
        return
    src = name if os.path.isabs(name) else os.path.join(d, os.path.basename(name))
    if not os.path.exists(src):
        raise SystemExit(f'copie introuvable : {name}')
    st = db.load(src)  # lève une erreur si la copie est illisible : rien n'est touché
    st.pop('schema', None)
    pb, _ = check_data_rows(st)
    saved = None
    if os.path.exists(DB):
        saved = os.path.join(d, f"pipeline_avant-restore_{datetime.now().strftime('%Y%m%d%H%M%S')}.db")
        db.backup(DB, saved)
        os.remove(DB)
    log(st, f'restore {os.path.basename(src)}')
    save_state(st)
    _print({'restaure': os.path.basename(src), 'offres': len(st['offers']),
            'ancienne_base': saved and os.path.basename(saved), 'problemes': pb})


FIND_FIELDS = ('company', 'role', 'location', 'country', 'contacts_text', 'contact_channel', 'job_ref', 'link', 'source', 'notes', 'next_action')


def _plain(s):
    """Minuscules sans accents, pour une recherche tolérante (« Societe » trouve « Société »)."""
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', str(s)) if unicodedata.category(c) != 'Mn').lower()


def find_rows(st, terms):
    """Offres dont l'id est exactement un des termes, ou dont un champ texte contient tous les termes."""
    q = [_plain(t) for t in terms if t.strip()]
    offers = st['offers']
    if len(q) == 1 and q[0] in {k.lower() for k in offers}:  # un id connu : cette offre seule (pas les ref. qui contiennent ces chiffres)
        offers = {k: v for k, v in offers.items() if k.lower() == q[0]}
    rows = []
    for oid, o in offers.items():
        hay = ' | '.join(_plain(o.get(k)) for k in FIND_FIELDS if o.get(k) not in (None, ''))
        if (len(q) == 1 and oid.lower() == q[0]) or (q and all(t in hay for t in q)):
            rows.append({'id': oid, 'company': o.get('company'), 'role': o.get('role'), 'stage': o.get('stage'),
                         'status': o.get('status'), 'score': o.get('score'), 'followup_on': o.get('followup_on')})
    return rows


def find(terms):
    """Recherche en lecture seule (entreprise, poste, lieu, contacts, référence, notes) : évite de lire pipeline.db à la main."""
    if not terms:
        raise SystemExit('usage : pipeline.py find <texte> [...]')
    _print(find_rows(load_state(), terms))


def main(a):
    if len(a) > 1 and a[0] in ('show', 'set', 'score', 'applied', 'done', 'ats', 'brief'):
        a = [a[0], resolve_id(a[1])] + a[2:]
    try:  # console Windows en cp1252 : sortie en UTF-8 pour ne pas planter sur un caractere rare
        sys.stdout.reconfigure(encoding='utf-8')
    except (AttributeError, ValueError):
        pass
    if not a:
        print(__doc__)
        return
    cmd, arg = a[0], (lambda i, d=None: a[i] if len(a) > i else d)
    commands = {
        'sync': lambda: sync('--dry-run' in a),
        'dedupe': lambda: dedupe(a[1]),
        'prefiltre': lambda: prefiltre(a[1]),
        'ats': lambda: ats(a[1], a[2]),
        'add-prospects': lambda: add_prospects(a[1], use_seen='--from-veille' not in a),
        'score': lambda: score(a[1], a[2]),
        'set': lambda: set_from(a[1], a[3]) if a[2:3] == ['--from'] else set_fields(a[1], a[2:]),
        'applied': lambda: applied(a[1], arg(2)),
        'done': lambda: done(a[1], a[2]),
        'due': due,
        'progres': lambda: progres(a[1], a[2], ' '.join(a[3:])),
        'export-dashboard': export_dashboard,
        'geo-apply': lambda: __import__('geo').apply(a[1], dry='--dry-run' in a),
        'geo-zones': lambda: print(json.dumps(__import__('geo').zone_rows(), ensure_ascii=False)),
        'stats': lambda: stats('--md' in a),
        'gmail-query': lambda: gmail_query(int(arg(1, 3))),
        'reponses': lambda: reponses(a[1]),
        'reponse-ok': lambda: reponse_ok(a[1]),
        'check': lambda: check_doc(a[1], *a[2:]),
        'migrate': migrate,
        'check-data': check_data,
        'validate': lambda: validate(a[1], arg(2)),
        'brief': lambda: brief(a[1], a[2]),
        'check-criteres': lambda: _print({'ok': True, 'cles': sorted(_yaml() or {})}),  # YAML lisible (sans py -c)
        'restore': lambda: restore(arg(1)),
        'find': lambda: find(a[1:]),
        'show': lambda: print(json.dumps(load_state()['offers'][a[1]], ensure_ascii=False, separators=(',', ':'))),
    }
    try:
        commands.get(cmd, lambda: print(__doc__))()
    except db.Conflit as e:  # écriture concurrente sur la même offre : rien n'a été écrit
        raise SystemExit(f'Conflit d’écriture : {e}') from None


if __name__ == '__main__':
    main(sys.argv[1:])
