// Appliquer le thème enregistré avant la première peinture de la page.
try {
  const theme = localStorage.getItem("theme");
  if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
} catch {
  // Le thème du système reste actif quand le stockage du navigateur est désactivé.
}
