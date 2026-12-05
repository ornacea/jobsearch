"""Hook Stop : une réponse de Claude ne se termine jamais par « Bien à vous ».

Cette formule est réservée aux messages rédigés pour l'utilisateur. On regarde la dernière ligne non vide
du dernier message de Claude, hors bloc de code et hors citation (« > ») : un brouillon présenté ainsi
peut finir par la formule. Sinon → Claude reprend la main pour finir autrement (une seule fois).
"""
import json
import re
import sys

for _f in (sys.stdout, sys.stderr):
    _f.reconfigure(encoding="utf-8")

FORMULE = re.compile(r'^\W*bien\s+à\s+vous\W*$', re.IGNORECASE)


def dernier_texte(transcript):
    texte = ''
    try:
        with open(transcript, encoding='utf-8') as f:
            for ligne in f:
                try:
                    m = json.loads(ligne)
                except Exception:
                    continue
                if m.get('type') != 'assistant':
                    continue
                blocs = [b.get('text', '') for b in (m.get('message') or {}).get('content') or []
                         if isinstance(b, dict) and b.get('type') == 'text']
                if any(t.strip() for t in blocs):
                    texte = '\n'.join(blocs)
    except Exception:
        pass
    return texte


def derniere_ligne_libre(texte):
    dans_code, derniere = False, ''
    for ligne in texte.splitlines():
        if ligne.strip().startswith('```'):
            dans_code = not dans_code
            derniere = ''
            continue
        if not dans_code and ligne.strip():
            derniere = '' if ligne.lstrip().startswith('>') else ligne.strip()
    return '' if dans_code else derniere


def main():
    try:
        e = json.load(sys.stdin)
    except Exception:
        return
    if e.get('stop_hook_active'):
        return
    texte = e.get('last_assistant_message') or dernier_texte(e.get('transcript_path') or '')
    if FORMULE.match(derniere_ligne_libre(texte)):
        print(json.dumps({'decision': 'block', 'reason':
              "Ta réponse finit par « Bien à vous », réservé aux messages rédigés pour l'utilisateur. "
              "Ajoute seulement une très courte ligne de clôture, sans cette formule et sans t'excuser."}))


if __name__ == '__main__':
    main()
