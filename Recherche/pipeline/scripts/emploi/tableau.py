"""Tableau de bord (export-dashboard), paliers (progres) et statistiques."""
import json
import os
import re
import sys
from datetime import date, timedelta

from . import commun, edition, gmail, notation, prospects


# ---------- tableau de bord (artifact Dashboard) ----------
def progres(state, step, detail=''):
    """Journalise un palier (start|done|wait|fail) pour le tableau de bord."""
    st = commun.load_state()
    st.setdefault('progress', []).append({'at': commun.now(), 'state': state, 'step': step, 'detail': detail})
    st['progress'] = st['progress'][-30:]
    commun.save_state(st)
    commun._print({'ok': True}, indent=None)


RADAR_LABEL = {'poste': 'Poste', 'secteur': 'Secteur', 'taille': 'Taille', 'actionnariat': 'Actionnariat',
               'geographie': 'Géographie', 'seniorite_remuneration': 'Rémunération', 'adequation_parcours': 'Adéquation',
               'concurrence': 'Concurrence'}  # libelles courts des axes du radar (sinon `court`, puis `libelle` de criteres.yaml)


def criteres_rows(ids):
    """Notes 0-1 par critere de criteres.yaml pour chaque offre evaluee (drafts/<id>/evaluation.json), pour le radar
    du tableau de bord. adequation_parcours vient de la matrice, comme dans `score`."""
    crit = commun._yaml()['criteres']
    offers = commun.load_state()['offers']
    out = []
    for oid in ids:
        p = os.path.join(commun.PIPE, 'drafts', oid, 'evaluation.json')
        if not os.path.exists(p):
            continue
        try:
            ev = commun._read_json(p, encoding='utf-8-sig')
        except (ValueError, OSError):
            continue
        notes = ev.get('criteres') if isinstance(ev.get('criteres'), dict) else ev  # anciens fichiers sans enveloppe
        if not all(isinstance(notes.get(k), dict) for k in crit):
            continue
        adeq = notation.adequation_matrice(oid, crit.get('adequation_parcours', {}))
        conc = notation.concurrence_note(notation.nb_candidats(oid, offers.get(oid, {}))[0], notation.approche_directe(offers.get(oid, {}), ev))
        for ordre, (k, c) in enumerate(crit.items()):
            note = adeq[0] if k == 'adequation_parcours' and adeq else conc if k == 'concurrence' else notes[k].get('note', 0)
            note = max(0.0, min(1.0, float(note or 0)))
            out.append({'id': oid, 'ordre': ordre, 'critere': k, 'libelle': c.get('court') or RADAR_LABEL.get(k) or c.get('libelle', k), 'poids': c['poids'],
                        'note': note, 'points': round(note * c['poids'], 1)})
    return out


def parametres_rows():
    """Paramètres de la recherche pour la page Paramètres du tableau de bord : criteres.yaml en entier, cibles.yaml sans
    les contacts nominatifs (données personnelles, fichier local). Une ligne = {section, groupe, cle, valeur, poids, ordre}."""
    c = commun._yaml() or {}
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
    cib = os.path.join(commun.PIPE, 'cibles.yaml')
    if os.path.exists(cib):
        cb = commun._yaml(cib) or {}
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
    if f and os.path.isdir(os.path.join(commun.CANDIDATURES, f)):
        return f
    co = prospects.first(o.get('company') or '')
    if co and os.path.isdir(commun.CANDIDATURES):
        for d in sorted(os.listdir(commun.CANDIDATURES)):
            if commun.norm(d).replace(' ', '').startswith(co) and os.path.isdir(os.path.join(commun.CANDIDATURES, d)):
                return d
    return ''


def docs_prep(dossier):
    """Documents de préparation d'entretien du dossier (carte mentale, réponses, pitch…) : un nom par document, le PDF en priorité."""
    if not dossier:
        return []
    noms = {}
    for n in sorted(os.listdir(os.path.join(commun.CANDIDATURES, dossier))):
        base, ext = os.path.splitext(n)
        if ext.lower() not in ('.pdf', '.docx', '.html', '.md') or not PREP_DOC.search(base) or n.startswith('~'):
            continue
        if base not in noms or ext.lower() == '.pdf':
            noms[base] = n
    return list(noms.values())


