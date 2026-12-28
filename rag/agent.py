"""Réponse aux questions d'un technicien de maintenance, en français, avec la page du manuel.

1. Avant l'agent, le code :
   - répond lui-même à un voyant (couleur) ou un code d'alarme demandé par écrit, comme pour une photo
     (rag/photo.py, repondre_texte) : ligne exacte du tableau, traduction relue, source ; sans équipement
     nommé, il demande le modèle ;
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
5. Droits d'accès : chaque recherche reçoit le profil (rag/acces.py) ; sans profil, aucun résultat. La mémoire
   d'une conversation et la question en attente de précision sont rangées sous (profil, conversation).
6. Versions : si la question nomme une référence qui existe en plusieurs versions visibles, sans dire laquelle,
   et que les versions ne donnent pas la même valeur, le code affiche les deux passages avec leur source et
   demande l'édition applicable (sans appeler le modèle pour rédiger).
Les durées du choix de l'outil, de la recherche et de la rédaction sont mesurées séparément.
"""
import json
import logging
import re
import time
from collections import Counter

import numpy as np
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware, before_model
from langchain.messages import HumanMessage, RemoveMessage, ToolMessage
from langchain.tools import tool
from langgraph.checkpoint.memory import InMemorySaver

from rag import modeles, prompts
from rag.acces import clause, visible
from rag.documents import fiche, libelle
from rag.garde_fou import verifier
from rag.glossaire import consigne_traduction, enrichir, termes_anglais
from rag.affichage import sans_titre_final
from rag.regles import (extrait_pertinent, modele_a_preciser, references_nommees, sources_du_modele,
                        valeurs_sans_parametre)
from rag.valeurs import valeur_de_tableau
from rag.recherche import (citation, citations, figures_par_texte, manuels_avec_termes,
                           mots_du_corpus, nom_manuel, rechercher, resoudre_citation, similarite_max,
                           vocabulaire)

journal = logging.getLogger(__name__)
PHRASE_VIDE = "Je ne trouve pas cette information dans les manuels."
AUCUN_MANUEL = "(aucun manuel)"         # filtre « source » d'un manuel interdit : aucune ligne ne correspond
SANS_PROFIL = "Connectez-vous : sans profil, aucun document n'est accessible."

# Consignes du modèle : prompts/redaction.yaml et prompts/agent.yaml (versionnés, rag/prompts.py).
# La consigne interdit aussi les conversions d'unité : un petit modèle ajoute des conversions fausses.
CONSIGNE = prompts.texte("redaction", "consigne")
CONSIGNE_PROCEDURE = prompts.texte("redaction", "procedure")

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
        prompts.texte("traduction", "debut")
        + (prompts.texte("traduction", "termes", termes=termes) if termes else "")
        + prompts.texte("traduction", "fin", question=question)).content.strip()


# ---------- Contrôles du code sur une rédaction ----------
CITATION = re.compile(r"\[\s*([^\[\],]+?)\s*,\s*p\.\s*(\d+)\s*\]")


def _citations_valides(reponse, sources):
    """Retire toute citation [manuel, p. N] qui ne correspond à aucun extrait fourni ; renvoie aussi le nombre
    de citations gardées. Un nom long (« MN414_0224 ») est ramené au nom court ; « MTR205 » sans version n'est
    gardé que s'il ne désigne qu'une version parmi les extraits de cette page."""
    gardees = 0

    def remplacer(m):
        nonlocal gardees
        trouve = resoudre_citation(m.group(1), m.group(2), sources)
        if trouve:
            gardees += 1
            return citation(trouve)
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


# ---------- Passages recopiés ----------
SEPARATEUR_PAGE = re.compile(r"\s*(?:[-—–_=*·•]\s*)+|\f")      # ligne faite seulement de tirets, d'étoiles…
LIGNE_TABLEAU_VIDE = re.compile(r"\s*\|[\s|:\-]*\|?\s*")          # séparation d'en-tête « |---|---| »
ETAPE = re.compile(r"\s*(?:\d{1,2}[.)]|[a-z][.)]|[-•*])\s+\S")      # « 1. », « a) », « - » : étape de procédure
BLOC_RECOPIE = 3                 # lignes consécutives recopiées d'un extrait à partir desquelles on les retire


def _normal(texte):
    texte = CITATION.sub(" ", texte).replace("…", " ")
    return re.sub(r"[^a-z0-9]+", " ", texte.lower()).strip()


