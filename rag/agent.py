"""Réponse aux questions d'un technicien de maintenance, en français, avec la page du manuel.

1. Avant l'agent, le code :
   - traduit la question en anglais (les manuels sont en anglais), avec le glossaire ;
   - demande l'équipement s'il manque et que plusieurs manuels traitent le sujet (« moteur ou pompe ? ») ;
   - refuse une question hors sujet sans appeler le modèle (pertinence : similarité et termes importants
     présents dans les extraits).
2. Agent LangChain (create_agent, mémoire par conversation) : le modèle choisit un des 4 outils, un seul appel :
   - chercher_panne (return_direct) : lignes des tableaux de dépannage (rag/depannage.py), traduites à
     l'indexation par opus-mt-en-fr, texte du manuel affiché dessous, consigne de sécurité du manuel ;
   - chercher_figure (return_direct) : « Voici <titre court> [manuel, p. N] » ou les figures candidates si le
     choix est incertain (rag/figures.py) ;
   - chercher_valeur, chercher_procedure : extraits (recherche hybride, plusieurs formulations), puis le
     modèle rédige.
3. Secours : le routage par le code (type de demande reconnu par mots-clés) sert si le modèle n'appelle aucun
   outil, choisit un outil incohérent avec la demande ou si l'outil ne trouve rien. Le champ « choix » de la
   réponse dit qui a servi.
4. Contrôles du code sur toute rédaction : phrases répétées retirées ; citation absente des extraits retirée ;
   « Je ne trouve pas… » est la réponse entière ou n'apparaît pas ; si une valeur chiffrée n'est pas dans les
   extraits (garde-fou), l'extrait du manuel qui correspond au manuel, à l'équipement et à la grandeur demandés
   est affiché à la place.
Les durées du choix de l'outil, de la recherche et de la rédaction sont mesurées séparément.
"""
import json
import re
import time
from collections import Counter
from functools import lru_cache

import numpy as np
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware, before_model
from langchain.messages import HumanMessage, RemoveMessage, ToolMessage
from langchain.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from sqlalchemy import text

from rag import config, modeles
from rag.garde_fou import verifier
from rag.glossaire import consigne_traduction, enrichir, termes_anglais
from rag.recherche import (citation, citations, figures_par_photo, figures_par_texte, manuels_avec_termes,
                           mots_du_corpus, nom_manuel, rechercher, similarite_max)

PHRASE_VIDE = "Je ne trouve pas cette information dans les manuels."

# Aucune conversion d'unité : un petit modèle ajoute des conversions fausses (« 2,0 quarts (7,6 litres) »).
SANS_CONVERSION = ("N'écris aucune conversion d'unité, même entre parenthèses : pas de mètres pour des pieds, "
                   "pas de litres pour des quarts ou des gallons, pas de millimètres pour des pouces, pas de °C "
                   "pour des °F. N'écris aucun nombre qui n'est pas dans les extraits.")

CONSIGNE = (
    "Tu es MaintiDoc, un assistant documentaire pour les techniciens de maintenance. Réponds en français, "
    "brièvement et précisément, uniquement à partir des extraits fournis. Chaque extrait commence par son "
    "origine [manuel, p. N] : cite chaque information exactement sous cette forme, par exemple [MN403, p. 9]. "
    "Le N de « p. N » est le numéro de page de l'extrait, pas un numéro de figure ou de tableau. "
    "Recopie chaque valeur avec l'unité de l'extrait. " + SANS_CONVERSION + " "
    "Si les extraits ne contiennent pas l'information, réponds seulement : « " + PHRASE_VIDE + " »"
)
CONSIGNE_PROCEDURE = " Présente la procédure en étapes numérotées, dans l'ordre du manuel."

MOTS_VISUELS = r"sch[ée]ma|figure|diagramme|\bimage|montre|photo|illustration|\bvue\b|dessin|plan de"
MOTS_PANNE = (r"chauff|ne (?:d[ée]marre|marche|fonctionne|tourne|d[ée]bite|donne|s'arr[êe]te)|tourne mais|"
              r"pas d'eau|pas assez|vibr|bruit|grogne|siffle|ronfle|fuit|fuite|panne|bloqu|s'arr[êe]te|"
              r"d[ée]faut|anomal|sympt[ôo]me|probl[èe]me|que faire|d[ée]pann|disjonct|saute")
