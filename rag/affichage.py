"""Mise en forme des réponses dans l'interface (HTML), sans toucher à la recherche ni au modèle.

Ordre d'une réponse rédigée : réponse courte, source citée, extrait du manuel, puis un volet fermé avec les
autres passages consultés, l'outil utilisé et les durées. Les réponses construites par le code (panne, figure,
équipement à préciser, hors sujet) gardent leur contenu.

Réponse du graphe (rag/graphe.py) : blocs séparés « Ce que dit le manuel », « Historique de l'équipement » et
« Brouillon de ticket – en attente de validation », puis la durée comparée à la limite de 60 s. Les données MCP
sont échappées (html.escape) et jamais interprétées en markdown : ce sont des données, pas du contenu rédigé.
"""
import html
import re

from rag.recherche import citation, resoudre_citation

CITATION = re.compile(r"\[\s*([^\[\],]+?)\s*,\s*p\.\s*(\d+)\s*\]")
NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")
TYPES_CONSTRUITS = {"panne", "figure", "ambigu", "hors sujet", "versions", "sans profil", "historique",
                    "équipement introuvable", "limite"}
NOMS_TYPES = {"texte": "texte", "tableau": "tableau", "image": "figure", "depannage": "tableau de dépannage"}
LIGNES_MAX = 4          # lignes de tableau montrées dans l'extrait
TAILLE_EXTRAIT = 420    # caractères montrés pour un extrait en texte


def _nombres(texte):
    return {n.replace(",", ".") for n in NOMBRE.findall(texte)}


# Titre de tableau ou de figure recopié à la fin d'une phrase (« 10 bar. [PMP301, p. 1] Table 2-1 Technical Data »)
TITRE_FINAL = re.compile(r"(?<=[\].!?])\s*\(?(?:Table|Tableau|Figure|Fig\.)\s*\d+(?:[-.]\d+)*\b[^\n.\[\]]*$",
                         re.MULTILINE)


def sans_titre_final(texte):
    return TITRE_FINAL.sub("", texte)


def valeurs_citees(reponse):
    """[(nombre, unité)] des valeurs de la réponse (hors citations) : celles que l'extrait doit montrer."""
    from rag.garde_fou import valeurs
    return list(dict.fromkeys((n, u) for _, n, u in valeurs(CITATION.sub(" ", reponse or ""))))


def montre_les_valeurs(texte, reponse):
    """L'extrait affiché contient-il chaque valeur chiffrée de la réponse (nombre et unité) ?"""
    from rag.garde_fou import _present
    return all(_present(n, u, [texte]) for n, u in valeurs_citees(reponse))


def _riche(texte):
    """Texte échappé, avec le gras Markdown rendu et les retours à la ligne conservés."""
    texte = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(texte, quote=False))
    return texte.replace("**", "").replace("\n", "<br>")


# ---------- Tableaux ----------
def _cellules(ligne):
    ligne = re.sub(r"^\||\|$", "", ligne.strip())                    # une cellule vide au bord reste une cellule
    cellules = [re.sub(r"\s*<br\s*/?>\s*", " ", c).replace("**", "").strip() for c in ligne.split("|")]
    return [re.sub(r"^(\d+)\. (\d+)$", r"\1.\2", c) for c in cellules]        # « 2. 0 » → « 2.0 »


def lire_tableau(texte):
    """(titre, en-tête, lignes) d'un tableau Markdown, ou None. Les colonnes sans nom (« Col4 ») prennent le nom
    donné par la deuxième ligne quand celle-ci répète l'en-tête."""
    lignes = [l for l in texte.split("\n") if l.lstrip().startswith("|")]
    lignes = [_cellules(l) for l in lignes if not re.fullmatch(r"[\s|:\-]+", l)]
    if len(lignes) < 2:
        return None
    titre = " ".join(texte[:texte.index("|")].split())
    entete, corps = lignes[0], lignes[1:]
    sans_nom = lambda c: not c or re.fullmatch(r"Col\d+", c)
    if len(corps) > 1 and any(sans_nom(c) for c in entete) \
            and corps[0][0] in ("", entete[0]) and not any(NOMBRE.search(c) for c in corps[0]):
        entete, corps = [b or a for a, b in zip(entete, corps[0])], corps[1:]
    entete = ["" if sans_nom(c) else c for c in entete]
    largeur = len(entete)
    corps = [(l + [""] * largeur)[:largeur] for l in corps if any(l)]
    return (titre, entete, corps) if corps else None


