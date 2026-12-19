// Avant l'affichage, pour ne pas voir passer l'autre thème
try { if (localStorage.getItem('shiftyTheme') === 'light') document.documentElement.dataset.theme = 'light'; } catch { /* stockage bloqué */ }
