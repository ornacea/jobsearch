"""Score /100, couverture ATS, concurrence, adéquation de parcours."""
import os
import re
import sys

from . import commun, contrats, controles, prospects


# ---------- ATS : couverture des mots-cles de la matrice d'exigences ----------
def ats(oid, path):
    """Mots-cles ATS de drafts/<id>/matrice.json presents dans le CV. Code retour 1 si un must-have manque."""
    mp = os.path.join(commun.PIPE, 'drafts', oid, 'matrice.json')
    if not os.path.exists(mp):
        raise SystemExit(f'Matrice absente : {mp} (produite a l\'etape Evaluation).')
    rows = commun._lire_echange(mp)
    contrats.exiger('matrice', rows, mp)
    text = controles.doc_text(path)
    found, missing = [], []
    for r in rows:
        kw = r.get('mot_cle_ATS') or ''
        if not kw:
            continue
        alts = [k for k in re.split(r'\s*\|\s*', kw) if k]  # « gestion de projet | project management » : une des variantes suffit
        (found if any(commun._has(text, k) for k in alts) else missing).append({'mot_cle': kw, 'priorite': r.get('priorite')})
    total = len(found) + len(missing)
    must_missing = [m['mot_cle'] for m in missing if m['priorite'] == 'must']
    commun._print({'fichier': path, 'couverture': f'{len(found)}/{total}',
            'pourcentage': round(100 * len(found) / total) if total else None,
            'must_manquants': must_missing, 'nice_manquants': [m['mot_cle'] for m in missing if m['priorite'] != 'must']})
    sys.exit(1 if must_missing else 0)


# ---------- score ----------
def adequation_matrice(oid, conf):
    """(note au dixieme, preuve) depuis drafts/<id>/matrice.json, ou None si pas de matrice."""
    mp = os.path.join(commun.PIPE, 'drafts', oid, 'matrice.json')
    if not os.path.exists(mp):
        return None
    pond = conf.get('ponderation') or {'must': 3, 'nice': 1}
    rows = commun._lire_echange(mp)
    contrats.exiger('matrice', rows, mp)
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
    qui = [w for w in ('utilisateur', 'user', commun.USER.get('initiales'), commun.USER.get('nom_famille')) if w]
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
    p = os.path.join(commun.PIPE, 'drafts', oid, 'offre.md')
    if os.path.exists(p):
        for line in commun._read_text(p, 'utf-8-sig').splitlines():
            if re.match(r'\s*[-*]?\s*\**candidats', line, re.IGNORECASE):
                vals.append((line.split(':', 1)[-1], 'offre.md'))
                break
    vals.append((o.get('applicants'), 'tracker'))
    for txt, src in vals:
        # le texte entre parentheses est un commentaire (« non visible (approche directe le JJ/MM) ») : sa date
        # ne doit pas compter comme un nombre de candidats
        txt = re.sub(r'\([^)]*\)', '', str(txt)) if txt not in (None, '') else txt
        if txt not in (None, '') and re.search(r'\d', str(txt)):
            return prospects._applicants(txt), src
    return None, 'non visible'


def score(oid, path):
    crit = commun._yaml()
    ev = commun._lire_echange(path)  # {"criteres": {cle: {"note": 0-1, "preuve": "..."}}, "eliminatoires": [..], "salaire": {..}}
    contrats.exiger('evaluation', ev, path)  # format refusé (ancien format sans enveloppe compris) : rien n'est écrit
    st = commun.load_state()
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
              'fit5_suggested': fit5, 'evaluated_at': commun.now()})
    if bpts:
        o['score_bonus'] = {'points': bpts, 'detail': bonus}
    else:
        o.pop('score_bonus', None)
    o.setdefault('first_evaluated_at', o['evaluated_at'])  # date de la premiere evaluation, jamais ecrasee par un rescoring
    if o.get('stage') == 'Prospect':
        o['stage'] = 'Évalué'
    commun.log(st, f'score {oid}: {s}/100 {verdict}')
    commun.save_state(st)
    # notes hors palier (criteres calcules exclus) : signalees pour que l'evaluateur revienne a un palier du bareme
    calc = {'adequation_parcours', 'concurrence'}
    hors = [f"{d['critere']}={d['note']} (paliers {sorted(float(x) for x in crit['criteres'][d['critere']].get('bareme', {}))})"
            for d in detail if d['critere'] not in calc and crit['criteres'][d['critere']].get('bareme')
            and not any(abs(float(x) - d['note']) < 1e-9 for x in crit['criteres'][d['critere']]['bareme'])]
    commun._print({'id': oid, 'score': s, 'verdict': verdict, 'fit5': fit5, 'eliminatoires': ko,
            **({'bonus': bpts} if bpts else {}), **({'hors_palier': hors} if hors else {}), 'detail': detail})
