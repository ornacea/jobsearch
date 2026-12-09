"""Fichiers d’échange (pipeline/schemas/) : validate, contrôles croisés, brief des sous-agents."""
import json
import os
import sys

import schemas

from . import commun


def controle(kind, data):
    """(erreurs, avertissements) : schema du type + controles croises (criteres.yaml, cles reservees)."""
    err, warn = schemas.erreurs(kind, data), []
    if kind == 'evaluation' and isinstance(data, dict) and isinstance(data.get('criteres'), dict):
        crit = (commun._yaml() or {}).get('criteres') or {}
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
            if k not in commun.CALCULES and paliers and isinstance(n, (int, float)) and not any(abs(n - p) < 1e-9 for p in paliers):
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
        res = sorted(k for k in data if k in commun.SCRIPT_KEYS)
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
    err, warn = controle(kind, commun._lire_echange(path))
    commun._print({'fichier': path, 'type': kind, 'ok': not err, 'erreurs': err[:30], 'avertissements': warn})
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
    st = commun.load_state()
    o = st['offers'].get(oid)
    if o is None:
        raise SystemExit(f'Offre #{oid} inconnue : l’ajouter d’abord (add-prospects).')
    offre = {k: o[k] for k in OFFRE_BRIEF if o.get(k) not in (None, '')}
    rel = f'pipeline/drafts/{oid}'
    py = 'py -3 pipeline/scripts/pipeline.py' if os.name == 'nt' else 'python3 pipeline/scripts/pipeline.py'
    if etape == 'evaluation':
        crit = commun._yaml() or {}
        criteres = {}
        for k, c in (crit.get('criteres') or {}).items():
            c = c or {}
            if k in commun.CALCULES:
                criteres[k] = {'libelle': c.get('libelle'), 'calcule_par_score': True}
                continue
            criteres[k] = {x: c[x] for x in ('libelle', 'regle', 'visa', 'bareme', 'exemples') if c.get(x) not in (None, '', [], {})}
        out = {'id': oid, 'offre': offre, 'offre_md_existe': os.path.exists(os.path.join(commun.PIPE, 'drafts', oid, 'offre.md')),
               'profil': '../CV/career_profile.md', 'criteres': criteres,
               'eliminatoires': crit.get('eliminatoires') or [], 'bonus': crit.get('bonus') or {},
               'matrice': MATRICE_REGLES,
               'ecrire': [f'{rel}/offre.md', f'{rel}/evaluation.json', f'{rel}/matrice.json'],
               'formats': 'pipeline/schemas/evaluation.schema.json, matrice.schema.json',
               'controle': [f'{py} validate {rel}/evaluation.json', f'{py} validate {rel}/matrice.json']}
    elif etape == 'cv':
        mp = os.path.join(commun.PIPE, 'drafts', oid, 'matrice.json')
        if not os.path.exists(mp):
            raise SystemExit(f'Matrice absente : {rel}/matrice.json (étape Évaluation).')
        rows = commun._lire_echange(mp)
        exiger('matrice', rows, mp)
        nom = str(commun.USER.get('nom_famille') or 'NOM').upper()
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