def lignes_utiles(tableau, question, reponse):
    """Lignes du tableau qui répondent : celles de la référence demandée (« 210TY », « 254-286 »), sinon celles
    qui contiennent les nombres de la réponse ; à défaut, les premières."""
    corps = tableau[2]
    references = {r.lower() for r in re.findall(r"[A-Za-z]{0,3}\d{2,}(?:-\d{2,})?[A-Za-z]{0,2}\b", question)}
    trouvees = [l for l in corps if any(r in c.lower() for r in references for c in l)]
    if not trouvees:
        nombres = _nombres(CITATION.sub(" ", reponse))
        trouvees = [l for l in corps if nombres & _nombres(" ".join(l[1:]))]
        if len(trouvees) > 1:                     # la ligne utile : nommée par la réponse, sinon même valeur ET unité
            from rag.garde_fou import _present
            citees = valeurs_citees(reponse)

            def score(l):
                rang = "|" + "|".join(tableau[1]) + "|\n|" + "|".join(l) + "|"
                return (l[0].strip().lower() in reponse.lower(),
                        sum(_present(n, u, [rang]) for n, u in citees),
                        len(nombres & _nombres(" ".join(l[1:]))))
            meilleur = max(map(score, trouvees))
            trouvees = [l for l in trouvees if score(l) == meilleur]
    return (trouvees or corps)[:LIGNES_MAX], bool(trouvees)


def _tableau_html(tableau, lignes):
    titre, entete, corps = tableau
    tete = "".join(f"<th>{html.escape(c)}</th>" for c in entete)
    rangs = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in l) + "</tr>" for l in lignes)
    reste = len(corps) - len(lignes)
    note = f'<div class="note">{reste} autre{"s" if reste > 1 else ""} ligne{"s" if reste > 1 else ""} dans le manuel</div>' if reste > 0 else ""
    return ((f'<div class="titre-extrait">{html.escape(titre)}</div>' if titre else "")
            + f'<div class="tableau"><table><tr>{tete}</tr>{rangs}</table></div>{note}')


# ---------- Extrait en texte ----------
def _passage(texte, reponse, question):
    """Partie du passage (phrases entières) qui contient le plus de nombres et de mots de la réponse."""
    texte = " ".join(texte.split())
    if len(texte) <= TAILLE_EXTRAIT:
        return texte
    nombres = _nombres(CITATION.sub(" ", reponse))
    mots = set(re.findall(r"[a-zà-ÿ]{5,}", (reponse + " " + question).lower()))
    phrases = re.split(r"(?<=[.;:!?])\s+(?=[A-Z0-9•*])", texte)
    obligatoires = valeurs_citees(reponse)        # la fenêtre montre les valeurs de la réponse, si elle le peut

    def bloc(i):
        choisies, taille = [], 0
        for phrase in phrases[i:]:
            if choisies and taille + len(phrase) > TAILLE_EXTRAIT:
                break
            choisies.append(phrase)
            taille += len(phrase) + 1
        return " ".join(choisies)

    def score(i):
        b = bloc(i)
        return 3 * len(nombres & _nombres(b)) + sum(m in b.lower() for m in mots), -i
    departs = [i for i in range(len(phrases)) if obligatoires and montre_les_valeurs(bloc(i), reponse)]
    depart = max(departs or range(len(phrases)), key=score)
    extrait = re.sub(r"\s+(?:[a-z]|\d{1,2})\.$", "", bloc(depart))          # numéro de liste resté seul à la fin
    if len(extrait) > TAILLE_EXTRAIT * 1.5:
        extrait = extrait[:TAILLE_EXTRAIT].rsplit(" ", 1)[0] + " …"
    return ("… " if depart else "") + extrait