def entretiens_rows(st):
    """Entretiens des 14 derniers jours et des 30 prochains, avec dossier et documents de préparation (onglet « Agenda »)."""
    t, maint = commun.today(), commun.now()[:16]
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
            'pays_n': commun.norm_country(o.get('country')), 'source': commun.norm_source(o.get('source')), 'langue': o.get('language') or '',
            'candidature': (o.get('applied_on') or '')[:10], 'lien': o.get('link') or '', 'dossier': o.get('folder') or '',
            # catégorie « À discuter » ; jamais pour une offre close
            'discuter': (o.get('discuter') or '') if o.get('stage') not in commun.CLOSED else '',
            'jours_sans_action': _days_since(o.get('updated_at') or o.get('applied_on') or o.get('date_found')),
            'mail': gmail.mail_etat(o, st) if o.get('stage') == 'Candidaté' else '',
            'relances': ' '.join(f"{f['kind']}:{'fait' if f.get('done') else f['due']}" for f in o.get('followups') or [])}


def _echeances(o, jour):
    """Relance d'une offre active et entretiens à venir."""
    if o.get('stage') in edition.ACTIVE and o.get('followup_on'):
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
    st = commun.load_state()
    out = os.path.join(commun.PIPE, 'dashboard')
    os.makedirs(out, exist_ok=True)
    jour = commun.today().isoformat()
    offres = [_offre_dashboard(o, st, jour) for o in st['offers'].values()]
    depuis = (commun.today() - timedelta(days=30)).isoformat()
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
            [{'table': 'entretien', **e} for e in itw_rows] +
            [{'table': 'version', 'version': version_mod(), 'exporte': commun.now()[:16].replace('T', ' ')}])
    commun._write_text(os.path.join(out, 'pipeline.json'), json.dumps(rows, ensure_ascii=False))
    print(json.dumps({'offres': len(offres), 'echeances': len(ech), 'paliers': len(pal), 'reponses': len(rep), 'stats': len(s),
                      'fichier': os.path.join(out, 'pipeline.json')}))


def version_mod():
    """Numero du mod pipeline (plugin.json), affiche en tete du tableau de bord ; '' si illisible."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'mods', 'pipeline', '.claude-plugin', 'plugin.json')
    try:
        with open(p, encoding='utf-8') as f:
            return str(json.load(f).get('version', ''))
    except (OSError, ValueError):
        return ''


def _days_since(d):
    try:
        return (commun.today() - date.fromisoformat(str(d)[:10])).days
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
    ap = [o for o in ev if o.get('applied_on') or o.get('stage') in ('Candidaté', 'Entretien', 'Offre') or o.get('interviews') or notation.approche_directe(o)]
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
    dims = {'source': lambda o: commun.norm_source(o.get('source')), 'pays': lambda o: commun.norm_country(o.get('country')),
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
    st = commun.load_state()
    rows = stats_rows(st)
    if not md:
        commun._print(rows)
        return
    out = os.path.join(commun.PIPE, 'stats')
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f'stats_{commun.today().isoformat()}.md')
    lines = [f'# Statistiques du pipeline – {commun.today().strftime("%d/%m/%Y")}', '',
             'Réponse = entretien, offre ou refus après candidature. Petits effectifs : lire les taux avec prudence.', '']
    for d in ('total', 'source', 'pays', 'score', 'langue'):
        lines += [f'## {d.capitalize()}', '', '| Valeur | Offres vues | Candidatures | Réponses | Entretiens | Taux réponse | Taux entretien |', '|---|---|---|---|---|---|---|']
        for r in rows:
            if r['dimension'] == d:
                t = lambda x: '—' if x is None else f'{x} %'
                lines.append(f"| {r['valeur']} | {r['evaluees']} | {r['candidatures']} | {r['reponses']} | {r['entretiens']} | {t(r['taux_reponse'])} | {t(r['taux_entretien'])} |")
        lines.append('')
    commun._write_text(path, '\n'.join(lines))
    print(path)
