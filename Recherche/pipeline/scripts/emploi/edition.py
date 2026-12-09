"""Modifications d’une offre (set, applied, done), échéances (due) et recherche (find)."""
import json
import re
from datetime import date, datetime, timedelta

from . import commun, contrats

# ---------- edition ----------
# nom de dossier sous Candidatures/ : lettres, chiffres, espace, . & ' - ; un seul niveau, « / » final permis
FOLDER_RE = re.compile(r"(?!\.)[\w .&'-]+/?")


def _valider(k, v):
    """Controle commun a `set` et `set --from`. Renvoie la valeur (eventuellement normalisee) ou arrete le script."""
    if k in ('id', 'no'):
        raise SystemExit(f"{k} ne se change pas par set (attribue par le script)")
    if not re.fullmatch(r'[A-Za-z_][\w]*', k):
        raise SystemExit(f'Cle invalide : {k!r}')
    if k == 'stage' and v not in commun.STAGES:
        raise SystemExit(f'Etape inconnue: {v} (attendu: {commun.STAGES})')
    if k == 'status' and v not in commun.STATUSES:
        raise SystemExit(f'Statut inconnu: {v} (attendu: {commun.STATUSES})')
    if k == 'folder' and v not in (None, ''):
        f = re.sub(r'^Candidatures/', '', str(v).strip().replace('\\', '/'))
        if '..' in f or not FOLDER_RE.fullmatch(f):
            raise SystemExit(f"Dossier refuse : {v!r} (un seul nom sous Candidatures/, ex. « Acme/ » : "
                             "lettres, chiffres, espace, . & ' -, sans « .. », lecteur ni sous-dossier)")
        v = f
    if k == 'interviews' and not (isinstance(v, list) and all(isinstance(x, dict) for x in v)):
        raise SystemExit('interviews : liste d\'objets attendue ([{"at": "AAAA-MM-JJTHH:MM", ...}])')
    return commun._sans_surrogates(v)


def _appliquer(oid, items, origine='set'):
    st = commun.load_state()
    o = st['offers'][oid]
    for k, v in items:
        o[k] = _valider(k, v)
    if o.get('stage') in commun.CLOSED:  # offre close : plus aucune relance à venir ; les faites restent
        o['followups'] = commun.done_followups(o)
        o['followup_on'] = None
        o['discuter'] = None
    if o.get('no_tracker') and o.get('stage') != 'Écartée':
        o.pop('no_tracker')  # écartée par le préfiltre puis rétablie : elle retourne dans l'export Excel
    o['updated_at'] = commun.now()
    commun.log(st, f'{origine} {oid} ' + ' '.join(k for k, _ in items))
    commun.save_state(st)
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
    data = commun._lire_echange(path)
    if not isinstance(data, dict) or not data:
        raise SystemExit(f'{path} : objet JSON {{"cle": valeur, ...}} non vide attendu.')
    interdites = sorted(k for k in data if k in commun.SCRIPT_KEYS)
    if interdites:
        raise SystemExit(f'Cles refusees dans --from (fixees par les scripts) : {interdites}')
    contrats.exiger('set', data, path)
    _appliquer(oid, list(data.items()), origine='set --from')


def applied(oid, d=None):
    st = commun.load_state()
    o = st['offers'][oid]
    o['applied_on'] = d or commun.today().isoformat()
    o['pipeline_managed'] = True
    o['status'] = 'Applied'
    o['stage'] = 'Candidaté'
    commun.compute_followups(o)
    o['followup_on'] = commun.next_followup(o)['due']
    commun.log(st, f'candidature {oid} le {o["applied_on"]}')
    commun.save_state(st)
    print(json.dumps(o['followups'], ensure_ascii=False))


def done(oid, kind):
    st = commun.load_state()
    o = st['offers'][oid]
    for f in o.get('followups', []):
        if f['kind'] == kind:
            f['done'] = True
            f['done_on'] = commun.today().isoformat()
    nf = commun.next_followup(o)
    o['followup_on'] = nf['due'] if nf else None
    commun.save_state(st)
    print(json.dumps(o['followups'], ensure_ascii=False))


ACTIVE = {'Candidaté', 'Contacté', 'Entretien'}


def due():
    st = commun.load_state()
    t = commun.today()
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
                    if f['kind'] == commun.DISCARD_KIND and o.get('stage') == 'Entretien':
                        break  # en entretien : pas de proposition d'ecarter
                    d = date.fromisoformat(f['due'])
                    item = {'id': o['id'], 'company': o.get('company'), 'role': o.get('role'),
                            'kind': f['kind'], 'due': f['due'], 'days_late': (t - d).days}
                    if f['kind'] == commun.DISCARD_KIND:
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
    commun._print({'late': sorted(late, key=lambda x: -x['days_late']), 'today': today_l,
            'interviews_48h': itw, 'a_debriefer': debrief})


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
    commun._print(find_rows(commun.load_state(), terms))