def _surligner(texte, reponse):
    """Les nombres de la réponse sont mis en évidence dans l'extrait, pour les comparer d'un coup d'œil."""
    nombres = {n for n in NOMBRE.findall(CITATION.sub(" ", reponse)) if len(n) >= 2}
    texte = html.escape(texte, quote=False)
    if not nombres:
        return texte
    motif = "|".join(re.escape(n) for n in sorted(nombres, key=len, reverse=True))
    return re.sub(rf"(?<![\d.,])({motif})(?![\d]|[.,]\d)", r"<mark>\1</mark>", texte)


def _texte_montre(source, question, reponse):
    """Texte de l'extrait tel qu'il est affiché (tableau : titre, en-têtes et lignes montrées)."""
    tableau = lire_tableau(source["texte"]) if source.get("type") == "tableau" else None
    if tableau:
        lignes = lignes_utiles(tableau, question, reponse)[0]
        return "\n".join([tableau[0], "|" + "|".join(tableau[1]) + "|", *("|" + "|".join(l) + "|" for l in lignes)])
    return _passage(source["texte"], reponse, question)


def origine_verifiee(reponse, question, sources, origine):
    """(extrait, vérifié) : l'extrait affiché doit contenir chaque valeur de la réponse. L'origine si elle la
    montre, sinon un autre extrait consulté qui la montre ; à défaut l'origine, signalée comme non vérifiée."""
    if not valeurs_citees(reponse):
        return origine, True
    for s in ([origine] if origine else []) + [s for s in sources if s is not origine]:
        if montre_les_valeurs(_texte_montre(s, question, reponse), reponse):
            return s, True
    return origine, False


def _bloc_extrait(source, question, reponse):
    tableau = lire_tableau(source["texte"]) if source.get("type") == "tableau" else None
    if tableau:
        return _tableau_html(tableau, lignes_utiles(tableau, question, reponse)[0])
    return f'<p class="citation-manuel">{_surligner(_passage(source["texte"], reponse, question), reponse)}</p>'


# ---------- Réponse rédigée par le modèle ----------
def _origine(reponse, sources):
    """Extrait d'où vient la réponse : le tableau recopié par le modèle, sinon le meilleur extrait cité."""
    recopiees = {tuple(_cellules(l)) for l in reponse.split("\n") if l.lstrip().startswith("|") and NOMBRE.search(l)}
    if len(recopiees) >= 2:
        communes = lambda s: len(recopiees & {tuple(l) for l in (lire_tableau(s["texte"]) or ("", [], []))[2]})
        meilleur = max(sources, key=communes)
        if communes(meilleur) >= 2:
            return meilleur
    citees = {citation(t) for m in CITATION.finditer(reponse) if (t := resoudre_citation(m.group(1), m.group(2), sources))}
    candidats = [s for s in sources if citation(s) in citees]
    nombres = _nombres(CITATION.sub(" ", reponse))
    if not candidats:                # aucune citation utilisable : l'extrait qui contient les nombres de la réponse
        candidats = [s for s in sources if nombres & _nombres(s["texte"])]
    if not candidats:
        return None
    return max(candidats, key=lambda s: (len(nombres & _nombres(s["texte"])), s.get("type") == "tableau"))


def _ligne_ecrite(tableau, ligne):
    """Une ligne de tableau écrite par le code : « D'après le tableau du manuel : Frame Size : 210TY · … »."""
    detail = " · ".join(f"{e} : **{c}**" if e else f"**{c}**" for e, c in zip(tableau[1], ligne) if c)
    return f"D'après le tableau du manuel : {detail}"


def _reponse_courte(reponse, question, origine):
    """Texte du modèle, sans citation (affichée à part) ni tableau recopié. Si le modèle n'a fait que recopier un
    tableau, la réponse est la ligne demandée, écrite par le code."""
    texte = CITATION.sub("", sans_titre_final(reponse))
    texte = "\n".join(l for l in texte.split("\n") if not l.lstrip().startswith("|"))
    texte = re.sub(r"[ \t]+([.,;:])", r"\1", re.sub(r"[ \t]{2,}", " ", texte))
    texte = re.sub(r"\n{3,}", "\n\n", texte).strip()
    if "|" in reponse and origine and (tableau := lire_tableau(origine["texte"])):
        lignes, trouvees = lignes_utiles(tableau, question, reponse)
        if trouvees and len(lignes) == 1:
            return _ligne_ecrite(tableau, lignes[0])
    return texte


