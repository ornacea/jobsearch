// Visiteurs du profil (page analytics/profile-views) : URL et lignes de texte de chaque visiteur nommé. Lecture seule.
(() => {
  const vus = new Map();
  for (const a of document.querySelectorAll('main a[href*="/in/"]')) {
    const url = a.href.split("?")[0];
    if (vus.has(url)) continue;
    const bloc = a.closest("li") || a.parentElement;
    const lignes = (bloc ? bloc.innerText : a.innerText).split("\n").map(s => s.trim()).filter(Boolean);
    if (lignes.length) vus.set(url, { url, lignes: lignes.slice(0, 8) });
  }
  return JSON.stringify([...vus.values()], null, 1);
})()
