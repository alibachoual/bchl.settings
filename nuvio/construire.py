#!/usr/bin/env python3
"""Construit l'extension Nuvio à partir de ma-liste.txt et des données IMDb.

Usage : python3 construire.py [dossier_de_sortie]     (par défaut : site)
Aucune dépendance. Les données viennent de https://datasets.imdbws.com/
"""
import gzip
import html
import json
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent
CACHE = ICI / ".cache"
SOURCE = "https://datasets.imdbws.com/"
SERIES = "imdb-top-series"
TITRES = {"tt0944947": "Game of Thrones"}   # titres plus connus que celui de Wikidata
CATALOGUE = "epure-top"   # le plugin Épure reconnaît la rangée à ce nom : ne pas changer
MOYENNE = 7.0             # note vers laquelle sont ramenés les films qui ont peu de votes
POIDS = 25_000            # force de ce rappel (formule publique du Top 250)
NOTE_MINIMUM = 6.0        # sous cette note, un film ou une série entre dans sous-la-note.bin
TYPES_FILTRE = {"movie", "tvMovie", "video", "tvSpecial", "tvSeries", "tvMiniSeries"}   # jamais les épisodes
TYPES_FILM = {"movie", "tvMovie", "video", "short", "tvShort", "tvSpecial"}


def arret(message):
    sys.exit(f"ERREUR : {message}\nLa liste déjà en ligne n'a pas été modifiée.")


def lire_reglages(texte):
    r = {"nom": "Top 100 IMDb", "taille": 100, "nom-series": "Top 50 IMDb", "taille-series": 50, "mode": "auto", "votes-minimum": 25_000}
    listes = {"ajouter": [], "exclure": []}
    section = None
    for n, brut in enumerate(texte.lstrip("\ufeff").splitlines(), 1):
        ligne = re.sub(r"(^|\s)#.*$", "", brut).strip()
        if not ligne:
            continue
        if ligne.startswith("["):
            section = ligne.strip("[] ").lower()
            if section not in listes:
                arret(f"ligne {n} : section inconnue « {ligne} » (attendu : [ajouter] ou [exclure]).")
        elif section is None:
            cle, egal, valeur = (x.strip() for x in ligne.partition("="))
            cle = cle.lower()
            if not egal or cle not in r or not valeur:
                arret(f"ligne {n} : réglage incompris « {ligne} ».")
            if isinstance(r[cle], int):
                if not re.sub(r"\s", "", valeur).isdecimal():
                    arret(f"ligne {n} : « {cle} » doit être un nombre.")
                valeur = int(re.sub(r"\s", "", valeur))
            r[cle] = valeur
        else:
            m = re.search(r"\btt\d{7,}\b", ligne)
            if not m:
                arret(f"ligne {n} : pas d'identifiant IMDb (tt...) dans « {ligne} ».")
            place = re.search(r"@\s*(\d+)\s*$", ligne)
            if "@" in ligne and (not place or int(place[1]) < 1):
                arret(f"ligne {n} : position incomprise dans « {ligne} » (exemple : @ 5).")
            listes[section].append((m[0], int(place[1]) if place else None))
    r["mode"] = r["mode"].lower()
    if r["mode"] not in ("auto", "manuel"):
        arret("« mode » doit être auto ou manuel.")
    if not 1 <= r["taille"] <= 1000:
        arret("« taille » doit être comprise entre 1 et 1000.")
    ids = [i for i, _ in listes["ajouter"]]
    doubles = {i for i in ids if ids.count(i) > 1} | (set(ids) & {i for i, _ in listes["exclure"]})
    if doubles:
        arret(f"film présent deux fois dans ma-liste.txt : {', '.join(sorted(doubles))}.")
    return {**r, **listes}