def _volet(titre, contenu):
    return f"<details><summary>{html.escape(titre)}</summary>{contenu}</details>" if contenu else ""


def _autres_passages(sources, ecarte=None):
    blocs = []
    for s in sources:
        if s is ecarte:
            continue
        tableau = lire_tableau(s["texte"])
        if tableau:
            apercu = tableau[0] or " · ".join(c for c in tableau[1] if c)
        else:
            apercu = " ".join(s["texte"].split())
            apercu = apercu[:200].rsplit(" ", 1)[0] + " …" if len(apercu) > 200 else apercu
        blocs.append(f'<div class="passage"><span class="page">{html.escape(citation(s).strip("[]"))}</span> '
                     f'<em>{NOMS_TYPES.get(s.get("type"), "")}</em><p>{html.escape(apercu)}</p></div>')
    return blocs


def _technique(echange):
    durees = (f"recherche {echange['duree_recherche']} s · rédaction {echange['duree_redaction']} s"
              if "duree_recherche" in echange else f"{echange.get('duree', '?')} s")
    choix = f"{html.escape(echange['choix'])} · " if echange.get("choix") else ""
    return f'<p class="technique">{choix}{durees}</p>' + (_duree_html(echange["graphe"]) if echange.get("graphe") else "")


# ---------- Panne : problème, causes et vérifications, sécurité ----------
def _panne(reponse):
    """Met en page les lignes construites par le code (rag/agent.py, _depannage), sans changer le texte."""
    morceaux = []
    for ligne in reponse.split("\n"):
        nue = ligne.strip()
        if not nue:
            continue
        if nue.startswith("- "):
            cause, fleche, solution = nue[2:].partition("** → ")
            morceaux.append('<div class="cause">' + (_riche(cause + "**") + f'<div class="solution">{_riche(solution)}</div>'
                                                      if fleche else _riche(nue[2:])) + "</div>")
        elif nue.startswith("↳"):
            morceaux.append(f'<div class="original">{_riche(nue[1:].strip())}</div>')
        elif nue.startswith("⚠"):
            morceaux.append(f'<div class="securite">{_riche(nue)}</div>')
        elif nue.startswith("**Problème"):
            morceaux.append(f'<div class="probleme">{_riche(nue)}</div>')
        else:
            morceaux.append(f"<p>{_riche(nue)}</p>")
    return "".join(morceaux)


def _figure(echange):
    """Phrase d'une réponse avec figure. Choix incertain : la plus proche est montrée, sans la présenter comme sûre."""
    figures = echange.get("figures") or []
    if echange.get("figures_incertaines") and len(figures) > 1:
        titre = figures[0].get("titre_court") or figures[0].get("legende", "")[:80]
        return (f"La figure la plus proche de votre demande est **{titre}** {citation(figures[0])}. "
                "Si ce n'est pas la bonne, ouvrez «\u00a0Autres figures proches\u00a0» sous l'image.")
    return echange["reponse"]


# ---------- Question avec photo : ce que je vois, ce que dit le manuel, ce qui manque ----------
def _rubrique(titre, contenu, classe=""):
    return (f'<div class="rubrique {classe}"><div class="titre-bloc">{html.escape(titre)}</div>{contenu}</div>'
            if contenu else "")


def _liste(elements):
    return "<ul>" + "".join(f"<li>{_riche(e)}</li>" for e in elements) + "</ul>" if elements else ""


def _extrait_cite(cite, sources):
    """Source (pastille) et extrait d'une citation de la sortie structurée : la ligne du tableau citée."""
    s = next((x for x in sources if x.get("element_id") == cite.get("element_id")), None)
    if s is None:
        return ""
    pastille = f'<div class="meta"><span>Source</span><span class="page">{html.escape(citation(s).strip("[]"))}</span></div>'
    tableau = lire_tableau(s.get("texte", "")) if s.get("type") == "tableau" else None
    premiere = (cite.get("extrait") or "").split(" · ")[0].split(" : ")[-1].strip().lower()
    lignes = [l for l in (tableau[2] if tableau else []) if l and l[0].strip().lower() == premiere]
    if tableau and lignes:
        return pastille + _tableau_html(tableau, lignes)
    return pastille + f'<p class="citation-manuel">{html.escape(cite.get("extrait") or _passage(s.get("texte", ""), "", ""))}</p>'


