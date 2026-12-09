"""Contrôle qualité d’un CV ou d’une lettre : chiffres hors sources, formules interdites, tics de candidature."""
import contextlib
import html
import os
import re
import sys
import zipfile

from . import commun

# ---------- controle qualite d'un document ----------
# plan a 90 jours, plan a 12 mois ; autres nombres admis sans source : cle nombres_autorises de utilisateur.json
PLAN_NUMS = {'1', '30', '31', '60', '61', '90', '12'} | {str(n) for n in commun.USER.get('nombres_autorises') or []}


# formules interdites : cle formules_interdites de utilisateur.json (anciens chiffres, tournures a eviter)
BANNED = [str(b).lower() for b in commun.USER.get('formules_interdites') or []]


AI_WORDS = ['leverage', 'robust', 'seamless', 'crucial', 'comprehensive', 'foster', 'landscape', 'streamline',
            'elevate', 'empower', 'notably', 'delve', 'synergy', 'passionate']


# tics de lettre type et structures reperables sans modele : skill humanizer-candidature, source unique
TICS = os.path.join(commun.ROOT, '..', '.claude', 'skills', 'humanizer-candidature', 'tics.json')


_TICS = None


def _tics():
    """(motifs lexicaux compiles, {nom: motif de structure}) de tics.json ; vide si le skill est absent."""
    global _TICS
    if _TICS is None:
        d = commun._read_json(TICS, {}, encoding='utf-8')
        lex = [re.compile(p, re.IGNORECASE) for k in ('fr', 'en') for p in d.get(k) or []]
        st = {n: re.compile(p, re.IGNORECASE | re.MULTILINE) for n, p in (d.get('structures') or {}).items()}
        _TICS = (lex, st)
    return _TICS


CV_DIR = os.path.join(commun.ROOT, '..', 'CV')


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
    return commun._read_text(path)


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
    refs = [os.path.join(commun.ROOT, '..', '.claude', 'references', 'story-bank.md'),
            os.path.join(commun.ROOT, '..', 'CV', 'Modeles_CV.md'), os.path.join(commun.ROOT, '..', 'CV', 'career_profile.md')]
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
    commun._print({'fichier': path, 'ok': ok, **issues})
    sys.exit(0 if ok else 1)
