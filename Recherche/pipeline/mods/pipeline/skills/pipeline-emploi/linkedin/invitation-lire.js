// Fenêtre d'invitation (shadow root de #interop-outlet) : texte affiché, note saisie et boutons, pour vérifier sans capture. Lecture seule.
(() => {
  const racine = document.querySelector("#interop-outlet")?.shadowRoot || document;
  const boite = racine.querySelector('[role="dialog"]');
  if (!boite) return "Aucune fenêtre d'invitation ouverte";
  const zone = boite.querySelector("textarea");
  return JSON.stringify({
    texte: boite.innerText.replace(/\n+/g, " | ").slice(0, 600),
    note: zone ? zone.value : null,
    boutons: [...boite.querySelectorAll("button")].map(b => (b.innerText.trim() || b.getAttribute("aria-label") || "").trim()).filter(Boolean),
  }, null, 1);
})()