def _parties_photo(echange):
    """(rubriques, détails) d'une réponse à une photo ou à un voyant écrit."""
    sortie, sources = echange["sortie"], echange.get("sources") or []
    question = sortie.get("clarification_question")
    texte = sortie["answer"].replace(question, "").strip() if question else sortie["answer"]
    if sortie["status"] == "answered":
        texte = re.sub(r"[ \t]+([.,;:])", r"\1", CITATION.sub("", texte)).strip()
    manuel = f"<p>{_riche(texte)}</p>" + "".join(_extrait_cite(c, sources) for c in sortie["citations"])
    manque = _liste(sortie["uncertainties"]) + (f'<p class="precision">{_riche("**" + question + "**")}</p>'
                                                if question else "")
    versions = sortie.get("versions") or {}
    detail = (_technique(echange) + '<p class="technique">Statut : ' + html.escape(sortie["status"])
              + " · modèles : " + html.escape(", ".join(f"{r} {v}" for r, v in (versions.get("modeles") or {}).items()))
              + " · prompts : " + html.escape(", ".join(f"{n} v{v}" for n, v in (versions.get("prompts") or {}).items()))
              + " · index : " + html.escape(str(versions.get("index", ""))) + "</p>")
    vu = "Ce que vous indiquez" if echange.get("type") == "voyant" else "Ce que je vois"
    return (_rubrique(vu, _liste(sortie["observations"])) + _rubrique("Ce que dit le manuel", manuel)
            + _rubrique("Ce qui manque", manque)), detail


def reponse_photo_html(echange):
    """Réponse à une question avec photo (la photo est affichée au-dessus par l'interface)."""
    rubriques, detail = _parties_photo(echange)
    return '<div class="r photo">' + _alerte_duree(echange) + rubriques + _volet("Détails", detail) + "</div>"


def _texte(valeur):
    return html.escape(" ".join(str(valeur or "").split()))


def _historique_html(h):
    if h["status"] != "ok":
        return f'<p>{_texte(h.get("message"))}</p>'
    lignes = []
    if h.get("interventions"):
        lignes.append("<p>Dernières interventions :</p><ul>" + "".join(
            f'<li>{_texte(i.get("date_intervention"))} · {_texte(i.get("type"))} · {_texte(i.get("resume"))}'
            f'{" (" + _texte(i.get("duree_h")) + " h)" if i.get("duree_h") is not None else ""}</li>'
            for i in h["interventions"]) + "</ul>")
    elif h.get("open_tickets") is None:
        lignes.append("<p>Aucune intervention enregistrée.</p>")
    if h.get("open_tickets") is not None:
        lignes.append("<p>Tickets ouverts :</p><ul>" + ("".join(
            f'<li>{_texte(t.get("ticket_id"))} · {_texte(t.get("titre"))} · {_texte(t.get("statut"))}</li>'
            for t in h["open_tickets"]) or "<li>aucun</li>") + "</ul>")
    lignes.append(f'<div class="note">Données du serveur de maintenance ({_texte(h["equipment_id"])}), '
                  "affichées telles quelles.</div>")
    return "".join(lignes)


DEBUT_BROUILLON, FIN_BROUILLON = "<!--brouillon-->", "<!--/brouillon-->"


def _contenu_brouillon(b):
    """Contenu exact qui sera envoyé au serveur MCP : équipement, titre, description (échappés, non reformatés)."""
    return (f'<div class="meta"><span>Équipement</span><span class="page">{html.escape(b["equipment_id"])}</span>'
            f'</div><p class="titre-ticket"><b>{html.escape(b["title"])}</b></p>'
            f'<div class="description-ticket">{html.escape(b["description"])}</div>')


