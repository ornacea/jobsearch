"""Offres candidates : dédoublonnage, préfiltre sans modèle, ajout au pipeline."""
import os
import re

from . import commun, contrats


# ---------- dedupe / prospects ----------
def first(company):
    """Premier mot significatif du nom (Exemple / Exemple Staffing Solutions -> exemple)."""
    w = [x for x in commun.norm(company).split() if len(x) > 2 and x not in ('the', 'les', 'groupe', 'group', 'via')]
    return w[0] if w else ''


STOP_ROLE = {'h', 'f', 'hf', 'm', 'w', 'de', 'du', 'des', 'la', 'le', 'les', 'et', 'and', 'of', 'the', 'en', 'pour', 'a', 'un', 'une'}


def employer(company):
    """Employeur reel : le client nomme dans « Cabinet (client : X) », sinon l'entreprise. Premier mot significatif."""
    m = re.search(r'client\s*:\s*([^)]+)', str(company or ''), re.IGNORECASE)
    return first(m.group(1) if m else company)


def role_tokens(role):
    return {w for w in commun.norm(role).split() if len(w) > 2 and w not in STOP_ROLE}


def city(loc):
    w = [x for x in commun.norm(loc).split() if len(x) > 2]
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
        r = commun.job_ref(o.get('link'))
        if r:
            refs.add(r)
        pairs.add((commun.norm(o.get('company')), commun.norm(o.get('role'))))
        pairs.add((first(o.get('company')), commun.norm(o.get('role'))))
        pairs.add((employer(o.get('company')), commun.norm(o.get('role'))))
    if use_seen and os.path.exists(commun.SEEN):
        for line in commun._read_text(commun.SEEN).splitlines():
            parts = [p.strip() for p in line.split('|')]
            if len(parts) >= 5:
                pairs.add((commun.norm(parts[1]), commun.norm(parts[2])))
                r = commun.job_ref(parts[4])
                if r:
                    refs.add(r)
    return refs, pairs


LAST_DUPS = []


LAST_INVALID = []


def dedupe(path, quiet=False, use_seen=True):
    global LAST_INVALID
    st = commun.load_state()
    cands = commun._lire_echange(path)
    if isinstance(cands, list):  # valeurs ramenées à des scalaires d'abord (un objet ferait échouer sync), puis contrat
        cands = [{commun._sans_surrogates(str(k)): commun._scalaire(v) for k, v in c.items()} if isinstance(c, dict) else c for c in cands]
    cands, LAST_INVALID = contrats.elements_valides('prospection', cands)
    refs, pairs = known_keys(st, use_seen)
    known = {oid: (employer(o.get('company')), city(o.get('location')), role_tokens(o.get('role'))) for oid, o in st['offers'].items()}
    new, dup = [], []
    seen_now = set()
    for c in cands:
        r = c.get('job_ref') or commun.job_ref(c.get('link'))
        p = (commun.norm(c.get('company')), commun.norm(c.get('role')))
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
        commun._print({'new': new, 'duplicates': [f"{d.get('company')} - {d.get('role')}"
                                           + (f" (doublon probable de #{d['doublon_de']})" if d.get('doublon_de') else '')
                                           for d in dup], **({'format_invalide': LAST_INVALID} if LAST_INVALID else {})})
    return new


def _applicants(v):
    m = re.search(r'\d+', str(v or '').replace(' ', ''))
    return int(m.group()) if m else None


def _pays_de(country):
    """Libellés de pays reconnus dans un champ pays : chaque segment (« USA (Texas) », « Texas, US »), chaque sigle
    en capitales pris comme mot entier, sigles à points (« U.S.A. ») recollés. Table : norm_country (index + alias)."""
    commun.norm_country('')  # charge la table
    s = str(country or '')
    segs = [x for x in re.split(r'[,;/|()\[\]]+', s) if x.strip()] + re.findall(r'\b[A-Z]{2,3}\b', s)
    out = set()
    for x in segs:
        n = commun.norm(x)
        for k in (n, n.replace(' ', '') if re.fullmatch(r'(?:[a-z] )*[a-z]', n) else None):
            if k and k in commun._PAYS:
                out.add(commun._PAYS[k])
    return out


