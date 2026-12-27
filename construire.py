#!/usr/bin/env python3
"""Extension YouTube pour Nuvio : uniquement les chaînes des fichiers chaines-*.txt.

Usage : python3 construire.py [dossier]
Produit des fichiers statiques (manifest, rangées, fiches, flux). Aucune recherche,
aucune recommandation : ce qui n'est pas dans ces fichiers n'existe pas pour Nuvio.
"""
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ICI = Path(__file__).resolve().parent
DONNEES = ICI / "donnees"
MAX_VIDEOS = 300      # vidéos gardées par chaîne
MAX_FICHE = 40        # vidéos lisibles depuis la fiche d'une chaîne sur LG
MAX_RECENTES = 200    # vidéos dans la rangée « Dernières vidéos »
PAGE = 100
# Fichier de chaînes -> dossier publié. La première liste reste à la racine :
# c'est l'adresse installée au départ.
LISTES = {"chaines-fils.txt": "", "chaines-fille.txt": "fille"}
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "m": "http://search.yahoo.com/mrss/"}


def lignes(nom):
    texte = (ICI / nom).read_text(encoding="utf-8")
    return [l.strip() for l in texte.splitlines() if l.strip() and not l.strip().startswith("#")]


def simplifie(texte):
    sans = unicodedata.normalize("NFKD", texte)
    sans = "".join(c for c in sans if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sans).split())


def filtre():
    motifs = []
    for mot in lignes("mots-interdits.txt"):
        base = simplifie(mot)
        if base:
            motifs.append(re.escape(base) + ("" if mot.endswith("*") else r"\b"))
    return re.compile(r"\b(?:" + "|".join(motifs) + ")") if motifs else None


def adresse(ligne):
    m = re.search(r"(UC[\w-]{22})", ligne)
    if m:
        return f"https://www.youtube.com/channel/{m.group(1)}/videos"
    m = re.search(r"@([\w.\-À-ÿ]+)", ligne)
    if m:
        return f"https://www.youtube.com/@{m.group(1)}/videos"
    raise ValueError(f"adresse de chaîne non reconnue : {ligne}")


def yt_dlp(url, *options):
    r = subprocess.run(["yt-dlp", "--flat-playlist", "-I", f"1:{MAX_VIDEOS}", "-J", *options, url],
                       capture_output=True, text=True, timeout=300)
    if r.returncode or not r.stdout.strip():
        raise RuntimeError((r.stderr.strip().splitlines() or ["réponse vide"])[-1])
    return json.loads(r.stdout)


def sans_liens(texte):
    """Retire les lignes de liens, réseaux sociaux et mots-dièse : inutiles pour un enfant."""
    gardees = [l.strip() for l in texte.splitlines()
               if not re.search(r"https?://|www\.|\S@\S|#\w", l)]
    return "\n".join(l for l in gardees if l)[:600]


def flux_rss(cid):
    """Titre d'origine, date exacte et description des 15 dernières vidéos."""
    try:
        with urllib.request.urlopen(
                f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=30) as r:
            racine = ET.fromstring(r.read())
    except Exception as e:
        print(f"  flux RSS indisponible ({e})")
        return {}
    res = {}
    for e in racine.findall("a:entry", NS):
        res[e.findtext("yt:videoId", "", NS)] = {
            "titre": e.findtext("a:title", "", NS),
            "date": e.findtext("a:published", "", NS)[:10],
            "description": sans_liens(e.findtext("m:group/m:description", "", NS) or "")}
    return res