def bloc_brouillon(vue):
    """Bloc du brouillon selon son statut (en attente, créé, refusé), entre deux marqueurs : l'interface le
    remplace après une modification, une approbation ou un refus. vue : brouillon, statut, ticket,
    creation_non_confirmee (rag/graphe.Workflow)."""
    b, statut, ticket = vue["brouillon"], vue.get("statut", "en_attente"), vue.get("ticket") or {}
    if statut == "cree":
        corps = (f'<p class="ticket-cree">Ticket <b>{html.escape(str(ticket.get("ticket_id")))}</b> créé par le '
                 "serveur de maintenance.</p>" + _contenu_brouillon(b))
        bloc = _rubrique("Ticket créé", corps, "brouillon cree")
    elif statut == "refuse":
        bloc = _rubrique("Brouillon refusé", "<p>Aucun ticket n'a été créé ; ce brouillon est clos.</p>"
                         + _contenu_brouillon(b), "brouillon refuse")
    elif statut == "clos":
        bloc = _rubrique("Brouillon clos", _contenu_brouillon(b), "brouillon")
    else:
        alerte = ('<div class="alerte">⚠ Création non confirmée par le serveur de maintenance : approuvez de nouveau '
                  "pour vérifier son résultat (même clé, aucun doublon possible).</div>"
                  if vue.get("creation_non_confirmee") else "")
        bloc = _rubrique("Brouillon de ticket – en attente de validation", alerte + _contenu_brouillon(b)
                         + '<div class="note">Aucun ticket n\'a été créé. Vérifiez ce contenu exact avant de '
                           "l'approuver.</div>", "brouillon")
    return DEBUT_BROUILLON + bloc + FIN_BROUILLON


def _duree_html(g):
    if not g:
        return ""
    respectee = "dépassée" if g["duree_depassee"] else "respectée"
    return (f'<p class="technique">Durée : {g["duree_s"]:.1f} s (limite {g["limite_duree_s"]:.0f} s {respectee}) · '
            f'appels au modèle : {g["appels_modele"]}/{g["limite_modele"]} · appels MCP : {len(g["appels_mcp"])}/'
            f'{g["limite_mcp"]} · étapes : {html.escape(" → ".join(g["etapes"]))}</p>')


def _alerte_duree(echange):
    """Avertissement visible (hors du volet) si la limite de 60 s est dépassée."""
    g = echange.get("graphe") or {}
    if not g.get("duree_depassee"):
        return ""
    return (f'<div class="alerte">⚠ Réponse obtenue en {g["duree_s"]:.1f} s : au-delà de la limite de '
            f'{g["limite_duree_s"]:.0f} s.</div>')


def _sans_cadre(bloc):
    """Contenu d'un bloc « <div class="r">…</div> », pour le placer dans une rubrique de même largeur."""
    debut, fin = '<div class="r">', "</div>"
    return bloc[len(debut):-len(fin)] if bloc.startswith(debut) and bloc.endswith(fin) else bloc


def reponse_html(echange):
    """Bloc HTML complet d'une réponse ; réponse du graphe : manuel, historique, brouillon, puis « Détails »."""
    sortie = echange.get("sortie") or {}
    h, b = sortie.get("equipment_history"), sortie.get("proposed_action")
    if echange.get("type") in ("photo", "voyant") and sortie and not (h or b):
        return reponse_photo_html(echange)
    if not (h or b):                                    # question documentaire : affichage habituel
        bloc = _reponse_documentaire_html(echange)
        alerte = _alerte_duree(echange)
        return bloc.replace('<div class="r">', '<div class="r">' + alerte, 1) if alerte else bloc
    blocs, detail = [], _technique(echange)
    if echange.get("type") in ("photo", "voyant") and sortie:
        rubriques, detail = _parties_photo(echange)    # mêmes rubriques, sans cadre imbriqué
        blocs.append(rubriques)
    elif echange.get("type") != "historique":
        blocs.append(_rubrique("Ce que dit le manuel", _sans_cadre(_reponse_documentaire_html(echange))))
    if h:
        blocs.append(_rubrique("Historique de l'équipement", _historique_html(h)))
        if h.get("ticket_note"):
            blocs.append(_rubrique("Brouillon de ticket", f'<p>{_texte(h["ticket_note"])}</p>'))
    if b:
        blocs.append(bloc_brouillon({"brouillon": b, "statut": "en_attente"}))
    return ('<div class="r graphe">' + _alerte_duree(echange) + "".join(blocs) + _volet("Détails", detail)
            + "</div>")


