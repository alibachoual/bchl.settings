# Nuvio : Tops IMDb et liste des notes basses

Deux rangées, « Top 100 IMDb » (films) et « Top 50 IMDb » (séries), recalculées chaque jour et publiées ici.

Adresse à ajouter dans les extensions de Nuvio : `https://alibachoual.github.io/bchl.settings/nuvio/top100/manifest.json`

- **Modifier la liste** : ouvre [`ma-liste.txt`](ma-liste.txt), touche le crayon, modifie, puis **Commit changes**. Les explications sont dans le fichier.
- **Classement du moment** : [`classement.md`](classement.md).

Longs métrages avec au moins 25 000 votes, sans les documentaires, triés avec la formule publiée par IMDb : (votes × note + 25 000 × 7) ÷ (votes + 25 000). IMDb ne compte que ses votants réguliers, une donnée non publique : quelques films diffèrent donc du classement officiel.

Les productions indiennes et turques sont écartées des deux listes (langue d'origine, sinon pays, d'après Wikidata), sauf les films qui dépassent 400 000 votes IMDb. Un film nommé dans `[ajouter]` reste toujours.

Données : [IMDb Non-Commercial Datasets](https://developer.imdb.com/non-commercial-datasets/), pour un usage personnel et non commercial. Information courtesy of IMDb (https://www.imdb.com). Used with permission. Titres français : Wikidata.

`top100/sous-la-note.bin` contient les numéros IMDb des films et séries notés en dessous de 6,0 (note globale de la série, jamais celle d'un épisode). L'application TV s'en sert pour les masquer.

`top100/notes/sous-5.bin` à `sous-100.bin` : la même chose pour chaque demi-point (5 = 0,5 ; 65 = 6,5), pour la note minimum choisie dans l'application.
