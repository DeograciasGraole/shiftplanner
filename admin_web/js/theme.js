// Avant l'affichage, pour ne pas voir passer l'autre thème
try { if (localStorage.getItem('shiftyTheme') === 'dark') document.documentElement.dataset.theme = 'dark'; } catch { /* stockage bloqué */ }