def telecharger(nom):
    CACHE.mkdir(exist_ok=True)
    cible = CACHE / nom
    if cible.exists() and time.time() - cible.stat().st_mtime < 20 * 3600:
        return cible
    demande = urllib.request.Request(SOURCE + nom, headers={"User-Agent": "top100-stremio-perso"})
    partiel = cible.with_suffix(".part")
    for essai in range(3):
        try:
            with urllib.request.urlopen(demande, timeout=120) as rep, open(partiel, "wb") as f:
                shutil.copyfileobj(rep, f, 1 << 20)
            partiel.replace(cible)
            return cible
        except OSError as e:
            if essai == 2:
                arret(f"téléchargement de {nom} impossible ({e}).")
            time.sleep(20)


def lignes(chemin):
    with gzip.open(chemin, "rt", encoding="utf-8", newline="\n") as f:
        next(f)
        for ligne in f:
            yield ligne.rstrip("\n").split("\t")


def charger(votes_min, voulus):
    """Films assez votés, plus ceux demandés à la main."""
    notes, toutes, cotes = {}, {}, []
    for i, note, votes in lignes(telecharger("title.ratings.tsv.gz")):
        if int(votes) >= votes_min or i in voulus:
            notes[i] = (float(note), int(votes))
        toutes[i] = round(float(note) * 10)
    films = {}
    for c in lignes(telecharger("title.basics.tsv.gz")):
        i = c[0]
        if i in toutes and c[1] in TYPES_FILTRE:
            cotes.append((int(i[2:]), toutes[i]))
        if i in notes or i in voulus:
            note, votes = notes.get(i, (None, 0))
            films[i] = {"id": i, "type": c[1], "titre": c[2], "annee": c[5].replace("\\N", ""), "fin": c[6].replace("\\N", ""),
                        "genres": c[8], "note": note, "votes": votes}
    return films, sorted(cotes)


def score(f):
    return (f["votes"] * f["note"] + POIDS * MOYENNE) / (f["votes"] + POIDS)


def composer(r, films):
    ajouts = []
    for i, place in r["ajouter"]:
        if i not in films:
            arret(f"{i} est introuvable chez IMDb.")
        if films[i]["type"] not in TYPES_FILM:
            arret(f"{i} ({films[i]['titre']}) n'est pas un film : [ajouter] n'accepte que des films.")
        ajouts.append((films[i], place))
    if r["mode"] == "manuel":
        if not ajouts:
            arret("le mode manuel demande au moins un film dans [ajouter].")
        return [f for f, _ in ajouts][:r["taille"]]
    if len(ajouts) > r["taille"]:
        arret("il y a plus de films ajoutés que de places dans la liste.")
    hors = {i for i, _ in r["ajouter"]} | {i for i, _ in r["exclure"]}
    # Comme IMDb : longs métrages de cinéma, sans les documentaires
    choix = [f for f in films.values() if f["type"] == "movie" and "Documentary" not in f["genres"]
             and f["votes"] >= r["votes-minimum"] and f["id"] not in hors]
    choix.sort(key=lambda f: (-score(f), -f["votes"]))
    liste = sans_inde_ni_turquie(choix[:r["taille"] + 80], set())[:r["taille"] - len(ajouts)]
    if len(liste) + len(ajouts) < r["taille"]:
        arret("pas assez de films : baisse « taille » ou « votes-minimum ».")
    liste += [f for f, place in ajouts if not place]
    for f, place in sorted((a for a in ajouts if a[1]), key=lambda a: a[1]):
        liste.insert(place - 1, f)
    return liste


# Productions indiennes et turques écartées, sauf les plus connues (Wikidata : langue d'origine, sinon pays)
LANGUES = {"Q1568", "Q5885", "Q8097", "Q36236", "Q33673", "Q9610", "Q1571", "Q58635", "Q5137", "Q33810", "Q29401", "Q256"}
PAYS = {"Q668", "Q43"}
CONNU = 400_000    # au-delà de ce nombre de votes IMDb, un film reste dans la liste


