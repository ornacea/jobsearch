// Profil LinkedIn : ouvre la fenêtre d'invitation (« Se connecter », ou « Plus » puis « Se connecter »). N'envoie rien.
await (async () => {
  const pause = ms => new Promise(r => setTimeout(r, ms));
  // Fenêtre visible, dans la page (<dialog>, depuis 12/2026) ou dans l'ancien shadow root de #interop-outlet.
  const racines = [document, document.querySelector("#interop-outlet")?.shadowRoot].filter(Boolean);
  const visible = el => el.getClientRects().length > 0;
  const trouverBoite = () => racines.flatMap(r => [...r.querySelectorAll('dialog[open], [role="dialog"]')]).find(b => visible(b) && /invitation/i.test(b.innerText));
  const haut = document.querySelector("main section") || document.querySelector("main");
  const nom = haut?.querySelector("h1, h2")?.innerText.trim();
  if (!nom) return "Profil introuvable : rien ouvert";
  const libelle = el => (el.getAttribute("aria-label") || "").trim();
  const cliquables = (racine, sel) => [...racine.querySelectorAll(sel)].filter(visible);
  // Le libellé « Inviter <nom> à rejoindre votre réseau » doit porter le nom du profil : jamais un profil suggéré.
  const estConnexion = el => /^(Inviter|Invitez|Invite) .+ (à rejoindre votre réseau|to connect)/i.test(libelle(el)) ? libelle(el).includes(nom) : !libelle(el) && /^(Se connecter|Connect)$/i.test(el.innerText.trim());
  const boutons = cliquables(haut, 'a, button, [role="button"]');
  if (boutons.some(el => /^(En attente|Pending)/i.test(libelle(el) || el.innerText.trim()))) return "Invitation déjà en attente : rien ouvert";
  let bouton = boutons.find(estConnexion);
  if (!bouton) {
    const plus = boutons.find(el => /^(Plus|More|Plus d.actions|More actions)$/i.test(libelle(el) || el.innerText.trim()));
    if (!plus) return "Ni « Se connecter » ni « Plus » sur le profil (déjà en relation ?)";
    plus.click();
    for (let i = 0; i < 10 && !bouton; i++) {
      await pause(300);
      bouton = cliquables(document, '[role="menu"] [role="button"], [role="menuitem"], .artdeco-dropdown__content [role="button"]').find(estConnexion);
    }
    if (!bouton) return "« Se connecter » absent du menu « Plus » (invitation en attente ou déjà en relation ?)";
  }
  bouton.click();
  for (let i = 0; i < 15; i++) {
    await pause(300);
    if (trouverBoite()) return "Fenêtre d'invitation ouverte pour " + nom;
  }
  return "Clic fait, fenêtre d'invitation non trouvée : vérifier la page";
})()
