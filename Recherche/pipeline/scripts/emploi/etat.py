"""Migration, restauration et contrôle de cohérence de la base."""
import os
import shutil
import sqlite3
from datetime import date, datetime

import db

from . import commun, tableau


def migrate():
    """Import unique de l'ancien format (state*.json) dans pipeline.db ; les anciens fichiers vont dans backups/avant-sqlite/."""
    if os.path.exists(commun.DB):
        raise SystemExit('pipeline.db existe deja : rien a migrer.')
    st = commun.load_state_json()
    for o in st['offers'].values():
        o.pop('base', None)  # base de la fusion a 3 voies : inutile, le tracker n'est plus qu'un export
    st.pop('tracker_sig', None)
    n = len(st['offers'])
    commun.log(st, f'migration vers pipeline.db : {n} offres')
    commun.save_state(st)
    check = commun.load_state()
    if len(check['offers']) != n:
        raise SystemExit(f'Migration incomplete : {len(check["offers"])} offres relues sur {n}.')
    d = os.path.join(commun.PIPE, 'backups', 'avant-sqlite')
    os.makedirs(d, exist_ok=True)
    for f in (commun.ARCHIVE, commun.BASES):
        if os.path.exists(f):
            shutil.move(f, os.path.join(d, os.path.basename(f)))
    commun._print({'migre': n, 'base': commun.DB, 'anciens_fichiers': d})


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
        if o.get('stage') not in commun.STAGES:
            pb.append(f"{t} : étape inconnue {o.get('stage')!r}")
        if o.get('status') and o['status'] not in commun.STATUSES:
            pb.append(f"{t} : statut inconnu {o['status']!r}")
        elif o.get('status') in commun.CLOSED_STATUSES and o.get('stage') not in commun.CLOSED:
            av.append(f"{t} : statut {o['status']} mais étape {o.get('stage')}")
        elif o.get('stage') in commun.CLOSED and o.get('status') and o['status'] not in commun.CLOSED_STATUSES:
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
        if o.get('stage') not in commun.CLOSED and o.get('folder') and not tableau.dossier_candidature(o):
            av.append(f"{t} : dossier introuvable {o['folder']!r}")
    for no, ids in nos.items():
        if len(ids) > 1:
            pb.append(f"numéro de tracker {no} porté par {', '.join('#' + i for i in ids)}")
    mirror = commun._read_json(commun.STATE, None)
    if mirror is None:
        av.append('miroir state.json absent : lancer `sync`')
    else:
        actives = {k for k, o in st['offers'].items() if not commun.is_archivable(o)}
        if set(mirror.get('offers', {})) != actives:
            av.append('miroir state.json en retard sur la base : lancer `sync`')
    return pb, av


def check_data():
    st = commun.load_state()
    pb, av = check_data_rows(st, commun.DB)
    commun._print({'ok': not pb, 'offres': len(st['offers']), 'problemes': pb, 'avertissements': av})


def restore(name=None):
    """Sans argument : liste les copies de la base. Avec un nom : remet cette copie en place,
    après avoir sauvé la base actuelle sous backups/pipeline_avant-restore_<horodatage>.db, puis régénère le miroir."""
    d = os.path.join(commun.PIPE, 'backups')
    copies = sorted((f for f in os.listdir(d) if f.startswith('pipeline_') and f.endswith('.db')), reverse=True)         if os.path.isdir(d) else []
    if not name:
        out = []
        for f in copies:
            try:
                n = len(db.load(os.path.join(d, f))['offers'])
            except Exception as e:  # copie illisible : la signaler sans s'arrêter
                n = f'illisible ({e.__class__.__name__})'
            out.append({'fichier': f, 'offres': n, 'modifie': datetime.fromtimestamp(os.path.getmtime(os.path.join(d, f))).isoformat(timespec='minutes')})
        commun._print({'base_actuelle': len(commun.load_state()['offers']) if os.path.exists(commun.DB) else None, 'copies': out})
        return
    src = name if os.path.isabs(name) else os.path.join(d, os.path.basename(name))
    if not os.path.exists(src):
        raise SystemExit(f'copie introuvable : {name}')
    st = db.load(src)  # lève une erreur si la copie est illisible : rien n'est touché
    st.pop('schema', None)
    pb, _ = check_data_rows(st)
    saved = None
    if os.path.exists(commun.DB):
        saved = os.path.join(d, f"pipeline_avant-restore_{datetime.now().strftime('%Y%m%d%H%M%S')}.db")
        db.backup(commun.DB, saved)
        os.remove(commun.DB)
    commun.log(st, f'restore {os.path.basename(src)}')
    commun.save_state(st)
    commun._print({'restaure': os.path.basename(src), 'offres': len(st['offers']),
            'ancienne_base': saved and os.path.basename(saved), 'problemes': pb})