MOTS_PROCEDURE = r"\bcomment\b|proc[ée]dure|[ée]tapes|install|remplacer|monter|d[ée]monter|r[ée]gler|aligner"
# L'équipement est connu si la question nomme un type d'équipement, un manuel ou une référence (taille de
# carcasse, modèle) ; sinon, une réponse présente dans plusieurs manuels peut dépendre de l'équipement.
MOTS_EQUIPEMENT = (r"\b(?:moteurs?|pompes?|motors?|pumps?|machine|transformer|groupe)\b|\b[A-Za-z]{1,3}\d{2,}\b|"
                   r"\b\d{3}(?:-\d{3})?[A-Z]{0,2}\b")


def type_demande(question):
    q = question.lower()
    if re.search(MOTS_VISUELS, q):
        return "figure"
    if re.search(MOTS_PANNE, q):
        return "panne"
    if re.search(MOTS_PROCEDURE, q):
        return "procédure"
    return "valeur"


# ---------- Extraits donnés au modèle ----------
MOTS_VIDES = set("what which when where does have with from that this many much should must into about "
                 "quelle quel quels quelles comment combien faut pour dans avec sont est".split())


def mots_requete(*requetes):
    """Mots significatifs (4 lettres ou plus) des formulations de la question, pour choisir la fenêtre d'extrait."""
    mots = {m for r in requetes if r for m in re.findall(r"[a-z0-9][a-z0-9-]{3,}", enrichir(r).lower())}
    return mots - MOTS_VIDES


def _fenetre(texte, mots, taille):
    """Extrait d'au plus « taille » caractères : la fenêtre (commençant à une ligne ou à une phrase) qui contient
    le plus de mots de la question, au lieu du début d'un long passage."""
    if len(texte) <= taille:
        return texte
    debuts = [0] + [m.end() for m in re.finditer(r"\n|(?<=[.;:])\s", texte)]
    meilleur = max(debuts, key=lambda d: (sum(m in texte[d:d + taille].lower() for m in mots), -d))
    return ("… " if meilleur else "") + texte[meilleur:meilleur + taille].strip() \
        + (" …" if meilleur + taille < len(texte) else "")


def _contexte(resultats, mots=(), taille_max=900):
    """Extraits étiquetés [manuel, p. N], réduits à la partie utile."""
    return "\n\n".join(f"{citation(r)} ({r['type']}) {_fenetre(r['texte'], mots, taille_max)}" for r in resultats)


def requete_anglaise(question):
    """Les manuels sont en anglais : traduction de la question pour la recherche, avec les termes du glossaire."""
    termes = consigne_traduction(question)
    return modeles.llm().invoke(
        "Traduis cette question en anglais pour une recherche dans une documentation technique. "
        + (f"Utilise ces termes techniques : {termes}. " if termes else "")
        + f"Donne uniquement la traduction.\nQuestion : {question}").content.strip()


# ---------- Contrôles du code sur une rédaction ----------
CITATION = re.compile(r"\[\s*([^\[\],]+?)\s*,\s*p\.\s*(\d+)\s*\]")


def _citations_valides(reponse, sources):
    """Retire toute citation [manuel, p. N] qui ne correspond à aucun extrait fourni ; renvoie aussi le nombre
    de citations gardées. Un nom long (« MN414_0224 ») est ramené au nom court."""
    permises = {(nom_manuel(s.get("source")).lower(), int(s.get("page") or 0)) for s in sources}
    gardees = 0

    def remplacer(m):
        nonlocal gardees
        nom = nom_manuel(m.group(1).strip() + ".pdf").lower()
        if (nom, int(m.group(2))) in permises:
            gardees += 1
            return f"[{nom_manuel(m.group(1).strip() + '.pdf')}, p. {m.group(2)}]"
        return ""
    texte = CITATION.sub(remplacer, reponse)
    return re.sub(r"[ \t]+([.,;:])", r"\1", re.sub(r"[ \t]{2,}", " ", texte)).strip(), gardees


def _coherence(reponse):
    """« Je ne trouve pas… » est la réponse entière ou n'apparaît pas."""
    if not re.search(r"ne trouve pas", reponse, flags=re.IGNORECASE):
        return reponse
    reste = [p for p in re.split(r"(?<=[.!?])\s+|\n", reponse)
             if p.strip() and not re.search(r"ne trouve pas|aucune information|n'est pas (?:précisément )?"
                                            r"(?:donnée|indiquée|mentionnée)", p, flags=re.IGNORECASE)]
    return "\n".join(reste).strip() if re.search(r"\d|\[", " ".join(reste)) else PHRASE_VIDE


