# YouTube choisi, pour Nuvio

Extension qui n'affiche que les chaînes YouTube choisies, avec une liste par enfant.
Pas de recherche, pas de recommandations, pas de Shorts.

- `chaines-fils.txt` et `chaines-fille.txt` : les chaînes, une par ligne.
- `mots-interdits.txt` : les vidéos dont le titre contient un de ces mots sont masquées.

Le dossier `fonds` contient les arrière-plans des plateformes affichés par Nuvio sur la TV.

Une modification de ces fichiers relance la mise à jour. Sinon, elle a lieu toutes les 3 heures.
Le dossier `donnees` est géré tout seul : il garde le numéro de chaque vidéo pour que la reprise de lecture reste juste.

## Mise en place
1. Dépôt **public**, puis Settings > Pages > Source : **GitHub Actions**.
2. Onglet Actions > « Mise à jour des vidéos » > Run workflow.
3. Dans Nuvio, ajouter l'addon :
   - liste « fils » : `https://<compte>.github.io/nuvio-youtube/manifest.json`
   - liste « fille » : `https://<compte>.github.io/nuvio-youtube/fille/manifest.json`
