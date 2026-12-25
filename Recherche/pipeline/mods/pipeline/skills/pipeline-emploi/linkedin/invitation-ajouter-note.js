// Fenêtre d'invitation : clic sur « Ajouter une note », puis focus sur la zone de texte. N'envoie rien.
await (async () => {
  const pause = ms => new Promise(r => setTimeout(r, ms));
  // Fenêtre visible, dans la page (<dialog>, depuis 12/2026) ou dans l'ancien shadow root de #interop-outlet.
  const racines = [document, document.querySelector("#interop-outlet")?.shadowRoot].filter(Boolean);
  const visible = el => el.getClientRects().length > 0;
  const trouverBoite = () => racines.flatMap(r => [...r.querySelectorAll('dialog[open], [role="dialog"]')]).find(b => visible(b) && /invitation/i.test(b.innerText));
  const trouverZone = b => b?.querySelector('textarea, [contenteditable="true"]');
  const texteDe = z => (z.value ?? z.innerText ?? "").trim();
  const boite = trouverBoite();
  if (!boite) return "Aucune fenêtre d'invitation ouverte";
  const note = /^(Ajouter une note|Add a note)$/i;
  const bouton = [...boite.querySelectorAll('a, button, [role="button"]')].find(el => note.test(el.innerText.trim()) || note.test((el.getAttribute("aria-label") || "").trim()));
  let zone = trouverZone(boite);
  if (!zone && bouton) {
    bouton.click();
    for (let i = 0; i < 15 && !zone; i++) { await pause(300); zone = trouverZone(trouverBoite()); }
  }
  if (!zone) return bouton ? "« Ajouter une note » cliqué, zone de texte absente" : "Ni « Ajouter une note » ni zone de texte : pas de note possible";
  zone.focus();
  return "Zone de note prête (300 caractères max, " + texteDe(zone).length + " déjà saisis)";
})()