def wikidata(requete):
    for essai in range(3):
        try:
            rep = urllib.request.urlopen(urllib.request.Request(
                "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(requete),
                headers={"User-Agent": "top100-perso/1.0"}), timeout=90)
            return json.load(rep)["results"]["bindings"]
        except (OSError, ValueError, KeyError) as e:
            if essai == 2:
                arret(f"Wikidata ne répond pas ({e}).")
            time.sleep(20)


def sans_inde_ni_turquie(liste, garder):
    q = ('SELECT ?i ?p ?v WHERE { VALUES ?i { %s } ?f wdt:P345 ?i. '
         '{ ?f wdt:P364 ?v. BIND("l" AS ?p) } UNION { ?f wdt:P495 ?v. BIND("p" AS ?p) } }'
         % " ".join(f'"{f["id"]}"' for f in liste))
    infos = {}
    for b in wikidata(q):
        infos.setdefault((b["i"]["value"], b["p"]["value"]), set()).add(b["v"]["value"].rsplit("/", 1)[1])

    def ecarte(f):
        langues, pays = infos.get((f["id"], "l"), set()), infos.get((f["id"], "p"), set())
        exotique = langues <= LANGUES if langues else bool(pays) and pays <= PAYS
        return exotique and f["id"] not in garder and (f["type"] != "movie" or f["votes"] < CONNU)
    retires = [f["titre"] for f in liste if ecarte(f)]
    print("Écartés :", ", ".join(retires) or "aucun")
    return [f for f in liste if not ecarte(f)]


def series(r, films):
    """Séries et mini-séries, documentaires compris, comme le classement d'IMDb."""
    hors = {i for i, _ in r["exclure"]}
    choix = [f for f in films.values() if f["type"] in ("tvSeries", "tvMiniSeries")
             and f["votes"] >= r["votes-minimum"] and f["id"] not in hors]
    choix.sort(key=lambda f: (-score(f), -f["votes"]))
    return sans_inde_ni_turquie(choix[:r["taille-series"] + 60], set())[:r["taille-series"]]


def titres_fr(liste):
    """Titres français (Wikidata). En cas de panne, on garde le titre d'IMDb."""
    q = ('SELECT ?i ?t (LANG(?t) AS ?l) WHERE { VALUES ?i { %s } ?f wdt:P345 ?i; rdfs:label ?t. '
         'FILTER(LANG(?t) IN ("fr","mul")) }' % " ".join(f'"{f["id"]}"' for f in liste))
    try:
        rep = urllib.request.urlopen(urllib.request.Request(
            "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q),
            headers={"User-Agent": "top100-perso/1.0"}), timeout=90)
        noms = json.load(rep)["results"]["bindings"]
    except (OSError, ValueError, KeyError) as e:
        print(f"Titres français indisponibles ({e})")
        return
    noms.sort(key=lambda b: b["l"]["value"] == "fr")
    d = {b["i"]["value"]: b["t"]["value"] for b in noms}
    for f in liste:
        f["titre"] = TITRES.get(f["id"]) or d.get(f["id"], f["titre"])


def compacter(numeros):
    """Numéros IMDb triés : on n'écrit que les écarts, 7 bits par octet."""
    octets, avant = bytearray(), 0
    for n in numeros:
        ecart, avant = n - avant, n
        while ecart > 127:
            octets.append(ecart & 127 | 128)
            ecart >>= 7
        octets.append(ecart)
    return bytes(octets)