def met_a_jour(ligne, aujourdhui):
    """Fusionne ce que YouTube annonce avec ce qui est déjà enregistré."""
    url = adresse(ligne)
    fr = yt_dlp(url, "--extractor-args", "youtube:lang=fr")
    dates = {}
    try:
        for e in yt_dlp(url, "--extractor-args", "youtubetab:approximate_date").get("entries") or []:
            if e.get("timestamp"):
                dates[e["id"]] = dt.datetime.fromtimestamp(e["timestamp"], dt.timezone.utc).date().isoformat()
    except Exception as e:
        print(f"  dates approximatives indisponibles ({e})")
    cid = fr["channel_id"]
    fichier = DONNEES / f"{cid}.json"
    ancien = json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {"videos": {}}
    videos = ancien["videos"]
    rss = flux_rss(cid)

    entrees = [e for e in fr.get("entries") or []
               if e.get("id") and e.get("duration")               # ni direct, ni à venir
               and e.get("availability") in (None, "public")]
    if not entrees:
        raise RuntimeError("aucune vidéo trouvée")
    limite = aujourdhui.isoformat()
    # Du plus ancien au plus récent : un numéro d'épisode attribué ne change plus,
    # sinon la reprise de lecture pointerait sur une autre vidéo.
    for e in reversed(entrees):
        v = videos.setdefault(e["id"], {})
        r = rss.get(e["id"], {})
        v["titre"] = r.get("titre") or v.get("titre") or e["title"]
        v["duree"] = int(e["duration"])
        if r.get("description"):
            v["description"] = r["description"]
        if "numero" not in v:
            v["date"] = r.get("date") or dates.get(e["id"]) or limite
            v["saison"] = int(v["date"][:4])
            v["numero"] = 1 + max((x["numero"] for x in videos.values()
                                   if x.get("saison") == v["saison"] and "numero" in x), default=0)
        elif r.get("date"):
            v["date"] = r["date"]
    # Retire ce que YouTube ne propose plus et ce qui dépasse la limite.
    presents = [e["id"] for e in entrees]
    videos = {i: videos[i] for i in presents}

    images = fr.get("thumbnails") or []
    avatar = next((t["url"] for t in images if t.get("id") == "avatar_uncropped"), None)
    banniere = next((t["url"] for t in images if t.get("id") == "banner_uncropped"), None)
    donnees = {"id": cid, "source": ligne, "nom": fr.get("channel") or ligne, "description": sans_liens(fr.get("description") or ""),
               "avatar": avatar, "banniere": banniere, "videos": videos}
    fichier.parent.mkdir(exist_ok=True)
    fichier.write_text(json.dumps(donnees, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return donnees


def deja_connue(ligne):
    for f in DONNEES.glob("UC*.json"):
        c = json.loads(f.read_text(encoding="utf-8"))
        if c.get("source") == ligne:
            return c
    return None


def ecrit(racine, chemin, contenu):
    f = racine / chemin
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(contenu, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def ecrit_rangee(racine, type_, id_, metas):
    ecrit(racine, f"catalog/{type_}/{id_}.json", {"metas": metas[:PAGE]})
    # Une page vide termine le défilement au lieu d'une erreur 404.
    for debut in range(PAGE, len(metas) + PAGE, PAGE):
        ecrit(racine, f"catalog/{type_}/{id_}/skip={debut}.json", {"metas": metas[debut:debut + PAGE]})


def duree(s):
    h, m = s // 3600, (s % 3600) // 60
    return f"{h} h {m:02d} min" if h else f"{max(m, 1)} min"


def construit(racine, chaines, interdit, suffixe):
    recentes, fiches = [], []
    for c in chaines:
        gardees = [(i, v) for i, v in c["videos"].items()
                   if not (interdit and interdit.search(simplifie(v["titre"])))]
        print(f"  {c['nom']} : {len(gardees)} vidéos, {len(c['videos']) - len(gardees)} masquées")
        episodes = []
        for rang, (vid, v) in enumerate(gardees):
            image = f"https://i.ytimg.com/vi/{vid}/hq720.jpg"
            texte = v.get("description") or f"Une vidéo de {c['nom']}."
            sortie = f"{v['date']}T12:00:00.000Z"
            apercu = {"id": f"ytv_{vid}", "type": "movie", "name": v["titre"], "poster": image,
                      "posterShape": "landscape", "background": image, "description": texte,
                      "releaseInfo": c["nom"], "runtime": duree(v["duree"]), "genres": [c["nom"]]}
            recentes.append((v["date"], -rang, apercu))
            ecrit(racine, f"meta/movie/ytv_{vid}.json", {"meta": {
                **apercu, "released": sortie, "releaseInfo": v["date"][:4],  # la fiche attend une année
                # Sur LG, Nuvio ne lit YouTube que par le bouton « bande-annonce ».
                "trailers": [{"source": vid, "type": "Trailer", "name": v["titre"]}]}})
            # ytId seul : avec un lien externe en plus, Nuvio ouvrirait le navigateur.
            flux = {"streams": [{"name": "YouTube", "title": f"{c['nom']} · {duree(v['duree'])}", "ytId": vid}]}
            ecrit(racine, f"stream/movie/ytv_{vid}.json", flux)
            ecrit(racine, f"stream/series/ytv_{vid}.json", flux)
            episodes.append({"id": f"ytv_{vid}", "title": v["titre"], "season": v["saison"],
                             "episode": v["numero"], "released": sortie, "thumbnail": image, "overview": texte})
        if not episodes:
            continue
        fiche = {"id": f"ytc_{c['id']}", "type": "series", "name": c["nom"], "poster": c["avatar"],
                 "posterShape": "square", "background": c["banniere"] or episodes[0]["thumbnail"],
                 "description": c["description"] or f"Les vidéos de {c['nom']}.", "genres": ["YouTube"]}
        fiches.append(fiche)
        ecrit(racine, f"meta/series/ytc_{c['id']}.json", {"meta": {
            **fiche, "videos": episodes,
            "trailers": [{"source": i, "type": "Trailer", "name": v["titre"],
                          "thumbnail": f"https://i.ytimg.com/vi/{i}/hq720.jpg"} for i, v in gardees[:MAX_FICHE]]}})
    recentes.sort(key=lambda x: (x[0], x[1]), reverse=True)
    ecrit_rangee(racine, "movie", "youtube-recentes", [r[2] for r in recentes[:MAX_RECENTES]])
    ecrit_rangee(racine, "series", "youtube-chaines", fiches)
    ecrit(racine, "manifest.json", {
        "id": "perso.nuvio.youtube" + suffixe, "version": "1.2.0", "name": "YouTube choisi",
        "description": "Uniquement les chaînes YouTube choisies à la maison.",
        "types": ["movie", "series"], "idPrefixes": ["ytv_", "ytc_"],
        "resources": ["catalog", "meta", "stream"],
        "catalogs": [
            {"type": "movie", "id": "youtube-recentes", "name": "YouTube | Dernières vidéos", "extra": [{"name": "skip"}]},
            {"type": "series", "id": "youtube-chaines", "name": "YouTube | Chaînes", "extra": [{"name": "skip"}]}]})


def main():
    racine = Path(sys.argv[1] if len(sys.argv) > 1 else "site")
    aujourdhui = dt.datetime.now(dt.timezone.utc).date()
    listes = {nom: list(dict.fromkeys(lignes(nom))) for nom in LISTES}
    connues = {}
    # Une chaîne présente dans plusieurs listes n'est lue qu'une fois.
    for ligne in dict.fromkeys(l for liste in listes.values() for l in liste):
        print(ligne)
        try:
            connues[ligne] = met_a_jour(ligne, aujourdhui)
        except Exception as e:
            c = deja_connue(ligne)
            if not c:
                # Adresse mal tapée : on l'ignore sans bloquer les autres chaînes.
                print(f"::warning::Chaîne ignorée, vérifie son adresse : {ligne} ({e})")
                continue
            print(f"  YouTube ne répond pas ({e}) : je garde les vidéos déjà connues.")
            connues[ligne] = c
    if not connues:
        sys.exit("Aucune chaîne lisible : la version précédente reste en ligne.")
    vues = {c["id"] for c in connues.values()}
    for f in DONNEES.glob("UC*.json"):
        if f.stem not in vues:
            f.unlink()
    shutil.rmtree(racine, ignore_errors=True)
    racine.mkdir(parents=True)
    (racine / ".nojekyll").touch()
    shutil.copytree(ICI / "fonds", racine / "fonds")  # images d'arrière-plan des plateformes
    for nom, dossier in LISTES.items():
        print(nom)
        chaines = {connues[l]["id"]: connues[l] for l in listes[nom] if l in connues}
        construit(racine / dossier, list(chaines.values()), filtre(), f".{dossier}" if dossier else "")
    print("Terminé.")


if __name__ == "__main__":
    main()