def sans_recopie(reponse, sources):
    """Retire de la réponse ce que le modèle a recopié au lieu de répondre :
    - tout ce qui suit un séparateur de page (ligne faite de tirets ou d'étoiles, saut de page) ;
    - les blocs de BLOC_RECOPIE lignes ou plus présentes telles quelles dans un extrait (texte ou tableau),
      sauf si ce sont des étapes numérotées ou à puces : une procédure n'est jamais coupée.
    Renvoie (réponse restante, extraits d'où viennent les blocs retirés)."""
    lignes = reponse.split("\n")
    for i, ligne in enumerate(lignes):
        if i and SEPARATEUR_PAGE.fullmatch(ligne) and any(l.strip() for l in lignes[:i]):
            lignes = lignes[:i]
            break
    extraits = [(s, _normal(s.get("texte", ""))) for s in sources]

    def origine(ligne):
        n = _normal(ligne)
        return next((s for s, t in extraits if n in t), None) if len(n) >= 3 else None

    neutre = lambda l: not l.strip() or LIGNE_TABLEAU_VIDE.fullmatch(l)
    retirees, d_ou, i = set(), [], 0
    while i < len(lignes):
        if neutre(lignes[i]) or not origine(lignes[i]):
            i += 1
            continue
        j, bloc = i, []
        while j < len(lignes) and (neutre(lignes[j]) or origine(lignes[j])):
            if not neutre(lignes[j]):
                bloc.append(j)
            j += 1
        etapes = sum(bool(ETAPE.match(lignes[k])) for k in bloc)
        if len(bloc) >= BLOC_RECOPIE and 2 * etapes < len(bloc):
            retirees |= set(range(i, j))
            d_ou += [origine(lignes[k]) for k in bloc]
        i = j
    texte = "\n".join(l for k, l in enumerate(lignes) if k not in retirees)
    texte = re.sub(r"\n{3,}", "\n\n", texte).strip()
    return texte, list({id(s): s for s in d_ou}.values())


def _utile(texte):
    """Reste-t-il une réponse (des mots, pas seulement une citation ou un titre) ?"""
    return len(re.findall(r"[A-Za-zÀ-ÿ]{3,}", CITATION.sub(" ", texte))) >= 4


def ligne_du_tableau(question, extraits):
    """« D'après le tableau du manuel : … [manuel, p. N] » : la seule ligne d'un tableau qui porte la référence
    demandée (« 210TY »), écrite par le code ; sinon None."""
    from rag.affichage import _ligne_ecrite, lignes_utiles, lire_tableau
    for s in extraits:
        tableau = s.get("type") == "tableau" and lire_tableau(s["texte"])
        if tableau:
            lignes, trouvees = lignes_utiles(tableau, question, question)
            if trouvees and len(lignes) == 1:
                return f"{_ligne_ecrite(tableau, lignes[0])} {citation(s)}"
    return None


