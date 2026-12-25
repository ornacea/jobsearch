// Fenêtre d'invitation : texte affiché, note saisie et boutons, pour vérifier sans capture. Lecture seule.
(() => {
  // Fenêtre visible, dans la page (<dialog>, depuis 12/2026) ou dans l'ancien shadow root de #interop-outlet.
  const racines = [document, document.querySelector("#interop-outlet")?.shadowRoot].filter(Boolean);
  const visible = el => el.getClientRects().length > 0;
  const trouverBoite = () => racines.flatMap(r => [...r.querySelectorAll('dialog[open], [role="dialog"]')]).find(b => visible(b) && /invitation/i.test(b.innerText));
  const trouverZone = b => b?.querySelector('textarea, [contenteditable="true"]');
  const texteDe = z => (z.value ?? z.innerText ?? "").trim();
  const boite = trouverBoite();
  if (!boite) return "Aucune fenêtre d'invitation ouverte";
  const zone = trouverZone(boite);
  return JSON.stringify({
    texte: boite.innerText.replace(/\n+/g, " | ").slice(0, 300),
    note: zone ? texteDe(zone) : null,
    boutons: [...boite.querySelectorAll('a, button, [role="button"]')].map(b => (b.innerText.trim() || b.getAttribute("aria-label") || "").trim()).filter(Boolean),
  }, null, 1);
})()
