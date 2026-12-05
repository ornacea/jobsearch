"""Extrait les offres retenues des rapports de veille (Veille/veille-AAAA-MM-JJ[-18h].md) en JSON.

Usage : python3 pipeline/scripts/parse_veille.py <sortie.json> [Veille/veille-AAAA-MM-JJ.md ...]  (défaut : dernier rapport)

Formats de titre acceptés (section « ## Offres retenues » ou « ## Retenues », un bloc « ### » par offre) :
  A : ### n. <poste> – <entreprise> – score <k>      (champs **Lieu** : ..., **Publiée** : ..., **Lien** : ...)
  B : ### <entreprise> | <poste> | <lieu> | note n (~k/100)
  C : ### n. <poste>, <entreprise> : score estimé <k>/100 (<n>/5, VERDICT)
      ou ### n. <entreprise> : <poste> (<ville>), score ≈ <k>/100, fit <n>
           (puces « - Lieu : Ville, Région, XX. Publiée il y a 3 h, moins de 25 candidats.
            Salaire non affiché. », « - Lien : <url> »)
  D : ### n. <entreprise>, <poste>[, <ville>] (score estimé ~<k>, note <n>)
           (1re puce « - Ville, XX. Publiée le JJ/MM. Moins de 25 candidats. Salaire non affiché. », « - Lien : <url> »)
  E : ### n. <entreprise> : <poste>, <lieu> | <k>/5 (~<score>)   (le plus général)
           (puces « - Publiée il y a 15 h ; 45 candidats. Salaire non affiché. », « - Lien : <url> », « Drapeaux : langue FR »)
Les formats sont essayés dans l'ordre A, B, C, D, puis E.
Pays : codes ISO et noms de geo/geo_index.json, plus la clé `pays_alias` de utilisateur.json ;
lieux qui font passer l'offre en français : clé `lieux_francophones`.
"""
import datetime
import glob
import json
import os
import re
import sys
from collections import namedtuple

import pays


def _tables():
    """Codes de pays (2-3 capitales) et noms reconnus dans un lieu : index géographique puis pays_alias."""
    codes, noms = dict(pays.codes_iso()), [(pays.norm(n), n) for n in pays.codes_iso().values()]
    for a, nom in pays.alias_utilisateur().items():
        if len(a) <= 3 and a.isalpha():
            codes[a.upper()] = nom
        else:
            noms.insert(0, (pays.norm(a), nom))
    noms.sort(key=lambda x: -len(x[0]))  # le nom le plus long d'abord (« united states » avant « jersey »)
    return codes, noms


PAYS, NOMS = _tables()
LIEUX_FR = [x for x in (pays.utilisateur().get('lieux_francophones') or []) if x]

CANDIDATS = r'((?:[Mm]oins|[Pp]lus) de \d+|\d+)\s+candidats'
CANDIDATS_MINUSCULES = r'(moins de \d+|plus de \d+|\d+)\s+candidats'  # format E : minuscules seulement
PUBLIEE_IL_Y_A = r'Publiée\s+il y a\s+(\d+)\s*(h|heures?|jours?|j|semaines?)'
PUBLIEE_LE = r'Publiée le\s+(\d\d)/(\d\d)(?:/(\d{4}))?'
SANS_SALAIRE = r'non (affich|publi)'

Rapport = namedtuple('Rapport', 'dt src')  # date et heure du rapport, source écrite dans chaque offre


class TitreInvalide(Exception):
    """Titre d'offre reconnu mais inexploitable (affiché « BAD » sur stderr, offre ignorée)."""


def split_top(s, sep):
    """Coupe s sur la première occurrence de sep hors parenthèses."""
    d = 0
    for i, c in enumerate(s):
        if c == '(':
            d += 1
        elif c == ')':
            d = max(0, d - 1)
        elif d == 0 and s.startswith(sep, i):
            return s[:i], s[i + len(sep):]
    return s, ''


def rsplit_top(s, sep):
    """Coupe s sur la dernière occurrence de sep hors parenthèses."""
    d = 0
    last = -1
    for i, c in enumerate(s):
        if c == '(':
            d += 1
        elif c == ')':
            d = max(0, d - 1)
        elif d == 0 and s.startswith(sep, i):
            last = i
    return (s[:last], s[last + len(sep):]) if last >= 0 else (s, '')


def pays_de(txt):
    for code in re.findall(r'\b([A-Z]{2,3})\)', txt):
        if code in PAYS:
            return PAYS[code]
    n = f' {pays.norm(txt)} '
    for k, p in NOMS:
        if k and f' {k} ' in n:
            return p
    return None


def _lieu_fr(lieu):
    return any(re.search(r'\b' + re.escape(x) + r'\b', lieu) for x in LIEUX_FR)


