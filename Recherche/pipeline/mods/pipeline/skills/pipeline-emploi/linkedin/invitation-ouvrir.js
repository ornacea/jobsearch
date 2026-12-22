// Profil LinkedIn : ouvre la fenêtre d'invitation (« Se connecter », ou « Plus » puis « Se connecter »). N'envoie rien.
(async () => {
  const pause = ms => new Promise(r => setTimeout(r, ms));
  const haut = document.querySelector("main section") || document.querySelector("main");
  if (!haut) return "Profil introuvable : rien ouvert";
  const libelle = el => (el.getAttribute("aria-label") || "").trim();
  const estConnexion = el => /^(Se connecter|Connect)$/i.test(el.innerText.trim()) || /^(Invitez|Invite) .+ (à rejoindre votre réseau|to connect)/i.test(libelle(el));
  let bouton = [...haut.querySelectorAll('button, [role="button"]')].find(estConnexion);
  if (!bouton) {
    const plus = [...haut.querySelectorAll("button")].find(el => /^(Plus|More)$/i.test(el.innerText.trim()) || /^(Plus d.actions|More actions)$/i.test(libelle(el)));
    if (!plus) return "Ni « Se connecter » ni « Plus » sur le profil (invitation en attente ou déjà en relation ?)";
    plus.click();
    await pause(800);
    bouton = [...document.querySelectorAll('[role="menu"] [role="button"], [role="menuitem"], .artdeco-dropdown__content [role="button"]')].find(estConnexion);
    if (!bouton) return "« Se connecter » absent du menu « Plus » (invitation en attente ou déjà en relation ?)";
  }
  bouton.click();
  await pause(1000);
  const racine = document.querySelector("#interop-outlet")?.shadowRoot || document;
  return racine.querySelector('[role="dialog"]') ? "Fenêtre d'invitation ouverte" : "Clic fait, fenêtre d'invitation non trouvée : vérifier la page";
})()
