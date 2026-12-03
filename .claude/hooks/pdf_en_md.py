"""Hook PreToolUse sur Read : un PDF se lit converti en .md (markitdown), jamais directement.

- <nom>.md existe déjà à côté du PDF (et n'est pas plus ancien) → refus, avec le chemin du .md à lire.
- Sinon conversion par markitdown vers <nom>.md, puis refus avec ce chemin.
- markitdown échoue ou rend un texte quasi vide (PDF scanné) → lecture du PDF permise, avec la consigne
  de passer à l'OCR (skill pdf).
Lancer avec un Python qui a markitdown (py -3.14 ici).
"""
import json
import os
import subprocess
import sys

for _f in (sys.stdout, sys.stderr):
    _f.reconfigure(encoding="utf-8")


def refuser(md):
    print(f"PDF à lire converti : lire « {md} » (règle : PDF → .md avec markitdown d'abord).", file=sys.stderr)
    sys.exit(2)


def main():
    try:
        e = json.load(sys.stdin)
    except Exception:
        return
    pdf = (e.get('tool_input') or {}).get('file_path') or ''
    if not pdf.lower().endswith('.pdf') or not os.path.isfile(pdf):
        return
    md = pdf[:-4] + '.md'
    if os.path.isfile(md) and os.path.getmtime(md) >= os.path.getmtime(pdf):
        refuser(md)
    try:
        r = subprocess.run([sys.executable, '-m', 'markitdown', pdf], capture_output=True, timeout=50)
        texte = r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else ''
    except Exception:
        texte = ''
    if len(texte.strip()) < 200:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'allow',
              'additionalContext': 'markitdown n’a rien tiré de ce PDF (scanné ?) : passer à l’OCR (skill pdf).'}}))
        return
    with open(md, 'w', encoding='utf-8', newline='\n') as f:
        f.write(texte)
    refuser(md)


if __name__ == '__main__':
    main()
