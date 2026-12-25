// Fenêtre d'invitation : clic sur « Envoyer », seulement si une note est saisie. GESTE FINAL : toujours confirmé.
(() => {
  // Fenêtre visible, dans la page (<dialog>, depuis 12/2026) ou dans l'ancien shadow root de #interop-outlet.
  const racines = [document, document.querySelector("#interop-outlet")?.shadowRoot].filter(Boolean);
  const visible = el => el.getClientRects().length > 0;
  const trouverBoite = () => racines.flatMap(r => [...r.querySelectorAll('dialog[open], [role="dialog"]')]).find(b => visible(b) && /invitation/i.test(b.innerText));
  const trouverZone = b => b?.querySelector('textarea, [contenteditable="true"]');
  const texteDe = z => (z.value ?? z.innerText ?? "").trim();
  const boite = trouverBoite();
  if (!boite) return "Aucune fenêtre d'invitation ouverte : rien envoyé";
  const zone = trouverZone(boite);
  if (!zone || !texteDe(zone)) return "Note vide : rien envoyé";
  const bouton = [...boite.querySelectorAll("button")].find(el => /^(Envoyer|Send)$/i.test(el.innerText.trim()) || /^(Envoyer l.invitation|Send invitation|Envoyer maintenant|Send now)$/i.test((el.getAttribute("aria-label") || "").trim()));
  if (!bouton) return "Bouton « Envoyer » introuvable : rien envoyé";
  if (bouton.disabled) return "Bouton « Envoyer » désactivé : rien envoyé";
  const note = texteDe(zone);
  bouton.click();
  return "Clic sur « Envoyer » fait, note : " + note;
})()