def date_rapport(f):
    m = re.search(r'(\d{4})-(\d\d)-(\d\d)(?:-(\d+)h)?', f)
    if not m:
        return None, None
    h = int(m.group(4) or 8)
    return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), h), m.group(0)


def _g(rx, txt, n=1, flags=0):
    """Groupe n de la première correspondance, ou None."""
    m = re.search(rx, txt, flags)
    return m.group(n) if m else None


def _candidats(txt, rx=CANDIDATS):
    return _g(rx, txt)


def _salaire(m):
    """Salaire d'une correspondance (groupe 1), None si absent ou « non affiché »."""
    return m.group(1).strip() if m and not re.search(SANS_SALAIRE, m.group(1)) else None


def _publie_il_y_a(txt, dt):
    """Date ISO d'une mention « Publiée il y a 3 h / 2 jours / 1 semaine » (relative à la date du rapport), ou None."""
    m = re.search(PUBLIEE_IL_Y_A, txt)
    if not (m and dt):
        return None
    n, u = int(m.group(1)), m.group(2)
    delta = (datetime.timedelta(hours=n) if u.startswith('h')
             else datetime.timedelta(weeks=n) if u.startswith('s') else datetime.timedelta(days=n))
    return (dt - delta).date().isoformat()


def _publie_le(txt, dt):
    """Date ISO d'une mention « Publiée le 16/11[/2026] » (année du rapport par défaut), ou None."""
    m = re.search(PUBLIEE_LE, txt)
    if not m:
        return None
    annee = m.group(3) or (dt.year if dt else datetime.date.today().year)
    return f"{annee}-{m.group(2)}-{m.group(1)}"


def _langue_fr(blk, flags=0):
    return bool(re.search(r'langue\s+FR', blk, flags))


def _langue(blk, country, flags=0):
    """FR/EN : drapeau « langue FR/EN » du bloc, sinon FR pour la France."""
    if _langue_fr(blk, flags):
        return 'FR'
    if re.search(r'langue\s+EN', blk, flags):
        return 'EN'
    return 'FR' if country == 'France' else 'EN'


def _offre(company, role, location, country, language, link, src, applicants, salary, posted, veille_score):
    """Offre au format de sortie (l'ordre des clés est celui du JSON écrit)."""
    return dict(company=company, role=role, location=location, country=country, language=language, link=link,
                source=src, applicants=applicants, salary=salary, posted=posted, veille_score=veille_score)


def parse_ancien(head, blk, rap):
    """### n. <poste> – <entreprise> – score <k> ; champs en gras (**Lieu** : ...) ou en puce simple."""
    hm = re.match(r'\d+\.\s*(.+)\s+–\s+(.+?)\s+–\s+(?:score|fit)\s+(\d)', head)
    if not hm:
        return None
    g = lambda k: _g(r'(?:\*\*)?' + k + r'(?:\*\*)?\s*:\s*(.+)', blk)
    lieu = re.split(r'\.\s', g('Lieu') or '')[0].strip().rstrip('.')
    pub = g('Publiée') or _g(r'Publiée[^\n]*', blk, 0) or ''
    link = _g(r'https?://\S+', g('Lien') or '', 0)
    cand = re.search(r'\*\*Candidats\*\*\s*:\s*([^·\n]+)', blk) or re.search(CANDIDATS, blk)
    sal = re.search(r'\*\*Salaire\*\*\s*:\s*([^·\n]+)', blk) or re.search(r'Salaire\s*:?\s*([^.\n]+)', blk)
    pd = re.search(r'(\d\d)/(\d\d)/(\d{4})', pub)
    loc, _, country = lieu.rpartition(',')
    country = country.strip()
    country = PAYS.get(country, country) or pays_de(lieu)
    langue = 'FR' if (country == 'France' or 'fr.linkedin' in (link or '') or _langue_fr(blk)) else 'EN'
    return _offre(hm.group(2).strip(), hm.group(1).strip(), (loc or lieu).strip(), country or None, langue, link,
                  rap.src, cand.group(1).strip() if cand else None, _salaire(sal),
                  f"{pd.group(3)}-{pd.group(2)}-{pd.group(1)}" if pd else None, int(hm.group(3)))


def parse_pipes(head, blk, rap):
    """Format B : ### <entreprise> | <poste> | <lieu> | note n (~k/100)."""
    bm = re.match(r'(?:\d+\.\s*)?([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*note\s*(\d)', head)
    if not bm:
        return None
    lieu = bm.group(3)
    country = pays_de(lieu)
    return _offre(bm.group(1).strip(), bm.group(2).strip(), lieu.strip(), country,
                  'FR' if (country == 'France' or _langue_fr(blk, re.IGNORECASE)) else 'EN',
                  _g(r'Lien\s*:\s*(https?://\S+)', blk), rap.src, _candidats(blk),
                  _salaire(re.search(r'[Ss]alaire\s*:?\s*([^.;\n]+)', blk)), _publie_il_y_a(blk, rap.dt),
                  int(bm.group(4)))