def ecrire(sortie, r, liste, top_series):
    shutil.rmtree(sortie, ignore_errors=True)
    (sortie / "catalog" / "movie").mkdir(parents=True)
    (sortie / "catalog" / "series").mkdir()

    def en_json(chemin, contenu):
        chemin.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")

    en_json(sortie / "manifest.json", {
        "id": "perso.epure.top", "version": "1.1.0", "name": r["nom"],
        "description": "Les films et les séries les mieux notés sur IMDb.",
        "resources": ["catalog"], "types": ["movie", "series"], "idPrefixes": ["tt"],
        "catalogs": [{"type": "movie", "id": CATALOGUE, "name": r["nom"]},
                     {"type": "series", "id": SERIES, "name": r["nom-series"]}],
    })
    for genre, ident, films in (("movie", CATALOGUE, liste), ("series", SERIES, top_series)):
        metas = []
        for f in films:
            art = lambda quoi, taille: f"https://images.metahub.space/{quoi}/{taille}/{f['id']}/img"
            m = {"id": f["id"], "type": genre, "name": f["titre"], "poster": art("poster", "medium"),
                 "background": art("background", "medium"), "logo": art("logo", "medium")}
            if f["annee"]:
                fin = f.get("fin", "")
                m["releaseInfo"] = f["annee"] + ("" if genre == "movie" or fin == f["annee"] else "-" + fin)
            if f["note"] is not None:
                m["imdbRating"] = f"{f['note']:.1f}"
            metas.append(m)
        en_json(sortie / "catalog" / genre / f"{ident}.json", {"metas": metas})

    nom = html.escape(r["nom"])
    (sortie / "index.html").write_text(f"""<!DOCTYPE html>
<html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta name="robots" content="noindex"><title>{nom}</title>
<style>body{{font:16px/1.6 -apple-system,sans-serif;background:#0b0b0d;color:#f5f5f7;max-width:40rem;margin:4rem auto;padding:0 1.5rem}}code{{background:#1d1d20;padding:.6rem .8rem;border-radius:.6rem;display:block;overflow-wrap:anywhere}}li{{color:#c7c7cc}}</style>
<h1>{nom}</h1><p>Adresse à coller dans Nuvio :</p><code id="a"></code>
<ol>{"".join(f"<li>{html.escape(f['titre'])} ({f['annee']})</li>" for f in liste)}</ol>
<script>document.getElementById("a").textContent=new URL("manifest.json",location.href).href</script></html>
""", encoding="utf-8")

    tableaux = ["\n".join(
        f"| {n} | [{f['titre'].replace('|', '/')}](https://www.imdb.com/title/{f['id']}/) | {f['annee']} "
        f"| {f['note'] if f['note'] is not None else '-'} | {f['votes'] // 1000} | `{f['id']}` |"
        for n, f in enumerate(l, 1)) for l in (liste, top_series)]
    (ICI / "classement.md").write_text(
        f"# {r['nom']}\n\nFichier généré automatiquement : pour changer la liste, modifie `ma-liste.txt`.\n\n"
        f"| # | Film | Année | Note | Votes (milliers) | Identifiant |\n|--:|---|---|--:|--:|---|\n{tableaux[0]}\n\n"
        f"# {r['nom-series']} (séries)\n\n| # | Série | Année | Note | Votes (milliers) | Identifiant |\n|--:|---|---|--:|--:|---|\n{tableaux[1]}\n",
        encoding="utf-8")


def main():
    sortie = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ICI / "site"
    r = lire_reglages((ICI / "ma-liste.txt").read_text(encoding="utf-8"))
    films, cotes = charger(r["votes-minimum"], {i for i, _ in r["ajouter"]})
    liste = composer(r, films)
    top_series = series(r, films)
    titres_fr(liste + top_series)
    basses = [n for n, x in cotes if x < NOTE_MINIMUM * 10]
    if len(basses) < 100_000:
        arret(f"seulement {len(basses)} titres sous {NOTE_MINIMUM} : données IMDb incomplètes.")
    ecrire(sortie, r, liste, top_series)
    (sortie / "sous-la-note.bin").write_bytes(compacter(basses))
    # Un fichier par demi-point, pour la note minimum choisie sur la TV
    (sortie / "notes").mkdir()
    for s in range(5, 101, 5):
        (sortie / "notes" / f"sous-{s}.bin").write_bytes(compacter([n for n, x in cotes if x < s]))
    print(f"{len(basses)} films et séries sous {NOTE_MINIMUM}")
    print(f"{len(liste)} films. 1er : {liste[0]['titre']} ; dernier : {liste[-1]['titre']}")


if __name__ == "__main__":
    main()