def _sources_des_valeurs(reponse, sources):
    """Extraits qui contiennent les nombres de la réponse (pour citer une réponse qui n'a pas de citation)."""
    nombres = set(re.findall(r"\d+(?:[.,]\d+)?", reponse))
    return [s for s in sources if nombres & set(re.findall(r"\d+(?:[.,]\d+)?", s["texte"]))]


def sans_repetitions(reponse):
    """Retire les phrases déjà écrites (un petit modèle peut répéter la même phrase jusqu'à la limite)."""
    # bloc de 40 caractères ou plus répété à la suite (boucle du modèle) : une seule fois
    reponse = re.sub(r"(.{40,}?)(?:\s*\1)+", r"\1", reponse, flags=re.DOTALL)
    vues, gardees = set(), []
    for ligne in reponse.split("\n"):
        if ligne.lstrip().startswith("|"):            # ligne de tableau : gardée telle quelle
            gardees.append(ligne)
            continue
        phrases = []
        for phrase in re.split(r"(?<=[.!?])\s+", ligne):
            cle = re.sub(r"\W+", " ", phrase.lower()).strip()
            if len(cle) >= 25 and cle in vues:        # phrase complète déjà écrite (pas « In. », « 1. »)
                continue
            vues.add(cle)
            phrases.append(phrase)
        if " ".join(phrases).strip() or not ligne.strip():
            gardees.append(" ".join(phrases))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(gardees)).strip()


# Grandeur demandée → unités canoniques du garde-fou (rag/garde_fou.py)
GRANDEURS = [
    (r"profondeur|hauteur|distance|d[ée]gagement|longueur|altitude|\bjeu\b|[ée]cart|diam[èe]tre", {"ft", "in", "mm", "cm", "m", "mils"}),
    (r"quantit[ée]|volume|combien de (?:graisse|huile)", {"cu_in", "gal", "quart", "litre", "ml"}),
    (r"temp[ée]rature|chauff", {"°C", "°F"}),
    (r"fr[ée]quence|intervalle|tous les|combien de temps|dur[ée]e|p[ée]riodicit|quand", {"h", "min", "jour", "semaine", "mois", "an"}),
    (r"pression", {"psi", "kPa", "bar"}),
    (r"couple|serrage", {"lb-ft", "N.m"}),
    (r"\btension\b|voltage", {"V"}), (r"intensit[ée]|courant", {"A"}), (r"vitesse", {"tr/min"}),
    (r"isolement|r[ée]sistance", {"MΩ"}),
]


def grandeur(question):
    """Unités de la grandeur demandée par la question (ensemble vide si aucune n'est reconnue)."""
    unites = set()
    for motif, u in GRANDEURS:
        if re.search(motif, question, flags=re.IGNORECASE):
            unites |= u
    return unites


def _termes_equipement(question):
    """Références et mots d'équipement de la question (« 254-286 », « 210TY », « submersible », « pump »)."""
    refs = re.findall(r"\b[A-Za-z]{0,3}\d{2,}(?:-\d{2,})?[A-Za-z]{0,2}\b", question)
    mots = [m for m in termes_anglais(question).split() if m in
            ("motor", "pump", "submersible", "immersible", "submerged", "transformer", "bearing", "shaft")]
    return [r.lower() for r in refs] + mots


def extrait_de_repli(question, reponse, sources, mots, source_nommee=None):
    """Extrait à afficher si la rédaction échoue au contrôle : celui qui correspond au manuel (nommé dans la
    question, sinon cité par la réponse), à l'équipement (références, type) et à la grandeur demandée
    (un nombre avec une unité de cette grandeur)."""
    from rag.garde_fou import valeurs
    unites, equipement = grandeur(question), _termes_equipement(question)
    citees = {(nom_manuel(m.group(1).strip() + ".pdf").lower()) for m in CITATION.finditer(reponse)}

    def score(s):
        texte = s["texte"].lower()
        return (3 * (s.get("source") == source_nommee)
                + 2 * (nom_manuel(s.get("source")).lower() in citees)
                + sum(e in texte for e in equipement)
                + 3 * any(u in unites for _, _, u in valeurs(s["texte"]))
                + 0.2 * sum(m in texte for m in mots))
    return max(sources, key=score)