def parse_score_100(head, blk, rap):
    """Format C : ### n. <poste>, <entreprise> : score estimé k/100 (n/5, VERDICT)
    ou ### n. <entreprise> : <poste> (<ville>), score ≈ k/100, fit n."""
    sm = re.match(r'\d+\.\s*(.+?)\s*:\s*score estimé\s*~?\s*(\d+)\s*/\s*100\s*\(\s*(\d)\s*/\s*5', head)
    fm = None if sm else re.match(
        r'\d+\.\s*(.+?)\s*:\s*(.+?),\s*score\s*(?:estimé\s*)?[≈~]?\s*(\d+)\s*/\s*100\s*,\s*(?:fit|note)\s*(\d)', head)
    if not (sm or fm):
        return None
    if sm:
        role, comp = rsplit_top(sm.group(1), ', ')
        fit = int(sm.group(3))
    else:
        comp, role, fit = fm.group(1), re.sub(r'\s*\([^)]*\)\s*$', '', fm.group(2)), int(fm.group(4))
    if not comp:
        raise TitreInvalide
    # puce « - Lieu : Ville, Région, XX. Publiée il y a 3 h, moins de 25 candidats. Salaire non affiché. »
    l1 = _g(r'^\s*-\s*Lieu\s*:\s*(.+)$', blk, 1, re.MULTILINE) or ''
    lieu = re.split(r'\.\s', l1)[0].strip().rstrip('.')
    code = lieu.rsplit(',', 1)[-1].strip()
    country = PAYS.get(code) or pays_de(lieu) or pays_de(head)
    if code in PAYS and ',' in lieu:
        lieu = lieu.rsplit(',', 1)[0].strip()
    ville = lieu.split(',')[0].strip()
    if fm and ville and role.endswith(', ' + ville):
        role = role[:-len(', ' + ville)]
    sal = (re.search(r'Salaire\s*:?\s*([^.\n]+)', l1)
           or re.search(r'((?:Fixe|Package|Salaire)\s[^.\n]*?\d[^.\n]*?)\s+affiché', l1))
    posted = _publie_il_y_a(l1, rap.dt) or _publie_le(l1, rap.dt)
    return _offre(comp.strip(), role.strip(), lieu or country, country, _langue(blk, country, re.IGNORECASE),
                  _g(r'Liens?\s*:\s*(https?://[^\s;,)]+)', blk), rap.src, _candidats(l1), _salaire(sal), posted, fit)


def parse_score_estime(head, blk, rap):
    """Format D : ### n. <entreprise>, <poste>[, <ville>] (score estimé ~k, note n)."""
    tm = re.match(r'\d+\.\s*(.+?)\s*\(score estimé\s*~?\s*(\d+)\s*,\s*note\s*(\d)\s*\)\s*$', head)
    if not tm:
        return None
    comp, role = split_top(tm.group(1), ', ')
    if not role:
        raise TitreInvalide
    # 1re puce : « - Ville, XX. Publiée le JJ/MM. Moins de 25 candidats. Salaire non affiché. »
    l1 = _g(r'^\s*-\s*(.+)$', blk[len(blk.split('\n')[0]):], 1, re.MULTILINE) or ''
    phr = [x.strip().rstrip('.') for x in re.split(r'\.\s', l1)]
    ip = next((i for i, x in enumerate(phr) if x.startswith('Publiée')), 1)
    lieu = phr[ip - 1] if ip > 0 else phr[0]
    if ip > 1:  # « - Cabinet X, client « ... ». Ville, Région, XX. Publiée le ... » : titre = poste seul, entreprise sur la puce
        comp, role = phr[0], tm.group(1)
    ville = lieu.split(',')[0].strip()
    if ville and ', ' + ville in role:
        role = role[:role.index(', ' + ville)]  # « Poste, Ville, XX »
    code = lieu.rsplit(',', 1)[-1].strip()
    country = PAYS.get(code) or pays_de(lieu) or pays_de(head)
    sal = re.search(r'Salaire\s*:?\s*([^.\n]+)', blk)
    langue = 'FR' if (country == 'France' or _langue_fr(blk, re.IGNORECASE) or _lieu_fr(lieu)) else 'EN'
    return _offre(comp.strip(), role.strip(), lieu.rsplit(',', 1)[0].strip() if ',' in lieu else lieu, country,
                  langue, _g(r'Lien\s*:\s*(https?://\S+)', blk), rap.src, _candidats(blk), _salaire(sal),
                  _publie_le(blk, rap.dt), int(tm.group(3)))


