"""Dépannage : lignes « symptôme → cause possible → vérification ou solution » lues dans les manuels.

Deux formes de tableaux de dépannage sont reconnues, sans rien écrire à la main pour un manuel donné :
1. Tableau Markdown extrait du PDF dont l'en-tête contient une colonne symptôme et une colonne cause
   (ex. « Symptom | Possible Causes | Possible Solutions »).
2. Tableau scanné en image, en matrice symptômes × causes (croix « X ») suivie d'un tableau
   « cause → action corrective » : lu par l'OCR avec la position de chaque mot (colonnes, lignes, croix).

Chaque symptôme devient un nœud « depannage » de la base (recherche hybride comme le reste), avec ses lignes
structurées, sa traduction française (faite une fois, à l'indexation, par le modèle local opus-mt-en-fr avec
le glossaire, rag/traduction.py ; une ligne traduite qui change un nombre est remplacée par l'original) et la consigne de sécurité la plus proche
du manuel (avertissement qui demande de couper l'alimentation, sur la même page ou avant).
"""
import hashlib
import json
import os
import re
from pathlib import Path

from llama_index.core.schema import MetadataMode, NodeRelationship, RelatedNodeInfo, TextNode
from sqlalchemy import text

from rag import config, modeles
from rag.documents import CLES_HORS_EMBEDDING, metadonnees, sans_contexte
from rag.traduction import FICHIER_CACHE, FICHIER_RELUES, MODELE, traduire

FICHIER_BOITES = config.CACHE / "ocr_boites.json"          # texte des manuels : non versionné
TYPE = "depannage"


# ---------- 1. Tableaux Markdown ----------
def _cellules(ligne):
    return [c.strip() for c in ligne.strip().strip("|").split("|")]


def _propre(cellule):
    return re.sub(r"\s+", " ", cellule.replace("<br>", " ")).strip()


def lignes_markdown(texte):
    """Lignes (symptôme, cause, solution) d'un tableau Markdown de dépannage, ou [] si ce n'en est pas un."""
    lignes = [l for l in texte.splitlines() if l.strip().startswith("|")]
    if len(lignes) < 3:
        return []
    entete = [c.lower() for c in _cellules(lignes[0])]
    col = {nom: next((i for i, c in enumerate(entete) if re.search(motif, c)), None)
           for nom, motif in (("symptome", r"symptom|problem|trouble"), ("cause", r"cause"),
                              ("solution", r"solution|remed|action|correct"))}
    if col["symptome"] is None or col["cause"] is None:
        return []
    resultat, symptome = [], ""
    for ligne in lignes[1:]:
        cellules = _cellules(ligne)
        if all(set(c) <= set("-: ") for c in cellules):           # ligne de séparation |---|
            continue
        valeur = lambda nom: _propre(cellules[col[nom]]) if col[nom] is not None and col[nom] < len(cellules) else ""
        symptome = valeur("symptome") or symptome                    # cellule fusionnée : symptôme précédent
        if symptome and (valeur("cause") or valeur("solution")):
            resultat.append({"symptome": symptome, "cause": valeur("cause"), "solution": valeur("solution")})
    return resultat


# ---------- 2. Matrice scannée (OCR avec positions) ----------
def _empreinte(chemin):
    return hashlib.sha256(Path(chemin).read_bytes()).hexdigest()[:16]


def boites_ocr(chemin, cache):
    """[(x, y, largeur, hauteur, texte)] lus par l'OCR, repris du cache si l'image n'a pas changé."""
    cle = f"{Path(chemin).name}#{_empreinte(chemin)}"
    if cle not in cache:
        resultat, _ = modeles.ocr()(str(chemin))
        cache[cle] = [[min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b) - min(p[0] for p in b),
                       max(p[1] for p in b) - min(p[1] for p in b), t.strip()] for b, t, _ in (resultat or [])]
        temporaire = FICHIER_BOITES.with_suffix(".json.tmp")
        temporaire.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
        os.replace(temporaire, FICHIER_BOITES)
    return cache[cle]


