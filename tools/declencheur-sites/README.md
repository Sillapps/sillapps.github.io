# Déclencheur des sites de données

GitHub ne lance qu'une partie des déclenchements `schedule` des sites de données (mesuré le 07/12/2026 : scioperi 1 à 3 builds par jour au lieu de 24, carburants 1 à 3 au lieu de 9, energie avec les prix du lendemain vers 20 h 30 au lieu de 13 h). Un `workflow_dispatch` part tout de suite. Le Worker Cloudflare `sillapps-declencheur` (compte sillapps.pro) lance donc `build.yml` de chaque site à l'heure voulue. Les `schedule` des dépôts restent en secours.

- Code : `worker.js` (copie du code déployé ; le tableau de bord a la version d'une seule ligne, même contenu sans commentaires).
- Cron Cloudflare : `5,35 * * * *` (UTC). Calendrier dans `targets()` : scioperi toutes les heures, carburants aux heures impaires de 5 h à 21 h UTC, energie à 11 h 35, de 12 h 05 à 15 h 05 toutes les 30 minutes, puis 22 h 05 et 23 h 05.
- Secret `GH_TOKEN` : jeton GitHub fin du compte Sillapps, limité aux 3 dépôts `sillapps-web-*`, droit Actions en lecture et écriture, rien d'autre. Date d'expiration : voir la page des jetons GitHub. À son expiration, les builds ne partent plus que par les `schedule` de GitHub : en créer un nouveau avec les mêmes droits et remplacer le secret.
- Journaux : onglet Observability du Worker (une ligne par passage, par exemple `sillapps-web-scioperi 204`). Un statut autre que 204 fait échouer le passage.
- Coût : 0 (offre gratuite Workers, 48 passages par jour).