def parse_general(head, blk, rap):
    """Format E (le plus général) : ### n. <entreprise> : <poste>, <lieu> | <k>/5 (~<score>)."""
    nm = re.match(r'\d+\.\s*(.+?)\s*\|\s*(\d)\s*/\s*5', head)
    if not nm:
        raise TitreInvalide
    corps, vs = nm.group(1), int(nm.group(2))
    comp, reste = split_top(corps, ' : ')
    if not reste:
        raise TitreInvalide
    role, lieu = rsplit_top(reste, ', ')
    if not lieu:  # « poste (lieu) » sans virgule de premier niveau
        pm = re.match(r'(.+?)\s*\(([^()]*)\)\s*$', reste)
        role, lieu = (pm.group(1), pm.group(2)) if pm else (reste, '')
    elif re.search(r'\([^()]*$', role):  # virgule à l'intérieur d'une parenthèse non fermée : garder entier
        role, lieu = reste, ''
    # « Poste, précision du poste (Ville, XX) » : lieu entre parenthèses en fin de ligne,
    # terminé par un code pays -> c'est le lieu ; le reste est le poste
    # (le texte avant la parenthèse commence par une minuscule : précision du poste, pas un lieu ;
    #  sauf « comté de ... » qui est un lieu)
    pm = re.match(r'([^()]*?)\s*\(([^()]*,\s*[A-Z]{2,3})\)\s*$', lieu)
    if pm and pm.group(1) and pm.group(1)[0].islower() and not re.match(r'(comté|county)\b', pm.group(1)):
        role, lieu = role + ', ' + pm.group(1), pm.group(2)
    sal = re.search(r'Salaire\s*:?\s*([^.\n]+)', blk)
    posted = _publie_il_y_a(blk, rap.dt)
    if posted is None:
        pd = re.search(r'Publiée[^\n]*?(\d\d)/(\d\d)/(\d{4})', blk)
        if pd:
            posted = f"{pd.group(3)}-{pd.group(2)}-{pd.group(1)}"
    country = pays_de(lieu) or pays_de(head)
    return _offre(comp.strip(), role.strip(), lieu.strip() or country, country, _langue(blk, country),
                  _g(r'Lien\s*:\s*(https?://\S+)', blk), rap.src, _candidats(blk, CANDIDATS_MINUSCULES), _salaire(sal),
                  posted, vs)


PARSERS = (parse_ancien, parse_pipes, parse_score_100, parse_score_estime, parse_general)


def parse_bloc(head, blk, rap):
    """Offre d'un bloc « ### » : premier format qui reconnaît le titre ; TitreInvalide si aucun n'est exploitable."""
    for parse in PARSERS:
        offre = parse(head, blk, rap)
        if offre is not None:
            return offre


def parse_rapport(f):
    """Offres d'un rapport de veille ; avertissements sur stderr."""
    with open(f, encoding='utf-8') as fh:
        t = fh.read()
    m = re.search(r'^## (?:Offres retenues|Retenues).*?$(.*?)(?=^## |\Z)', t, re.DOTALL | re.MULTILINE)
    if not m:
        print('NO SECTION', f, file=sys.stderr)
        return []
    dt, tag = date_rapport(f)
    rap = Rapport(dt, 'Veille Gmail ' + (tag or f[-13:-3]))
    offres = []
    for blk in re.split(r'^### ', m.group(1), flags=re.MULTILINE)[1:]:
        head = blk.split('\n')[0].strip()
        try:
            offres.append(parse_bloc(head, blk, rap))
        except TitreInvalide:
            print('BAD', f, head, file=sys.stderr)
    return offres


def main():
    # Garde : le 1er argument est le fichier JSON de sortie, jamais un rapport .md (il serait écrasé).
    if len(sys.argv) < 2 or not sys.argv[1].lower().endswith('.json'):
        sys.exit("Usage : parse_veille.py <sortie.json> [Veille/veille-AAAA-MM-JJ[-18h].md ...] ; "
                 "le 1er argument est le fichier JSON ECRIT, jamais le rapport.")
    files = sys.argv[2:] or sorted(glob.glob('Veille/veille-*.md'), key=os.path.getmtime)[-1:]
    out = [o for f in files for o in parse_rapport(f)]
    with open(sys.argv[1], 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    for o in out:
        print(o['veille_score'], '|', o['company'][:45], '|', o['role'][:55], '|', (o['location'] or '')[:30], '|',
              o['country'], '|', o['posted'], '|', o['link'] is not None)


if __name__ == '__main__':
    main()