def _centre(b):
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def _colonnes(boites):
    """Colonnes de la matrice : lettres A, B, C… de l'en-tête, avec leur groupe (I, II, III).
    Un groupe recommence quand la lettre revient à A ; une lettre manquée par l'OCR (écart double entre deux
    colonnes voisines) est rétablie à sa place."""
    lettres = [b for b in boites if re.fullmatch(r"[A-I]", b[4])]
    if len(lettres) < 4:
        return []
    meme_ligne = lambda a, b: abs(_centre(a)[1] - _centre(b)[1]) < max(a[3], 10) / 2
    repere = max(lettres, key=lambda a: sum(meme_ligne(a, b) for b in lettres))   # ligne qui a le plus de lettres
    lettres = sorted((b for b in lettres if meme_ligne(repere, b)), key=lambda b: b[0])
    ligne_y = _centre(repere)[1] / 10
    ecarts = sorted(_centre(b)[0] - _centre(a)[0] for a, b in zip(lettres, lettres[1:]))
    pas = ecarts[len(ecarts) // 2]
    colonnes, groupe = [], 1
    for i, b in enumerate(lettres):
        if i and b[4] == "A":
            precedente = colonnes[-1]
            if _centre(b)[0] - precedente[2] > 1.6 * pas:           # lettre manquante en fin de groupe
                colonnes.append((precedente[0], chr(ord(precedente[1]) + 1), precedente[2] + pas))
            groupe += 1
        colonnes.append((groupe, b[4], _centre(b)[0]))
    return colonnes, ligne_y * 10, pas


def vocabulaire(textes_pdf, textes_ocr=()):
    """Mots du manuel lui-même, pour recoller les espaces perdus par l'OCR : tous les mots de la couche texte du
    PDF (espacés correctement), plus les mots lus par l'OCR qui ne sont pas eux-mêmes des mots collés (c'est-à-dire
    qu'on ne peut pas découper en mots de la couche texte)."""
    mots = {m for t in textes_pdf for m in re.findall(r"\b[a-z]{2,14}\b", t.lower())} | {"a"}
    for t in textes_ocr:
        for m in re.findall(r"\b[a-z]{3,14}\b", t.lower()):
            if m not in mots and _decoupe(m, {x for x in mots if len(x) >= 3}) is None:
                mots.add(m)
    return mots


def _decoupe(bas, mots):
    """Découpage de « bas » en un minimum de mots connus (programmation dynamique), ou None."""
    meilleur, avant = [0] + [None] * len(bas), [0] * (len(bas) + 1)
    for i in range(1, len(bas) + 1):
        for j in range(max(0, i - 14), i):
            if meilleur[j] is not None and bas[j:i] in mots and (meilleur[i] is None or meilleur[j] + 1 < meilleur[i]):
                meilleur[i], avant[i] = meilleur[j] + 1, j
    if meilleur[-1] is None or meilleur[-1] < 2:
        return None
    coupes, i = [], len(bas)
    while i:
        coupes.append((avant[i], i))
        i = avant[i]
    return list(reversed(coupes))


def decoller(texte, mots):
    """« Pumpruns，butnowaterdelivered » → « Pump runs, but no water delivered » : un mot d'au moins 8 lettres
    inconnu du manuel est découpé en mots connus s'il le peut."""
    def couper(mot):
        if len(mot) < 8 or mot.lower() in mots:
            return mot
        coupes = _decoupe(mot.lower(), mots)
        return " ".join(mot[a:b] for a, b in coupes) if coupes else mot
    texte = texte.replace("，", ",").replace("；", ";")
    texte = re.sub(r"([,.;])(?=[A-Za-z])", r"\1 ", texte)
    return re.sub(r"[A-Za-z]+", lambda m: couper(m.group(0)), texte)


def lignes_matrice(boites_matrice, boites_causes, mots=frozenset()):
    """Symptômes de la matrice et, pour chacun, les causes cochées avec leur action corrective."""
    detection = _colonnes(boites_matrice)
    if not detection:
        return []
    colonnes, y_entete, pas = detection
    x_min = min(c[2] for c in colonnes) - pas / 2
    croix = [b for b in boites_matrice if b[4].upper() == "X" and _centre(b)[1] > y_entete]
    fin = min([b[1] for b in boites_matrice if b[4].upper() == "CAUSE"] or [float("inf")])  # tableau des causes
    libelles = [b for b in boites_matrice if _centre(b)[0] < x_min and y_entete + 5 < _centre(b)[1] < fin
                and len(b[4]) > 3 and b[4].upper() != "SYMPTOM"]
    croix = [x for x in croix if _centre(x)[1] < fin]
    causes = _causes(boites_causes, mots)
    resultat = []
    for libelle in libelles:
        y = _centre(libelle)[1]
        cochees = [min(colonnes, key=lambda c: abs(c[2] - _centre(x)[0])) for x in croix
                   if abs(_centre(x)[1] - y) < max(libelle[3], 12) * 0.7]
        symptome = decoller(libelle[4], mots)
        for groupe, lettre, _ in sorted(set(cochees), key=lambda c: (c[0], c[1])):
            if (groupe, lettre) in causes:
                cause, action = causes[(groupe, lettre)]
                resultat.append({"symptome": symptome, "cause": cause, "solution": action,
                                 "groupe": f"{causes.get(('titre', groupe), '')} {lettre}".strip()})
    return resultat


def _causes(boites, mots=frozenset()):
    """Tableau « CAUSE | CORRECTIVE ACTION » : {(groupe, lettre): (cause, action)} et les titres de groupe."""
    entete = next((b for b in boites if re.search(r"CORRECTIVE", b[4].upper().replace(" ", ""))), None)
    if not entete:
        return {}
    # séparation des deux colonnes : le plus grand écart entre les bords gauches des textes du tableau
    corps = [b for b in boites if b[1] > entete[1] + entete[3]]
    bords = sorted({round(b[0]) for b in corps if b[0] < entete[0] + entete[2]})
    ecart = max(zip(bords, bords[1:]), key=lambda e: e[1] - e[0], default=(0, entete[0]))
    x_action = (ecart[0] + ecart[1]) / 2
    gauche = sorted((b for b in boites if b[0] < x_action and _centre(b)[1] > entete[1] + entete[3]),
                    key=lambda b: b[1])
    droite = sorted((b for b in boites if b[0] >= x_action and _centre(b)[1] > entete[1] + entete[3]),
                    key=lambda b: b[1])
    entrees, groupe = [], 0
    for b in gauche:
        if re.match(r"^(I{1,3}|1|Il|II)\s*\.\s*[A-Z]{4,}", b[4].replace(" ", "")):      # titre : I. ELECTRICAL…
            groupe += 1
            entrees.append({"titre": groupe, "nom": re.sub(r"^[I1l]+\s*\.\s*", "", b[4]).title(), "y": b[1]})
        elif re.match(r"^[A-I1]\s*\.\s*\S", b[4]) and groupe:
            lettre = "I" if b[4][0] == "1" else b[4][0]
            entrees.append({"groupe": groupe, "lettre": lettre, "cause": [re.sub(r"^\S\s*\.\s*", "", b[4])],
                            "y": b[1]})
        elif entrees and "cause" in entrees[-1]:
            entrees[-1]["cause"].append(b[4])                         # suite de la cause sur la ligne suivante
    resultat = {}
    for i, e in enumerate(entrees):
        if "titre" in e:
            resultat[("titre", e["titre"])] = e["nom"]
            continue
        fin = entrees[i + 1]["y"] if i + 1 < len(entrees) else float("inf")
        action = " ".join(b[4] for b in droite if e["y"] - 8 <= b[1] < fin - 8)
        resultat[(e["groupe"], e["lettre"])] = (decoller(_espaces(" ".join(e["cause"])), mots),
                                                 decoller(_espaces(action), mots))
    return resultat


def _espaces(texte):
    """Espaces perdus par l'OCR entre deux mots collés (« Locateandremove » reste tel quel s'il est ambigu)."""
    texte = re.sub(r"\.(?=[A-Z])", ". ", texte)
    texte = re.sub(r",(?=\S)", ", ", texte)
    return re.sub(r"\s+", " ", texte).strip()


# ---------- 3. Consigne de sécurité ----------
MOTIF_SECURITE = re.compile(r"(WARNING:?|DANGER:?|Hazardous voltage\.)\s*((?:[^.]{0,120}\.\s*){0,2}?"
                            r"[^.]*\bdisconnect(?:ed|ing)?\b[^.]*\.(?:[^.]{0,160}\.)?)", re.IGNORECASE)


def consigne_securite(passages, page):
    """Avertissement du manuel qui demande de couper l'alimentation, le plus proche avant la page (ou sur elle)."""
    candidats = [(p, re.sub(r"\s+", " ", f"{m.group(1)} {m.group(2)}").strip())
                 for p, texte in passages if p <= page for m in MOTIF_SECURITE.finditer(texte)]
    if not candidats:
        return None
    p, phrase = max(candidats, key=lambda c: c[0])
    return {"texte": phrase, "page": p}


# ---------- 4. Traduction (une fois, à l'indexation) ----------
def _nombres(texte):
    return sorted(re.findall(r"\d+(?:[.,/]\d+)?", texte))


# ---------- 5. Construction et indexation ----------
def construire(source):
    """Symptômes de dépannage d'un manuel déjà indexé : [{symptome, page, legende, lignes, securite}]."""
    from rag.indexation import _moteur
    with _moteur().connect() as connexion:
        lignes = connexion.execute(text(
            f"SELECT text, metadata_ FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'source' = :s "
            f"AND metadata_->>'type' IN ('texte', 'tableau', 'image') AND coalesce(metadata_->>'ocr', '') = ''"),
            {"s": source}).all()
    lignes = [(sans_contexte(t), m) for t, m in lignes]               # texte du manuel, sans la ligne de contexte
    passages = [(m["page"], t) for t, m in lignes if m["type"] == "texte"]
    trouves = []
    mots_pdf = vocabulaire([t for _, t in passages])
    for t, m in lignes:
        if m["type"] == "tableau":
            for l in lignes_markdown(t):           # mots collés à l'extraction (« Excessivegrease »)
                l = {k: decoller(v, mots_pdf) if k in ("symptome", "cause", "solution") else v for k, v in l.items()}
                trouves.append({**l, "page": m["page"], "legende": t.splitlines()[0].strip()})
    images = {}
    for t, m in lignes:
        if m["type"] == "image" and m.get("chemin_image"):
            images.setdefault(m["page"], {})[m["chemin_image"]] = m.get("legende", "")
    if images:
        cache = json.loads(FICHIER_BOITES.read_text(encoding="utf-8")) if FICHIER_BOITES.exists() else {}
        for page, chemins in sorted(images.items()):
            boites = {c: boites_ocr(c, cache) for c in chemins if Path(c).exists()}
            matrices = [b for b in boites.values() if any(x[4].upper() == "SYMPTOM" for x in b)]
            tableaux_causes = [b for b in boites.values() if any("CORRECTIVE" in x[4].upper().replace(" ", "")
                                                                for x in b)]
            mots = vocabulaire([t for _, t in passages], [x[4] for b in boites.values() for x in b])
            for matrice in matrices:
                for causes in tableaux_causes:
                    for l in lignes_matrice(matrice, causes, mots):
                        trouves.append({**l, "page": page, "legende": next(iter(chemins.values()))})
    symptomes = {}
    for l in trouves:
        cle = (l["page"], l["symptome"])
        entree = symptomes.setdefault(cle, {"source": source, "page": l["page"], "symptome": l["symptome"],
                                            "legende": l["legende"], "lignes": []})
        precedente = entree["lignes"][-1] if entree["lignes"] else None
        if precedente and precedente["cause"] == l["cause"]:            # même cause sur deux lignes
            precedente["solution"] = f"{precedente['solution']} {l['solution']}".strip()
        elif {"cause": l["cause"], "solution": l["solution"]} not in [
                {"cause": x["cause"], "solution": x["solution"]} for x in entree["lignes"]]:
            entree["lignes"].append({k: l[k] for k in ("cause", "solution", "groupe") if k in l})
    resultat = list(symptomes.values())
    for e in resultat:
        e["securite"] = consigne_securite(passages, e["page"])
    return resultat


def indexer_depannage(source, progression=print):
    """Remplace les nœuds « depannage » d'un manuel (à lancer après l'indexation du manuel)."""
    from rag.indexation import _moteur, creer_index_plein_texte, store
    symptomes = construire(source)
    phrases = [x for e in symptomes for x in [e["symptome"]] + ([e["securite"]["texte"]] if e["securite"] else [])
               + [v for l in e["lignes"] for v in (l["cause"], l["solution"])]]
    modeles.decharger_ollama()
    traductions = traduire(phrases, progression) if symptomes else {}
    fr = lambda x: x if x not in traductions or traductions[x].get("rejetee") else traductions[x]["fr"]
    noeuds = []
    for e in symptomes:
        e["symptome_fr"] = fr(e["symptome"])
        for l in e["lignes"]:
            l["cause_fr"], l["solution_fr"] = fr(l["cause"]), fr(l["solution"]) if l["solution"] else ""
        if e["securite"]:
            e["securite"]["texte_fr"] = fr(e["securite"]["texte"])
        texte = (f"Troubleshooting – symptom: {e['symptome']} ({e['symptome_fr']})\n"
                 + "\n".join(f"Possible cause: {l['cause']} – Check / solution: {l['solution']}" for l in e["lignes"]))
        meta = {"type": TYPE, "source": source, "page": e["page"], "legende": e["legende"],
                "symptome": e["symptome"], "depannage": json.dumps(e, ensure_ascii=False)}
        noeud = TextNode(text=texte, metadata=metadonnees(source, meta, texte))     # document, droits, element_id
        noeud.relationships[NodeRelationship.SOURCE] = RelatedNodeInfo(node_id=noeud.metadata["document_id"])
        noeud.excluded_embed_metadata_keys = ["legende", "depannage", "symptome", *CLES_HORS_EMBEDDING]
        noeud.excluded_llm_metadata_keys = ["depannage", *CLES_HORS_EMBEDDING]
        noeuds.append(noeud)
    vecteurs = modeles.embeddings_texte().get_text_embedding_batch(
        [n.get_content(metadata_mode=MetadataMode.EMBED) for n in noeuds]) if noeuds else []
    for n, v in zip(noeuds, vecteurs):
        n.embedding = v
    with _moteur().begin() as connexion:
        connexion.execute(text(f"DELETE FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'source' = :s "
                               f"AND metadata_->>'type' = :t"), {"s": source, "t": TYPE})
    if noeuds:
        store(config.TABLE_CHUNKS, config.EMBED_DIM).add(noeuds)
        creer_index_plein_texte()
    progression(f"{source} : {len(noeuds)} symptômes de dépannage indexés "
                f"({sum(len(e['lignes']) for e in symptomes)} lignes)")
    return symptomes


def ecrire_relecture(fichier):
    """docs/traductions_a_verifier.md : toutes les traductions de dépannage et de sécurité, avec l'original."""
    from rag.indexation import _moteur
    from rag.documents import libelle
    with _moteur().connect() as connexion:
        entrees = [json.loads(d) for (d,) in connexion.execute(text(
            f"SELECT metadata_->>'depannage' FROM data_{config.TABLE_CHUNKS} WHERE metadata_->>'type' = :t "
            f"ORDER BY metadata_->>'source', (metadata_->>'page')::int, id"), {"t": TYPE})]
    infos = json.loads(FICHIER_CACHE.read_text(encoding="utf-8")) if FICHIER_CACHE.exists() else {}
    relues = json.loads(FICHIER_RELUES.read_text(encoding="utf-8")) if FICHIER_RELUES.exists() else {}
    def note(en):
        if en in relues:
            return ("relue à la main" if relues[en] else "**douteuse, texte du manuel seul affiché**") + \
                   f" ; proposée par le modèle : « {cellule(infos.get(en, {}).get('proposee'))} »"
        info = infos.get(en, {})
        if not info.get("rejetee"):
            return ""
        raison = (f"terme absent ({', '.join(info['termes_manquants'])})" if info.get("termes_manquants")
                  else "nombres différents")
        return f"**rejetée, texte du manuel seul affiché** : {raison} ; proposée : « {cellule(info.get('proposee'))} »"
    cellule = lambda t: (t or "").replace("|", "\\|").replace("\n", " ")
    lignes = ["# Traductions à vérifier : dépannage, consignes de sécurité, voyants et alarmes", "",
              f"Traduction automatique par `{MODELE}` (local), faite une fois à l'indexation et gardée en cache. "
              "Dans l'application, le texte original du manuel est toujours affiché sous la traduction. "
              "Colonne « À vérifier » : traduction rejetée (terme du glossaire absent, ou nombres différents de "
              "l'original) ; l'application n'affiche alors que le texte du manuel. Les autres lignes restent à "
              "relire : le contrôle automatique ne juge pas le sens. Les consignes de sécurité ont été relues à la "
              "main (rag/traductions_relues.json) ; leur traduction relue remplace celle du modèle.", ""]
    vues = set()
    for e in entrees:
        lignes += [f"## {libelle(e['source'])}, p. {e['page']} : {cellule(e['symptome'])}", "",
                   "| Texte du manuel | Traduction | À vérifier |", "|---|---|---|",
                   f"| {cellule(e['symptome'])} | {cellule(e['symptome_fr'])} | {note(e['symptome'])} |"]
        for l in e["lignes"]:
            for en, f in ((l["cause"], l.get("cause_fr")), (l["solution"], l.get("solution_fr"))):
                if en:
                    lignes.append(f"| {cellule(en)} | {cellule(f)} | {note(en)} |")
        s = e.get("securite")
        if s and (e["source"], s["texte"]) not in vues:
            vues.add((e["source"], s["texte"]))
            lignes.append(f"| ⚠ Sécurité p. {s['page']} : {cellule(s['texte'])} | {cellule(s.get('texte_fr'))} "
                          f"| {note(s['texte'])} |")
        lignes.append("")
    texte = "\n".join(lignes)
    ancien = fichier.read_text(encoding="utf-8") if fichier.exists() else ""
    debut, fin = ancien.find("<!-- voyants : début"), ancien.find("<!-- voyants : fin -->")
    if 0 <= debut < fin:                   # voyants et alarmes relus (scripts/traductions_voyants.py) : gardés
        bloc = ancien[debut:fin + len("<!-- voyants : fin -->")]
        tete, _, reste = texte.partition("\n## ")
        texte = f"{tete.rstrip()}\n\n{bloc}\n\n## {reste}"
    fichier.write_text(texte, encoding="utf-8")


if __name__ == "__main__":
    # uv run python -m rag.depannage : (ré)indexe le dépannage de tous les manuels déjà indexés
    import time
    from rag.indexation import manuels_indexes
    debut = time.time()
    for source in manuels_indexes("responsable"):           # administration : tous les documents
        indexer_depannage(source)
    ecrire_relecture(config.RACINE / "docs" / "traductions_a_verifier.md")
    print(f"Dépannage indexé en {time.time() - debut:.1f} s")
