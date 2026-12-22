// Fenêtre d'invitation (shadow root de #interop-outlet) : clic sur « Ajouter une note », puis focus sur la zone de texte. N'envoie rien.
(async () => {
  const pause = ms => new Promise(r => setTimeout(r, ms));
  const racine = document.querySelector("#interop-outlet")?.shadowRoot || document;
  const boite = racine.querySelector('[role="dialog"]');
  if (!boite) return "Aucune fenêtre d'invitation ouverte";
  const note = /^(Ajouter une note|Add a note)$/i;
  const bouton = [...boite.querySelectorAll("button")].find(el => note.test(el.innerText.trim()) || note.test((el.getAttribute("aria-label") || "").trim()));
  if (bouton) { bouton.click(); await pause(700); }
  const zone = racine.querySelector('[role="dialog"] textarea');
  if (!zone) return bouton ? "« Ajouter une note » cliqué, zone de texte absente" : "Ni « Ajouter une note » ni zone de texte : pas de note possible";
  zone.focus();
  return "Zone de note prête (" + (zone.maxLength > 0 ? zone.maxLength : "?") + " caractères max, " + zone.value.length + " déjà saisis)";
})()