def _nombres_significatifs(texte):
    """Nombres d'une réponse (hors citations) : décimaux, intervalles ou 2 chiffres et plus."""
    texte = CITATION.sub(" ", texte)
    return {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", texte) if len(n) >= 2}


def corriger_citations(reponse, sources):
    """Une citation dont l'extrait ne contient aucun nombre de la réponse est remplacée par celle de l'extrait
    qui en contient le plus (le modèle recopie le bon tableau mais l'attribue à la page du premier extrait)."""
    nombres = _nombres_significatifs(reponse)
    if not nombres:
        return reponse
    communs = lambda s: len(nombres & {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", s["texte"])})
    meilleur = max(sources, key=communs)
    if not communs(meilleur):
        return reponse

    def remplacer(m):
        cites = [s for s in sources if nom_manuel(s.get("source")).lower() == nom_manuel(m.group(1).strip() + ".pdf").lower()
                 and int(s.get("page") or 0) == int(m.group(2))]
        return m.group(0) if any(communs(s) for s in cites) else citation(meilleur)
    return CITATION.sub(remplacer, reponse)


def controler(reponse, sources, mots, question="", source_nommee=None):
    """Contrôles du code sur la rédaction du modèle. Renvoie (réponse, extrait_direct, valeurs douteuses)."""
    reponse = sans_repetitions(re.sub(r"\]\s*\((?:texte|tableau|image)\)", "]", reponse))
    reponse, gardees = _citations_valides(reponse, sources)
    reponse = corriger_citations(reponse, sources)
    reponse = _coherence(reponse)
    if reponse == PHRASE_VIDE:
        return reponse, False, []
    douteuses = verifier(reponse, sources)
    if douteuses:                     # rédaction non vérifiable : on montre l'extrait du manuel
        meilleur = extrait_de_repli(question, reponse, sources, mots, source_nommee)
        return (f"Extrait du manuel {citation(meilleur)} :\n\n« {_fenetre(meilleur['texte'], mots, 500)} »",
                True, douteuses)
    if not gardees:                   # aucune citation : celle de l'extrait d'où viennent les valeurs
        origine = _sources_des_valeurs(reponse, sources) or sources[:1]
        reponse += " " + " ".join(dict.fromkeys(citation(s) for s in origine[:2]))
    return reponse, False, []


# ---------- Outils ----------
def _reclasser_symptomes(requete_en, resultats):
    """Résultats triés par similarité entre la question anglaise et le symptôme d'origine, mis en phrase
    (« Problem: Noise. What causes it and what to check? ») : un symptôme d'un seul mot est mal représenté
    par son embedding brut, et les symptômes traduits par le modèle 2B ajoutent du bruit."""
    modele = modeles.embeddings_texte()
    unitaire = lambda v: np.array(v) / np.linalg.norm(v)
    q = unitaire(modele.get_query_embedding(requete_en))
    phrases = [f"Problem: {json.loads(r['depannage'])['symptome']}. What causes it and what to check?"
               for r in resultats]
    score = [float(q @ unitaire(v)) for v in modele.get_text_embedding_batch(phrases)]
    return [r for _, r in sorted(zip(score, resultats), key=lambda x: -x[0])]


def _depannage(requete_en, question, source):
    """Lignes de dépannage du symptôme le plus proche (et du même symptôme dans d'autres manuels ou pages)."""
    resultats = rechercher(requete_en, k=40, type_="depannage", source=source, autres=(question,))
    if not resultats:
        return None
    # Le nœud entier (toutes ses causes) est comparé à la question : des symptômes voisins ont des scores
    # presque égaux. Les nœuds de dépannage sont peu nombreux : on les reclasse tous sur le symptôme seul.
    resultats = _reclasser_symptomes(requete_en, resultats)
    normal = lambda s: re.sub(r"[^a-z]", "", s.lower())
    choisis = [r for r in resultats if normal(r["symptome"]) == normal(resultats[0]["symptome"])]
    entrees = [(r, json.loads(r["depannage"])) for r in choisis]
    titre = entrees[0][1].get("symptome_fr") or entrees[0][1]["symptome"]
    lignes, vues = [], set()
    for r, e in entrees:
        for l in e["lignes"]:
            cle = (normal(l["cause"]), normal(l["solution"]))
            if cle in vues:
                continue
            vues.add(cle)
            cause, solution = l.get("cause_fr") or l["cause"], l.get("solution_fr") or l["solution"]
            lignes.append(f"- **{cause}**" + (f" → {solution}" if solution else "") + f" {citation(r)}")
            if l.get("cause_fr"):  # texte exact du manuel sous la traduction
                lignes.append(f"  ↳ manuel : « {l['cause']}" + (f" → {l['solution']}" if l["solution"] else "") + " »")
    texte = (f"**Problème : {titre}** {' '.join(dict.fromkeys(citation(r) for r, _ in entrees))}\n\n"
             "Causes possibles et vérifications ou solutions indiquées par le manuel :\n" + "\n".join(lignes))
    securite = next((e["securite"] for _, e in entrees if e.get("securite")), None)
    if securite:
        src = {"source": entrees[0][0]["source"], "page": securite["page"]}
        texte += f"\n\n⚠ **Consigne de sécurité** {citation(src)} : {securite.get('texte_fr') or securite['texte']}"
        if securite.get("texte_fr"):
            texte += f"\n  ↳ manuel : « {securite['texte']} »"
    return texte, [r for r, _ in entrees]


def _figure(requete_en, question, source):
    """(texte, figures, sources, incertain) : « Voici <titre court> [manuel, p. N] », ou les 2-3 figures
    candidates si le choix est incertain (rag/figures.py : légende, titre de section, manuel et équipement)."""
    from rag.figures import choisir, titre_court
    rangs = {}
    for r in rechercher(requete_en, k=20, type_="image", source=source, autres=(question,)):
        if r.get("chemin_image") and r["chemin_image"] not in rangs:
            rangs[r["chemin_image"]] = len(rangs) + 1
    figures, incertain = choisir(requete_en, question, source, rangs)
    if not figures:
        figures = figures_par_texte(requete_en, k=3, source=source)
        incertain = False
    if not figures:
        return None
    for f in figures:
        f["titre_court"] = f.get("titre_court") or titre_court(f.get("legende", ""))
        f.setdefault("type", "image")
        f.setdefault("texte", f"{f.get('legende', '')}\n{f.get('description', '')}")
    if incertain:
        texte = ("Plusieurs figures peuvent correspondre ; laquelle cherchez-vous ?\n"
                 + "\n".join(f"- {f['titre_court']} {citation(f)}" for f in figures))
    else:
        texte = f"Voici {figures[0]['titre_court']} {citation(figures[0])}."
    return texte, figures[:4], figures[:4], incertain


def manuel_nomme(question):
    """Manuel indexé dont la question donne la référence (par ex. « MN403 »), sinon None. Seules les
    références avec un chiffre comptent : un nom court comme « Attention » est aussi un mot courant."""
    from rag.indexation import manuels_indexes
    for source in manuels_indexes():
        court = nom_manuel(source)
        if re.search(r"\d", court) and re.search(rf"\b{re.escape(court)}\b", question, flags=re.IGNORECASE):
            return source
    return None


def _ambigu(question, source):
    """Manuels concernés si la réponse peut dépendre de l'équipement et qu'il n'est pas précisé, sinon []."""
    if source or re.search(MOTS_EQUIPEMENT, question, flags=re.IGNORECASE):
        return []
    termes = set(termes_anglais(question).split()) | mots_du_corpus(question)
    manuels = manuels_avec_termes(termes) if len(termes) >= 2 else []
    return manuels if len(manuels) >= 2 else []


def _rediger(question, sources, mots, consigne_type=""):
    prompt = (f"{CONSIGNE}{consigne_type}\n\nExtraits :\n{_contexte(sources, mots)}\n\nQuestion : {question}")
    return modeles.llm().invoke(prompt).content


# ---------- Pertinence : refuser une question hors sujet sans appeler le modèle ----------
SEUIL_SIMILARITE = 0.60       # similarité cosinus minimale entre la question et un extrait des manuels
SEUIL_COUVERTURE = 0.5        # part minimale des termes importants de la question présents dans les extraits
MOTS_GENERAUX = {"use", "need", "show", "tell", "recommend", "possibl", "check", "make", "way", "best", "help",
                 "requir", "good", "correct", "proper", "right", "differ", "mean", "work", "happen", "explain"}


@lru_cache
def vocabulaire_des_manuels():
    """Racines anglaises de tous les textes indexés (texte, tableaux, OCR, dépannage)."""
    from rag.indexation import _moteur
    with _moteur().connect() as connexion:
        return frozenset(m for (m,) in connexion.execute(text(
            f"SELECT word FROM ts_stat('SELECT to_tsvector(''english'', text) FROM data_{config.TABLE_CHUNKS}')")))


def terme_dans_les_manuels(racine):
    """La racine existe-t-elle dans les manuels (« overh » vient de « Overheating » ; « car » n'y est pas) ?"""
    return racine in vocabulaire_des_manuels()


def pertinence(requete_en, question, source=None):
    """(pertinente, détail) : la question porte-t-elle sur les manuels ? Deux conditions :
    - similarité : au moins un extrait proche (cosinus nomic ≥ SEUIL_SIMILARITE) ;
    - termes : au moins la moitié des termes importants de la question (racines anglaises de la traduction et
      du glossaire, sans les mots généraux) se trouvent dans les 5 premiers extraits de la recherche hybride ;
      à exactement la moitié, aucun terme absent ne doit être inconnu de tous les manuels."""
    from rag.figures import MOTS_GENERIQUES, lexemes
    similarite = similarite_max((requete_en, question), source)
    # termes de la traduction et termes du glossaire trouvés dans la question française (une traduction
    # approximative, « immergable », ne doit pas faire refuser une question du domaine)
    termes = (lexemes(requete_en) | lexemes(termes_anglais(question))) - MOTS_GENERAUX - MOTS_GENERIQUES
    extraits = rechercher(requete_en, k=5, source=source, autres=(question,))
    presents = termes & lexemes(" ".join(r["texte"] for r in extraits)[:20000])
    couverture = len(presents) / len(termes) if termes else 1.0
    inconnus = [t for t in termes - presents if not terme_dans_les_manuels(t)]
    detail = {"similarite": round(similarite, 3), "couverture": round(couverture, 2),
              "termes_absents": sorted(termes - presents), "termes_inconnus": inconnus}
    # couverture limite et terme absent de tous les manuels (« lawnmower », « car ») : hors sujet
    limite = couverture <= SEUIL_COUVERTURE and inconnus
    return similarite >= SEUIL_SIMILARITE and couverture >= SEUIL_COUVERTURE and not limite, detail


# ---------- RAG classique (pour comparer) ----------
def repondre_rag(question, k=5, prioritaires=None, source=None):
    """Recherche puis rédaction, sans agent (avec les mêmes contrôles)."""
    debut = time.time()
    requete = requete_anglaise(question)
    prioritaires = prioritaires or []
    resultats = prioritaires + rechercher(requete, k=k - len(prioritaires), source=source, autres=(question,))
    duree_recherche = time.time() - debut
    mots = mots_requete(requete, question)
    reponse, direct, douteuses = controler(_rediger(question, resultats, mots), resultats, mots, question, source)
    return {"reponse": reponse, "sources": resultats, "citations": citations(resultats),
            "figures": [r for r in resultats if r.get("chemin_image")][:3], "type": "rag classique",
            "extrait_direct": direct, "valeurs_non_verifiees": douteuses, "avertissement": "", "choix": "rag classique",
            "duree_recherche": round(duree_recherche, 1), "duree_redaction": round(time.time() - debut - duree_recherche, 1),
            "duree": round(time.time() - debut, 1)}


# ---------- Agent LangChain ----------
CONSIGNE_AGENT = (
    "Tu es MaintiDoc, l'assistant des techniciens de maintenance. Appelle toujours exactement un outil : "
    "chercher_panne pour une panne ou un symptôme, chercher_figure pour voir une figure ou un schéma, "
    "chercher_procedure pour une façon de faire, chercher_valeur pour une valeur ou un produit.")
TYPE_OUTIL = {"chercher_panne": "panne", "chercher_figure": "figure", "chercher_valeur": "valeur",
              "chercher_procedure": "procédure"}


class ChoixIncoherent(Exception):
    """L'outil choisi par le modèle contredit le type de demande reconnu par le code."""


def _categorie(type_):
    return type_ if type_ in ("panne", "figure") else "texte"


@before_model
def _oublier_anciens_outils(state, runtime):
    """Mémoire de conversation sans les anciens appels d'outils (contexte de 4 096 tokens) : on garde les
    questions et réponses précédentes, pas leurs extraits."""
    messages = state["messages"]
    dernier = max((i for i, m in enumerate(messages) if isinstance(m, HumanMessage)), default=0)
    anciens = [m for m in messages[:dernier] if isinstance(m, ToolMessage) or getattr(m, "tool_calls", None)]
    garder = [m for m in messages[:dernier] if m not in anciens][-4:]
    retires = [m for m in messages[:dernier] if m not in garder]
    return {"messages": [RemoveMessage(id=m.id) for m in retires]} if retires else None


class AgentMaintiDoc:
    """Agent LangChain (create_agent) avec mémoire par conversation et 4 outils. Le modèle choisit l'outil
    (un seul appel d'outil par question) ; chercher_panne et chercher_figure renvoient directement la réponse
    construite par le code (return_direct). Le routage par le code sert de secours si le modèle n'appelle
    aucun outil, choisit un outil incohérent avec la demande ou si l'outil ne trouve rien. Avant l'agent, le
    code refuse les questions hors sujet (pertinence) et demande l'équipement s'il manque (ambiguïté)."""

    def __init__(self):
        self.en_attente = {}                 # conversation → question qui attend la précision de l'équipement
        self.utilisations = Counter()        # combien de fois l'agent ou le secours a servi
        self.etat = {}                       # question en cours : traduction, mots, résultat de l'outil

        def preparer(nom, argument):
            e = self.etat
            e["outil"], e["argument"], e["debut_outil"] = nom, argument, time.time()
            if _categorie(TYPE_OUTIL[nom]) != _categorie(e["type_code"]):
                raise ChoixIncoherent(nom)
            return e

        def finir(e, reponse, sources, figures=(), direct=False, douteuses=(), incertain=False):
            e.update(reponse=reponse, sources=sources, figures=list(figures), direct=direct,
                     douteuses=list(douteuses), incertain=incertain, fin_outil=time.time())
            return reponse

        def extraits(e, requete, consigne=""):
            sources = rechercher(e["requete_en"], k=5, source=e["source"], autres=(e["question"], requete))
            e["sources"], e["fin_outil"] = sources, time.time()
            return (f"{CONSIGNE}{consigne}\n\nExtraits :\n{_contexte(sources, e['mots'])}\n\n"
                    f"Question : {e['question']}")

        @tool("chercher_panne", return_direct=True)
        def chercher_panne(description: str) -> str:
            """Panne ou symptôme : causes possibles et solutions des tableaux de dépannage des manuels."""
            e = preparer("chercher_panne", description)
            trouve = _depannage(e["requete_en"], e["question"], e["source"])
            return finir(e, *trouve) if trouve else finir(e, "", [])

        @tool("chercher_figure", return_direct=True)
        def chercher_figure(description: str) -> str:
            """Figure, schéma, vue ou plan demandé par le technicien."""
            e = preparer("chercher_figure", description)
            trouve = _figure(e["requete_en"], e["question"], e["source"])
            if not trouve:
                return finir(e, "", [])
            texte, figures, sources, incertain = trouve
            return finir(e, texte, sources, figures, incertain=incertain)

        @tool("chercher_valeur")
        def chercher_valeur(requete: str) -> str:
            """Valeur technique, quantité, fréquence, produit ou caractéristique : extraits des manuels."""
            return extraits(preparer("chercher_valeur", requete), requete)

        @tool("chercher_procedure")
        def chercher_procedure(requete: str) -> str:
            """Procédure (comment faire, étapes, montage, réglage) : extraits des manuels."""
            return extraits(preparer("chercher_procedure", requete), requete, CONSIGNE_PROCEDURE)

        self.agent = create_agent(
            modeles.llm(), tools=[chercher_panne, chercher_figure, chercher_valeur, chercher_procedure],
            system_prompt=CONSIGNE_AGENT, checkpointer=InMemorySaver(),
            middleware=[ToolCallLimitMiddleware(run_limit=1), _oublier_anciens_outils])

    # ----- secours : routage par le code -----
    def _secours(self, e):
        question, requete_en, source, mots = e["question"], e["requete_en"], e["source"], e["mots"]
        type_ = e["type_code"]
        if type_ == "figure" and (trouve := _figure(requete_en, question, source)):
            texte, figures, sources, incertain = trouve
            return dict(reponse=texte, sources=sources, figures=figures, incertain=incertain, type=type_)
        if type_ == "panne" and (trouve := _depannage(requete_en, question, source)):
            return dict(reponse=trouve[0], sources=trouve[1], type=type_)
        sources = rechercher(requete_en, k=5, source=source, autres=(question,))
        e["debut_redaction"] = time.time()
        consigne = CONSIGNE_PROCEDURE if type_ == "procédure" else ""
        reponse, direct, douteuses = controler(_rediger(question, sources, mots, consigne), sources, mots,
                                               question, source)
        return dict(reponse=reponse, sources=sources, direct=direct, douteuses=douteuses,
                    type="procédure" if type_ == "procédure" else "valeur")

    def demander(self, question, thread_id="session", chemin_photo=None, source=None):
        """Renvoie réponse, sources, citations, figures, type, choix (agent ou secours) et durées."""
        debut = time.time()
        precedente = self.en_attente.pop(thread_id, None)
        if precedente and len(question.split()) <= 8:       # réponse à « moteur ou pompe, quel modèle ? »
            question = f"{precedente} ({question})"
        source = source or manuel_nomme(question)        # « MN403 » dans la question : ce manuel seulement
        requete_en = requete_anglaise(question)
        e = self.etat = {"question": question, "requete_en": requete_en, "source": source,
                         "mots": mots_requete(requete_en, question), "type_code": type_demande(question)}
        r, choix, detail = None, "", {}

        if chemin_photo:                                     # photo jointe : figure reconnue par CLIP
            proches = figures_par_photo(chemin_photo, k=1, source=source)
            prioritaires = [f | {"type": "image", "texte": f"{f['legende']}\n{f.get('description', '')}"}
                            for f in proches]
            sources = prioritaires + rechercher(requete_en, k=4, source=source, autres=(question,))
            e["debut_redaction"] = time.time()
            reponse, direct, douteuses = controler(_rediger(question, sources, e["mots"]), sources, e["mots"],
                                                   question, source)
            r, choix = dict(reponse=reponse, sources=sources, figures=proches, direct=direct, douteuses=douteuses,
                            type="photo"), "code : photo (CLIP)"
        elif manuels := _ambigu(question, source):
            sources = [x for m in manuels[:3] for x in rechercher(requete_en, k=1, source=m, autres=(question,))]
            reponse = ("La réponse dépend de l'équipement : s'agit-il d'un moteur ou d'une pompe, et de quel "
                       "modèle ? Précisez-le, par exemple avec la référence du manuel. Les manuels qui traitent "
                       "ce sujet : " + ", ".join(f"**{nom_manuel(m)}**" for m in manuels) + ".")
            self.en_attente[thread_id] = question
            r, choix = dict(reponse=reponse, sources=sources, type="ambigu"), "code : équipement à préciser"
        else:
            pertinente, detail = pertinence(requete_en, question, source)
            if not pertinente:
                r, choix = dict(reponse=PHRASE_VIDE, sources=[], type="hors sujet"), "code : hors sujet (pertinence)"

        if r is None:                                        # l'agent choisit l'outil
            e["debut_agent"] = time.time()
            try:
                sortie = self.agent.invoke({"messages": [HumanMessage(question)]},
                                           {"configurable": {"thread_id": thread_id}})
                nom = e.get("outil")
                if not nom:
                    choix = "secours : aucun outil appelé"
                elif not e.get("sources") and not e.get("reponse"):
                    choix = f"secours : {nom} sans résultat"
                elif nom in ("chercher_panne", "chercher_figure"):
                    if e.get("reponse"):
                        r, choix = dict(reponse=e["reponse"], sources=e["sources"], figures=e["figures"],
                                        incertain=e.get("incertain"), type=TYPE_OUTIL[nom]), f"agent : {nom}"
                    else:
                        choix = f"secours : {nom} sans résultat"
                else:                                        # le modèle a rédigé après l'outil
                    e["debut_redaction"] = e.get("fin_outil", time.time())
                    reponse, direct, douteuses = controler(sortie["messages"][-1].content, e["sources"], e["mots"],
                                                           question, source)
                    r, choix = dict(reponse=reponse, sources=e["sources"], direct=direct, douteuses=douteuses,
                                    type=TYPE_OUTIL[nom]), f"agent : {nom}"
            except ChoixIncoherent as erreur:
                choix = f"secours : {erreur} incohérent avec « {e['type_code']} »"
            except Exception as erreur:                      # erreur du modèle ou d'un outil : secours
                choix = f"secours : erreur de l'agent ({type(erreur).__name__})"
            if r is None:
                r = self._secours(e)
        self.utilisations[choix] += 1

        fin = time.time()
        reponse = r["reponse"]
        type_ = "hors sujet" if reponse == PHRASE_VIDE else r.get("type", e["type_code"])
        debut_redaction = e.get("debut_redaction", fin)
        duree_choix = (e["debut_outil"] - e["debut_agent"]) if "debut_outil" in e and "debut_agent" in e else 0.0
        return {"reponse": reponse, "sources": r.get("sources", []), "citations": citations(r.get("sources", [])),
                "figures": [] if type_ == "hors sujet" else r.get("figures", []),
                "figures_incertaines": bool(r.get("incertain")), "type": type_, "choix": choix,
                "outils": [f"type : {type_}", choix], "extrait_direct": r.get("direct", False),
                "valeurs_non_verifiees": r.get("douteuses", []), "avertissement": "", "pertinence": detail,
                "duree_choix": round(duree_choix, 1),
                "duree_recherche": round(debut_redaction - debut - duree_choix, 1),
                "duree_redaction": round(fin - debut_redaction, 1), "duree": round(fin - debut, 1)}
