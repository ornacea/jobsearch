"""Réponses des recruteurs : requête Gmail, décisions en attente."""
import re

from . import commun, contrats, edition

# ---------- reponses Gmail ----------
EMAIL_RE = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')


# messageries personnelles : domaines mondiaux + clé domaines_mail_perso de utilisateur.json
FREEMAIL = {'gmail.com', 'outlook.com', 'hotmail.com', 'yahoo.com', 'live.com', 'icloud.com', 'proton.me', 'protonmail.com',
            *[str(d).lower() for d in commun.USER.get('domaines_mail_perso') or []]}


def gmail_query(days=3):
    """Requete Gmail sur les adresses et domaines des contacts des offres actives (Candidaté, Contacté, Entretien)."""
    st = commun.load_state()
    terms, index = set(), {}
    for o in st['offers'].values():
        if o.get('stage') not in edition.ACTIVE:
            continue
        for e in EMAIL_RE.findall(' '.join(str(o.get(k) or '') for k in ('contacts_text', 'contact_channel', 'notes'))):
            e = e.lower().rstrip('.')
            dom = e.split('@')[1]
            t = e if dom in FREEMAIL else dom
            terms.add(t)
            index.setdefault(t, set()).add(o['id'])
    q = f"newer_than:{days}d -from:me ({' OR '.join(f'from:{t}' for t in sorted(terms))})" if terms else ''
    avec_adresse = set().union(*index.values())
    commun._print({'query': q, 'index': {k: sorted(v) for k, v in sorted(index.items())},
            'sans_adresse': sorted(o['id'] for o in st['offers'].values()
                                   if o.get('stage') in edition.ACTIVE and o['id'] not in avec_adresse)})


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
    new = commun._lire_echange(path)
    contrats.exiger('reponses', new, path)
    st = commun.load_state()
    have = {r.get('thread') for r in st.get('responses', [])}
    added = []
    for r in new:
        if r.get('thread') in have or r.get('type') not in REPLY_TYPES or r.get('type') == 'autre':
            continue
        r['added_at'] = commun.now()
        o = st['offers'].get(str(r.get('id')))
        # accuse de reception, ou invitation deja traduite dans l'etape : rien a decider
        if r['type'] == 'accuse' or (r['type'] == 'invitation' and o and o.get('stage') in ('Entretien', 'Offre')):
            r['handled'] = commun.now()
        st.setdefault('responses', []).append(r)
        if o and r['type'] in ('refus', 'invitation', 'question'):  # Gmail ou messagerie LinkedIn (thread « linkedin:… »)
            o['responded'] = True
        added.append(r)
    st['responses'] = st.get('responses', [])[-100:]
    commun.log(st, f'{len(added)} reponses ajoutees')
    commun.save_state(st)
    commun._print({'a_decider': [f"#{r.get('id')} {r.get('company')} : {r['type']}" for r in added if not r.get('handled')],
            'classees_sans_decision': sum(1 for r in added if r.get('handled'))})


def reponse_ok(thread):
    st = commun.load_state()
    for r in st.get('responses', []):
        if r.get('thread') == thread:
            r['handled'] = commun.now()
    commun.save_state(st)
    commun._print({'ok': True}, indent=None)
