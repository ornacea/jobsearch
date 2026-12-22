// Fenêtre d'invitation (shadow root de #interop-outlet) : clic sur « Envoyer », seulement si une note est saisie. GESTE FINAL : toujours confirmé.
(() => {
  const racine = document.querySelector("#interop-outlet")?.shadowRoot || document;
  const boite = racine.querySelector('[role="dialog"]');
  if (!boite) return "Aucune fenêtre d'invitation ouverte : rien envoyé";
  const zone = boite.querySelector("textarea");
  if (!zone || !zone.value.trim()) return "Note vide : rien envoyé";
  const bouton = [...boite.querySelectorAll("button")].find(el => /^(Envoyer|Send)$/i.test(el.innerText.trim()) || /^(Envoyer l.invitation|Send invitation|Envoyer maintenant|Send now)$/i.test((el.getAttribute("aria-label") || "").trim()));
  if (!bouton) return "Bouton « Envoyer » introuvable : rien envoyé";
  if (bouton.disabled) return "Bouton « Envoyer » désactivé : rien envoyé";
  bouton.click();
  return "Invitation envoyée avec la note : " + zone.value;
})()