def _meme_pays(country, p):
    """Le champ pays désigne-t-il le pays exclu p ? Codes et noms comparés en mots entiers, après normalisation."""
    if commun.norm(country) == commun.norm(p) or (len(commun.norm(p)) > 3 and commun._has(country, p)):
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
        if not any(commun._has(blob, m) for m in sauf.get('mots') or []):
            return f'pays exclu hors secteur visé : {country}'
    for lieu in rules.get('lieux_exclus') or []:
        if commun._has(c.get('location') or '', lieu):
            return f'lieu exclu : {lieu}'
    lang = str(c.get('language') or '').strip().upper()
    ok_lang = [x.upper() for x in rules.get('langues_acceptees') or []]
    if lang and ok_lang and not any(x in re.split(r'[^A-Z]+', lang) for x in ok_lang):
        return f'langue de travail : {lang}'
    strong = any(commun._has(role, t) for t in rules.get('titres_forts') or [])
    for t in ([] if strong else rules.get('titres_exclus') or []):
        if commun._has(role, t):
            return f'titre hors cible : « {t} »'
    sal = c.get('salary_sort')
    if rules.get('salaire_min_k') and isinstance(sal, (int, float)) and 0 < sal < rules['salaire_min_k']:
        return f'salaire {sal:g} k€ < {rules["salaire_min_k"]} k€'
    req = rules.get('titres_requis') or []
    if req and role and not any(commun._has(role, t) for t in req):
        return 'titre sans aucun des intitulés requis'
    blob = ' '.join(str(c.get(k) or '') for k in ('role', 'notes', 'description', 'company'))
    for t in rules.get('textes_exclus') or []:
        if commun._has(blob, t):
            return f'éliminatoire : « {t} »'
    return None


def prefilter_rules():
    return (commun._yaml() or {}).get('prefiltre') or {}


def prefiltre(path):
    rules = prefilter_rules()
    cands, invalides = contrats.elements_valides('prospection', commun._lire_echange(path))
    if invalides:
        commun._print({'format_invalide': invalides})
    kept, rejected = [], []
    for c in cands:
        r = prefilter_reason(c, rules)
        (rejected.append({**c, 'raison': r}) if r else kept.append(c))
    commun._print({'gardees': len(kept), 'rejetees': [f"{c.get('company')} - {c.get('role')} : {c['raison']}" for c in rejected]})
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
    st = commun.load_state()
    ids, out = [], []
    for c, reason in [(c, None) for c in passed] + rejected:
        oid = commun.next_id(st)  # identifiant definitif des la creation : le meme dans le tracker, drafts/<id>/ et le tableau de bord
        # un fichier de candidats (ecrit par un agent) ne fixe ni numero, ni etape, ni relances, ni entretiens
        # valeurs scalaires seulement (un objet ferait echouer sync) et sans demi-paires UTF-16 (refusees par SQLite)
        c = {commun._sans_surrogates(str(k)): commun._scalaire(v) for k, v in c.items() if k not in commun.RESERVED_KEYS}
        o = {**c, 'id': oid, 'stage': 'Prospect', 'date_found': commun.today().isoformat(), 'created_at': commun.now()}
        if reason:
            o.update({'stage': 'Écartée', 'status': 'Discarded', 'no_tracker': True, 'notes': f'Préfiltre : {reason}'})
            out.append(f"{c.get('company')} - {c.get('role')} : {reason}")
        else:
            ids.append(oid)
        st['offers'][oid] = o
    commun.log(st, f'{len(ids)} prospects ajoutes, {len(out)} ecartes par le prefiltre')
    commun.save_state(st)
    commun._print({'added': ids, 'prefiltre_ecartees': out,
            'doublons': [f"{d.get('company')} - {d.get('role')}"
                         + (f" : doublon probable de #{d['doublon_de']}" if d.get('doublon_de') else ' : deja connue')
                         for d in LAST_DUPS], **({'format_invalide': LAST_INVALID} if LAST_INVALID else {})})