def _reponse_documentaire_html(echange):
    """Bloc HTML complet d'une réponse documentaire."""
    if echange.get("type") in ("photo", "voyant") and echange.get("sortie"):
        return reponse_photo_html(echange)
    reponse, question, sources = echange["reponse"], echange["question"], echange.get("sources") or []
    type_ = echange.get("type")
    if type_ in TYPES_CONSTRUITS or not sources or re.fullmatch(r"\s*Je ne trouve pas[^.]*\.?\s*", reponse):
        corps = {"panne": _panne(reponse), "figure": f"<p>{_riche(_figure(echange))}</p>"}.get(
            type_, f"<p>{_riche(reponse)}</p>")
        return f'<div class="r"><div class="txt">{corps}</div>{_volet("Détails", _technique(echange))}</div>'

    origine = _origine(reponse, sources)
    direct, verifiee = echange.get("extrait_direct"), True
    if direct:                      # rédaction refusée par le contrôle des valeurs : passage du manuel seul
        # même page : le tableau qui contient la référence demandée (« 210TY ») plutôt que le texte aplati
        for s in sources:
            t = origine and s.get("type") == "tableau" and citation(s) == citation(origine) and lire_tableau(s["texte"])
            if t and lignes_utiles(t, question, question)[1]:
                origine = s
                break
        cite = re.search(r"«(.*)»", reponse, flags=re.DOTALL)
        tableau = origine and origine.get("type") == "tableau" and lire_tableau(origine["texte"])
        texte = "Je n'ai pas pu vérifier une réponse rédigée. Voici le passage du manuel qui correspond à votre question."
        if tableau:                  # une seule ligne correspond à la référence demandée : elle est écrite par le code
            lignes, trouvees = lignes_utiles(tableau, question, question)
            if trouvees and len(lignes) == 1:
                texte = _ligne_ecrite(tableau, lignes[0])
        extrait = (_bloc_extrait(origine, question, question) if tableau else
                   f'<p class="citation-manuel">{html.escape(" ".join((cite.group(1) if cite else reponse).split()))}</p>')
    else:
        texte = _reponse_courte(reponse, question, origine) or "Voici le passage du manuel qui répond à votre question."
        origine, verifiee = origine_verifiee(reponse, question, sources, origine)
        extrait = _bloc_extrait(origine, question, reponse) if origine else ""
    alerte = echange.get("avertissement")
    bandeau = f'<div class="alerte">⚠ {html.escape(alerte)}</div>' if alerte else ""
    non_verifiee = not direct and not verifiee
    if non_verifiee:
        bandeau += ('<div class="alerte">⚠ La valeur de la réponse ne figure pas dans l\'extrait du manuel : elle '
                    "n'est pas vérifiée.</div>")
    citees = [citation(origine)] if origine else []
    if not direct and "|" not in reponse:
        connues = {citation(s) for s in sources}
        citees += [c for m in CITATION.finditer(reponse)
                   if (t := resoudre_citation(m.group(1), m.group(2), sources)) and (c := citation(t)) in connues]
    pastilles = "".join(f'<span class="page">{html.escape(c.strip("[]"))}</span>' for c in dict.fromkeys(citees))
    ligne_source = f'<div class="meta"><span>Source</span>{pastilles}</div>' if pastilles else ""
    bloc = (f'<div class="extrait"><div class="titre-bloc">Extrait du manuel</div>{extrait}</div>'
            + ("" if direct or non_verifiee or echange.get("sans_modele") else
               '<div class="note">Réponse générée automatiquement : vérifiez la valeur dans '
               "l'extrait du manuel.</div>") if extrait else "")
    autres = _autres_passages(sources, origine)
    volet = _volet(f"Autres passages consultés ({len(autres)})" if autres else "Détails",
                   "".join(autres) + _technique(echange))
    return f'<div class="r">{bandeau}<div class="txt"><p>{_riche(texte)}</p></div>{ligne_source}{bloc}{volet}</div>'