# Grandeur demandée → unités canoniques du garde-fou (rag/garde_fou.py)
GRANDEURS = [
    (r"profondeur|hauteur|distance|d[ée]gagement|longueur|altitude|\bjeu\b|[ée]cart|diam[èe]tre", {"ft", "in", "mm", "cm", "m", "mils"}),
    (r"quantit[ée]|volume|combien de (?:graisse|huile)", {"cu_in", "gal", "quart", "litre", "ml", "g", "kg"}),
    (r"\bpoids\b|\bmasse\b", {"kg", "g", "lb"}),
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
    citees = {libelle(t["source"]).lower() for m in CITATION.finditer(reponse)
              if (t := resoudre_citation(m.group(1), m.group(2), sources))}

    def score(s):
        texte = s["texte"].lower()
        return (3 * (s.get("source") == source_nommee)
                + 2 * (libelle(s.get("source")).lower() in citees)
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
        cites = [s for s in sources if libelle(s.get("source")) == libelle(t["source"])
                 and int(s.get("page") or 0) == int(m.group(2))] if (t := resoudre_citation(m.group(1), m.group(2), sources)) else []
        return m.group(0) if any(communs(s) for s in cites) else citation(meilleur)
    return CITATION.sub(remplacer, reponse)


def controler(reponse, sources, mots, question="", source_nommee=None):
    """Contrôles du code sur la rédaction du modèle. Renvoie (réponse, extrait_direct, valeurs douteuses)."""
    reponse = sans_repetitions(re.sub(r"\]\s*\((?:texte|tableau|image)\)", "]", reponse))
    reponse = sans_titre_final(reponse).rstrip()     # « 10 bar. [PMP301, p. 1] Table 2-1 Technical Data »
    valeur = type_demande(question) == "valeur"      # règle 1 : seulement pour une valeur demandée
    reste, recopies = sans_recopie(reponse, sources)
    if recopies and not _utile(reste):    # le modèle n'a fait que recopier : la ligne du tableau, sinon l'extrait
        ligne = ligne_du_tableau(question, recopies + [s for s in sources if s not in recopies])
        if ligne and (not valeur or extrait_pertinent(ligne, question)):
            return ligne, False, []       # valeurs prises dans le tableau par le code : rien à contrôler
        meilleur = extrait_de_repli(question, reponse, sources, mots, source_nommee)
        fenetre = _fenetre(meilleur['texte'], mots, 500)
        if valeur and not extrait_pertinent(fenetre, question):
            return PHRASE_VIDE, False, []     # règle 1 : l'extrait ne parle pas du paramètre demandé
        return f"Extrait du manuel {citation(meilleur)} :\n\n« {fenetre} »", True, []
    reponse = reste
    reponse, gardees = _citations_valides(reponse, sources)
    reponse = corriger_citations(reponse, sources)
    reponse = _coherence(reponse)
    if reponse == PHRASE_VIDE:
        return reponse, False, []
    douteuses = verifier(reponse, sources)
    if douteuses:                     # rédaction non vérifiable : on montre l'extrait du manuel
        meilleur = extrait_de_repli(question, reponse, sources, mots, source_nommee)
        fenetre = _fenetre(meilleur['texte'], mots, 500)
        if valeur and not extrait_pertinent(fenetre, question):
            return PHRASE_VIDE, False, douteuses   # règle 1 : ni la rédaction ni l'extrait ne justifient une valeur
        return f"Extrait du manuel {citation(meilleur)} :\n\n« {fenetre} »", True, douteuses
    if valeur and valeurs_sans_parametre(reponse, sources, question):
        return PHRASE_VIDE, False, []     # règle 1 : valeur présente dans un extrait, mais pour un autre paramètre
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


def _depannage(requete_en, question, source, profil=None):
    """Lignes de dépannage du symptôme le plus proche (et du même symptôme dans d'autres manuels ou pages)."""
    resultats = rechercher(requete_en, k=40, type_="depannage", source=source, autres=(question,), profil=profil)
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
        src = {"source": next(r["source"] for r, e in entrees if e.get("securite") is securite), "page": securite["page"]}
        texte += f"\n\n⚠ **Consigne de sécurité** {citation(src)} : {securite.get('texte_fr') or securite['texte']}"
        if securite.get("texte_fr"):
            texte += f"\n  ↳ manuel : « {securite['texte']} »"
    return texte, [r for r, _ in entrees]


def _figure(requete_en, question, source, profil=None):
    """(texte, figures, sources, incertain) : « Voici <titre court> [manuel, p. N] », ou les 2-3 figures
    candidates si le choix est incertain (rag/figures.py : légende, titre de section, manuel et équipement)."""
    from rag.figures import choisir, titre_court
    rangs = {}
    for r in rechercher(requete_en, k=20, type_="image", source=source, autres=(question,), profil=profil):
        if r.get("chemin_image") and r["chemin_image"] not in rangs:
            rangs[r["chemin_image"]] = len(rangs) + 1
    figures, incertain = choisir(requete_en, question, source, rangs, profil)
    if not figures:
        figures = figures_par_texte(requete_en, k=3, source=source, profil=profil)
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


VERSION_DEMANDEE = re.compile(r"\b(?:v|version|[ée]dition|rev(?:ision)?)\s*\.?\s*(\d+)\b", re.IGNORECASE)


def version_demandee(question):
    """Numéro de version donné par la question (« v2 », « version 2 », « édition 2 »), sinon None."""
    m = VERSION_DEMANDEE.search(question)
    return m.group(1) if m else None


def manuels_nommes(question, profil=None):
    """Manuels visibles par le profil dont la question donne la référence (par ex. « MN403 »). Seules les
    références avec un chiffre comptent : un nom court comme « Attention » est aussi un mot courant. Un
    document interdit n'est jamais reconnu : la question est traitée comme s'il n'existait pas."""
    from rag.indexation import manuels_indexes
    return [source for source in manuels_indexes(profil)
            if re.search(r"\d", court := nom_manuel(source))
            and re.search(rf"\b{re.escape(court)}\b", question, flags=re.IGNORECASE)]


def manuel_nomme(question, profil=None):
    """Le manuel nommé par la question, sinon None. Une référence en plusieurs versions n'est retenue que si
    la question dit laquelle (« MTR205 v2 ») ; sinon les versions restent toutes interrogées."""
    nommes = manuels_nommes(question, profil)
    if len({nom_manuel(s) for s in nommes}) != 1:
        return nommes[0] if nommes else None
    if len(nommes) == 1:
        return nommes[0]
    numero = version_demandee(question)
    choisis = [s for s in nommes if numero and str(fiche(s).get("version")) == numero]
    return choisis[0] if choisis else None


def _lignes_notees(texte, termes):
    """[(ligne, score)] : lignes d'un extrait qui contiennent un nombre (lignes de tableau ou phrases), notées par
    le nombre de termes de la question qu'elles contiennent. Une ligne de tableau est jugée avec l'en-tête de ses
    colonnes (« Interval | Task »)."""
    from rag.figures import lexemes
    entete = next((l for l in texte.splitlines() if l.lstrip().startswith("|")), "")
    lignes = [l.strip() for l in re.split(r"\n|(?<=[.;])\s+", texte)
              if re.search(r"\d", l) and not re.fullmatch(r"[\s|:\-]+", l) and l.strip() != entete.strip()]
    return [(l, len(termes & lexemes(f"{entete} {l}" if l.startswith("|") else l))) for l in lignes]


NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")


def conflit_de_versions(question, requete_en, profil=None):
    """Si la question nomme une référence présente en plusieurs versions visibles sans préciser la version, et
    que les versions ne donnent pas la même valeur : [(extrait, ligne)] une par version ; sinon [].
    Les versions donnent des valeurs différentes quand une même ligne (même texte, aux nombres près) porte des
    nombres différents ; elle doit être parmi les lignes les plus proches de la question (sinon la différence
    porte sur une autre valeur que celle demandée)."""
    from rag.figures import lexemes
    if version_demandee(question):
        return []
    nommes = manuels_nommes(question, profil)
    references = {nom_manuel(s) for s in nommes}
    if len(references) != 1 or len(nommes) < 2:
        return []
    termes = (lexemes(requete_en) | lexemes(question)) - set().union(*(lexemes(r) for r in references))
    nommes = sorted(nommes, key=lambda s: str(fiche(s).get("version")))
    lignes = {source: [(extrait, ligne, score)
                       for extrait in rechercher(requete_en, k=5, source=source, autres=(question,), profil=profil)
                       for ligne, score in _lignes_notees(extrait["texte"], termes)] for source in nommes}
    meilleur = max((score for l in lignes.values() for *_, score in l), default=0)
    if not meilleur:
        return []
    forme = lambda l: NOMBRE.sub("#", " ".join(l.split()).lower())
    premiere, *autres = nommes
    for extrait, ligne, score in sorted(lignes[premiere], key=lambda x: -x[2]):
        if score < meilleur:
            break
        pareilles = [next(((e, l) for e, l, _ in lignes[s] if forme(l) == forme(ligne)), None) for s in autres]
        if all(pareilles) and any(NOMBRE.findall(l) != NOMBRE.findall(ligne) for _, l in pareilles):
            return [(extrait, ligne), *pareilles]
    return []


def reponse_versions(choix):
    """Les valeurs des versions, chacune avec sa source, puis la question de l'édition applicable."""
    reference = nom_manuel(choix[0][0]["source"])
    lignes = [f"Le manuel {reference} existe en {len(choix)} versions qui ne donnent pas la même valeur :"]
    for extrait, ligne in choix:
        cellules = " · ".join(c.strip() for c in ligne.strip().strip("|").split("|") if c.strip())
        lignes.append(f"- **{libelle(extrait['source'])}** {citation(extrait)} : « {cellules} »")
    lignes.append("Quelle édition s'applique à votre équipement : "
                  + " ou ".join(f"v{fiche(e['source']).get('version')}" for e, _ in choix) + " ?")
    return "\n".join(lignes)


def _ambigu(question, source, profil=None):
    """Manuels concernés si la réponse peut dépendre de l'équipement et qu'il n'est pas précisé, sinon [].
    Seuls les manuels visibles par le profil sont comptés et nommés."""
    if source or re.search(MOTS_EQUIPEMENT, question, flags=re.IGNORECASE):
        return []
    termes = set(termes_anglais(question).split()) | mots_du_corpus(question, profil)
    manuels = manuels_avec_termes(termes, profil) if len(termes) >= 2 else []
    return manuels if len(manuels) >= 2 else []


def regle_modele_nomme(question, r, choix=""):
    """Règle 2 (rag/regles.py) : si la question nomme un modèle, chaque source citée par la réponse doit être un
    manuel de ce modèle ; sinon « Je ne trouve pas… » (modèle interdit au profil, inconnu ou mal retrouvé)."""
    from rag.sortie import citations_du_texte
    refs = references_nommees(question)
    if not refs or not r.get("sources") or r.get("type") in ("ambigu", "versions", "hors sujet") \
            or r.get("reponse", "").strip() == PHRASE_VIDE:
        return r, choix
    cites = citations_du_texte(r["reponse"], r["sources"]) or r["sources"]
    if len(sources_du_modele(cites, refs)) == len(cites):
        return r, choix
    journal.info("règle du modèle nommé : %s absent des sources citées", sorted(refs))
    return dict(reponse=PHRASE_VIDE, sources=[], type="hors sujet"), f"{choix} ; règle : modèle nommé absent des sources"


def _rediger(question, sources, mots, consigne_type=""):
    prompt = (f"{CONSIGNE}{consigne_type}\n\nExtraits :\n{_contexte(sources, mots)}\n\nQuestion : {question}")
    return modeles.llm().invoke(prompt).content


# ---------- Pertinence : refuser une question hors sujet sans appeler le modèle ----------
SEUIL_SIMILARITE = 0.60       # similarité cosinus minimale entre la question et un extrait des manuels
SEUIL_COUVERTURE = 0.5        # part minimale des termes importants de la question présents dans les extraits
MOTS_GENERAUX = {"use", "need", "show", "tell", "recommend", "possibl", "check", "make", "way", "best", "help",
                 "requir", "good", "correct", "proper", "right", "differ", "mean", "work", "happen", "explain"}


def vocabulaire_des_manuels(profil=None):
    """Racines anglaises de tous les textes visibles par le profil (texte, tableaux, OCR, dépannage)."""
    return vocabulaire(profil)


def terme_dans_les_manuels(racine, profil=None):
    """La racine existe-t-elle dans les manuels visibles (« overh » vient de « Overheating » ; « car » n'y est pas) ?"""
    return racine in vocabulaire_des_manuels(profil)


def pertinence(requete_en, question, source=None, profil=None):
    """(pertinente, détail) : la question porte-t-elle sur les manuels ? Deux conditions :
    - similarité : au moins un extrait proche (cosinus nomic ≥ SEUIL_SIMILARITE) ;
    - termes : au moins la moitié des termes importants de la question (racines anglaises de la traduction et
      du glossaire, sans les mots généraux) se trouvent dans les 5 premiers extraits de la recherche hybride ;
      à exactement la moitié, aucun terme absent ne doit être inconnu de tous les manuels."""
    from rag.figures import MOTS_GENERIQUES, lexemes
    similarite = similarite_max((requete_en, question), source, profil=profil)
    # termes de la traduction et termes du glossaire trouvés dans la question française (une traduction
    # approximative, « immergable », ne doit pas faire refuser une question du domaine)
    termes = (lexemes(requete_en) | lexemes(termes_anglais(question))) - MOTS_GENERAUX - MOTS_GENERIQUES
    extraits = rechercher(requete_en, k=5, source=source, autres=(question,), profil=profil)
    presents = termes & lexemes(" ".join(r["texte"] for r in extraits)[:20000])
    couverture = len(presents) / len(termes) if termes else 1.0
    inconnus = [t for t in termes - presents if not terme_dans_les_manuels(t, profil)]
    detail = {"similarite": round(similarite, 3), "couverture": round(couverture, 2),
              "termes_absents": sorted(termes - presents), "termes_inconnus": inconnus}
    # couverture limite et terme absent de tous les manuels (« lawnmower », « car ») : hors sujet
    limite = couverture <= SEUIL_COUVERTURE and inconnus
    return similarite >= SEUIL_SIMILARITE and couverture >= SEUIL_COUVERTURE and not limite, detail


# ---------- RAG classique (pour comparer) ----------
def repondre_rag(question, k=5, prioritaires=None, source=None, profil=None):
    """Recherche puis rédaction, sans agent (avec les mêmes contrôles)."""
    debut = time.time()
    if clause(profil)[0] == "FALSE":
        return {"reponse": SANS_PROFIL, "sources": [], "citations": [], "figures": [], "type": "sans profil",
                "extrait_direct": False, "valeurs_non_verifiees": [], "avertissement": "", "choix": "code : sans profil",
                "duree_recherche": 0.0, "duree_redaction": 0.0, "duree": 0.0}
    requete = requete_anglaise(question)
    prioritaires = prioritaires or []
    resultats = prioritaires + rechercher(requete, k=k - len(prioritaires), source=source, autres=(question,),
                                          profil=profil)
    duree_recherche = time.time() - debut
    mots = mots_requete(requete, question)
    reponse, direct, douteuses = controler(_rediger(question, resultats, mots), resultats, mots, question, source)
    regle, _ = regle_modele_nomme(question, {"reponse": reponse, "sources": resultats, "type": "valeur"})
    if regle["reponse"] == PHRASE_VIDE:
        reponse, resultats = PHRASE_VIDE, []
    return {"reponse": reponse, "sources": resultats, "citations": citations(resultats),
            "figures": [r for r in resultats if r.get("chemin_image")][:3], "type": "rag classique",
            "extrait_direct": direct, "valeurs_non_verifiees": douteuses, "avertissement": "", "choix": "rag classique",
            "duree_recherche": round(duree_recherche, 1), "duree_redaction": round(time.time() - debut - duree_recherche, 1),
            "duree": round(time.time() - debut, 1)}


# ---------- Agent LangChain ----------
CONSIGNE_AGENT = prompts.texte("agent", "consigne")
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
        self.memoire = InMemorySaver()       # messages de chaque conversation (clé : conversation())
        self.photos = {}                     # conversation → analyse d'une photo qui attend une précision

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
            sources = rechercher(e["requete_en"], k=5, source=e["source"], autres=(e["question"], requete),
                                 profil=e["profil"])
            e["sources"], e["fin_outil"] = sources, time.time()
            return (f"{CONSIGNE}{consigne}\n\nExtraits :\n{_contexte(sources, e['mots'])}\n\n"
                    f"Question : {e['question']}")

        @tool("chercher_panne", return_direct=True)
        def chercher_panne(description: str) -> str:
            """Panne ou symptôme : causes possibles et solutions des tableaux de dépannage des manuels."""
            e = preparer("chercher_panne", description)
            trouve = _depannage(e["requete_en"], e["question"], e["source"], e["profil"])
            return finir(e, *trouve) if trouve else finir(e, "", [])

        @tool("chercher_figure", return_direct=True)
        def chercher_figure(description: str) -> str:
            """Figure, schéma, vue ou plan demandé par le technicien."""
            e = preparer("chercher_figure", description)
            trouve = _figure(e["requete_en"], e["question"], e["source"], e["profil"])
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
            system_prompt=CONSIGNE_AGENT, checkpointer=self.memoire,
            middleware=[ToolCallLimitMiddleware(run_limit=1), _oublier_anciens_outils])

    # ----- secours : routage par le code -----
    def _secours(self, e):
        question, requete_en, source, mots, profil = e["question"], e["requete_en"], e["source"], e["mots"], e["profil"]
        type_ = e["type_code"]
        if type_ == "figure" and (trouve := _figure(requete_en, question, source, profil)):
            texte, figures, sources, incertain = trouve
            return dict(reponse=texte, sources=sources, figures=figures, incertain=incertain, type=type_)
        if type_ == "panne" and (trouve := _depannage(requete_en, question, source, profil)):
            return dict(reponse=trouve[0], sources=trouve[1], type=type_)
        sources = rechercher(requete_en, k=5, source=source, autres=(question,), profil=profil)
        e["debut_redaction"] = time.time()
        consigne = CONSIGNE_PROCEDURE if type_ == "procédure" else ""
        reponse, direct, douteuses = controler(_rediger(question, sources, mots, consigne), sources, mots,
                                               question, source)
        return dict(reponse=reponse, sources=sources, direct=direct, douteuses=douteuses,
                    type="procédure" if type_ == "procédure" else "valeur")

    @staticmethod
    def conversation(profil, thread_id):
        """Clé de la mémoire d'une conversation : un profil ne reprend jamais la conversation d'un autre."""
        return f"{profil or 'aucun'}::{thread_id}"

    def oublier(self, thread_id, profil):
        """Conversation supprimée : sa mémoire et la question en attente sont effacées."""
        cle = self.conversation(profil, thread_id)
        self.en_attente.pop(cle, None)
        self.photos.pop(cle, None)
        self.memoire.delete_thread(cle)

    def photo_en_attente(self, thread_id, profil):
        """Une photo de cette conversation attend-elle une précision (référence, couleur, édition) ?"""
        return self.conversation(profil, thread_id) in self.photos

    def _photo(self, cle, question, chemin_photo, source, profil):
        """Question avec photo (rag/photo.py), ou réponse à la précision demandée pour la photo précédente de la
        conversation (sans renvoyer la photo). None si le message n'est pas une réponse à cette précision."""
        from rag import photo
        if chemin_photo:
            r = photo.repondre_photo(chemin_photo, question, profil, source)
        else:
            attente = self.photos[cle]
            # voyant demandé par écrit : une longue phrase est une nouvelle question, pas la précision attendue
            longue = attente.get("texte") and len(question.split()) > 8
            r = None if longue else photo.reprendre(attente, question, profil, source)
            if r is None:                                  # nouvelle question : la photo n'attend plus rien
                self.photos.pop(cle, None)
                return None
        return self._emballer(cle, r, "voyant écrit" if r["type"] == "voyant" else "photo",
                              "" if chemin_photo else " après précision")

    def _voyant_ecrit(self, cle, question, source, profil):
        """Voyant ou code d'alarme demandé par écrit (rag/photo.py, repondre_texte) : ligne exacte du manuel,
        traduction relue et source, sans modèle. None si la question n'en est pas une (l'agent répond)."""
        from rag import photo
        r = photo.repondre_texte(question, profil, source)
        return None if r is None else self._emballer(cle, r, "voyant écrit")

    def _emballer(self, cle, r, quoi, suite=""):
        """Résultat de rag/photo.py au format de l'agent ; l'analyse est gardée si une précision est demandée."""
        analyse = r.pop("analyse")
        if r["photo"]["status"] == "needs_clarification":
            self.photos[cle] = analyse
        else:
            self.photos.pop(cle, None)
        statut = r["photo"]["status"]
        choix = f"code : {quoi} ({statut}){suite}"
        self.utilisations[choix] += 1
        return {**r, "citations": citations(r["sources"]), "figures_incertaines": False, "choix": choix,
                "outils": [f"type : {r['type']}", choix], "extrait_direct": False, "valeurs_non_verifiees": [],
                "avertissement": "", "pertinence": {}, "duree_choix": 0.0, "duree_recherche": 0.0,
                "duree_redaction": 0.0, "duree": r.get("duree", 0.0)}

    def _valeur_de_tableau(self, t, debut):
        """Ligne du tableau du manuel nommé, écrite par le code (rag/valeurs.py) : aucun appel au modèle."""
        choix = "code : ligne de tableau"
        self.utilisations[choix] += 1
        duree = round(time.time() - debut, 1)
        return {"reponse": t["reponse"], "sources": t["sources"], "citations": citations(t["sources"]), "figures": [],
                "figures_incertaines": False, "type": "valeur", "choix": choix, "outils": ["type : valeur", choix],
                "extrait_direct": False, "valeurs_non_verifiees": [], "avertissement": "", "pertinence": {},
                "sans_modele": True, "duree_choix": 0.0, "duree_recherche": duree, "duree_redaction": 0.0,
                "duree": duree}

    def reprendre(self, question, thread_id, profil):
        """Question complétée par la précision attendue (« moteur ou pompe ? », « quelle édition ? ») dans la
        même conversation du même profil ; sinon la question telle quelle."""
        precedente = self.en_attente.pop(self.conversation(profil, thread_id), None)
        if precedente and len(question.split()) <= 8:       # réponse à « moteur ou pompe, quel modèle ? »
            return f"{precedente} ({question})"
        return question

    def demander(self, question, thread_id="session", chemin_photo=None, source=None, profil=None):
        """Renvoie réponse, sources, citations, figures, type, choix (agent ou secours) et durées."""
        debut = time.time()
        if clause(profil)[0] == "FALSE":                     # sans profil : aucun résultat, aucun appel au modèle
            return {"reponse": SANS_PROFIL, "sources": [], "citations": [], "figures": [], "figures_incertaines": False,
                    "type": "sans profil", "choix": "code : sans profil", "outils": ["code : sans profil"],
                    "extrait_direct": False, "valeurs_non_verifiees": [], "avertissement": "", "pertinence": {},
                    "duree_choix": 0.0, "duree_recherche": 0.0, "duree_redaction": 0.0, "duree": 0.0}
        cle = self.conversation(profil, thread_id)
        if source and not visible(profil, source):          # manuel interdit : comme un manuel qui n'existe pas
            source = AUCUN_MANUEL
        if chemin_photo or cle in self.photos:              # photo jointe, ou précision demandée pour une photo
            debut_photo = time.time()
            r = self._photo(cle, question, chemin_photo, None if source == AUCUN_MANUEL else source, profil)
            if r is not None:
                r["duree"] = round(time.time() - debut_photo, 1)
                return r
        question = self.reprendre(question, thread_id, profil)
        if source != AUCUN_MANUEL and (r := self._voyant_ecrit(cle, question, source, profil)) is not None:
            r["duree"] = round(time.time() - debut, 1)        # voyant ou code d'alarme : même recherche que la photo
            return r
        source = source or manuel_nomme(question, profil)   # « MN403 » dans la question : ce manuel seulement
        if source and type_demande(question) == "valeur" and (t := valeur_de_tableau(question, source, profil)):
            return self._valeur_de_tableau(t, debut)         # une seule ligne d'un tableau : sans modèle
        requete_en = requete_anglaise(question)
        e = self.etat = {"question": question, "requete_en": requete_en, "source": source, "profil": profil,
                         "mots": mots_requete(requete_en, question), "type_code": type_demande(question)}
        r, choix, detail = None, "", {}

        if e["type_code"] == "valeur" and (manuels := modele_a_preciser(question, source, profil)):
            noms = list(dict.fromkeys(libelle(m) for m in manuels))      # règle 3 : caractéristique propre au modèle
            sources = [x for m in manuels[:3] for x in rechercher(requete_en, k=1, source=m, autres=(question,),
                                                                  profil=profil)]
            reponse = ("Cette valeur dépend du modèle : de quel moteur ou de quelle pompe s'agit-il ? Donnez la "
                       "référence de l'équipement ou du manuel. Manuels accessibles qui la donnent : "
                       + ", ".join(f"**{n}**" for n in noms[:8]) + (f" et {len(noms) - 8} autres" if len(noms) > 8
                                                                     else "") + ".")
            self.en_attente[cle] = question
            r, choix = dict(reponse=reponse, sources=sources, type="ambigu"), "code : modèle à préciser"
        elif manuels := _ambigu(question, source, profil):
            sources = [x for m in manuels[:3] for x in rechercher(requete_en, k=1, source=m, autres=(question,),
                                                                  profil=profil)]
            reponse = ("La réponse dépend de l'équipement : s'agit-il d'un moteur ou d'une pompe, et de quel "
                       "modèle ? Précisez-le, par exemple avec la référence du manuel. Les manuels qui traitent "
                       "ce sujet : " + ", ".join(f"**{libelle(m)}**" for m in manuels) + ".")
            self.en_attente[cle] = question
            r, choix = dict(reponse=reponse, sources=sources, type="ambigu"), "code : équipement à préciser"
        elif not source and (versions_choix := conflit_de_versions(question, requete_en, profil)):
            self.en_attente[cle] = question
            r, choix = (dict(reponse=reponse_versions(versions_choix), sources=[x for x, _ in versions_choix],
                             type="versions"), "code : version à préciser")
        else:
            pertinente, detail = pertinence(requete_en, question, source, profil)
            if not pertinente:
                r, choix = dict(reponse=PHRASE_VIDE, sources=[], type="hors sujet"), "code : hors sujet (pertinence)"

        if r is None:                                        # l'agent choisit l'outil
            e["debut_agent"] = time.time()
            try:
                sortie = self.agent.invoke({"messages": [HumanMessage(question)]},
                                           {"configurable": {"thread_id": cle}})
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
                journal.warning("agent en échec : %s", type(erreur).__name__)   # le détail reste au journal
                choix = "secours : erreur de l'agent"
            if r is None:
                r = self._secours(e)
        r, choix = regle_modele_nomme(question, r, choix)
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
