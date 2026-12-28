"""Page de relecture humaine des cas « à relire » de l'évaluation (étape 4, tâche 4).

    uv run python scripts/relecture.py

Écrit relecture_humaine.html à la racine du projet. Ce fichier est ignoré par git : il contient le texte des
manuels, dont les manuels réels ABB et Pentair. Pour chaque cas, la page montre la question, la réponse complète,
le résultat attendu et sa vérification, puis les extraits des pages citées et de la page attendue. Trois boutons
« juste », « partiel », « faux » et un commentaire sont proposés ; « Télécharger le CSV » enregistre les choix. Aucun
verdict humain n'est rempli à l'avance ; le verdict du programme est replié, pour ne pas orienter la lecture.
"""
import html
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "scripts"))

import evaluer as E  # noqa: E402

SORTIE = RACINE / "relecture_humaine.html"
JEUX = [("premier passage", E.SCENARIOS, E.RESULTATS), ("second passage", *E.JEUX["second"]),
        ("complémentaires", *E.JEUX["complementaires"])]


def extraits(document_id, page, limite=2):
    from sqlalchemy import text
    from rag.documents import documents, sans_contexte
    from rag.indexation import _moteur
    fichiers = [f for f, d in documents().items() if d["document_id"] == document_id] or [f"{document_id}.pdf"]
    with _moteur().connect() as c:
        lignes = c.execute(text("SELECT text FROM data_chunks WHERE metadata_->>'source' = ANY(:f) AND "
                                "(metadata_->>'page')::int = :p ORDER BY length(text) DESC LIMIT :l"),
                           {"f": fichiers, "p": int(page), "l": limite}).scalars().all()
    return [sans_contexte(t)[:1500] for t in lignes]


def cas():
    consignes = E.textes_consignes()
    for nom, fichier_scen, fichier_res in JEUX:
        if not fichier_res.exists():
            continue
        scenarios = {s["id"]: s for s in json.loads(fichier_scen.read_text(encoding="utf-8"))["scenarios"]}
        for i, l in E.deja_faits(fichier_res).items():
            l = E.rejuger(l, scenarios[i], consignes)
            if l["a_relire"]:
                yield nom, scenarios[i], l


def bloc(n, nom, s, l):
    e, a = s["entree"], s["attendu"]
    citees = []
    for src in l.get("sources") or []:
        doc, _, page = src.partition(" p. ")
        if page.isdigit() and (doc, page) not in citees:
            citees.append((doc, page))
    attendues = [(Path(d).stem, str(p)) for d in a.get("document") or [] for p in a.get("pages") or []]
    passages = ""
    for titre, liste in (("Pages citées par la réponse", citees[:3]), ("Page attendue", attendues[:2])):
        for doc, page in liste:
            for t in extraits(doc, page):
                passages += (f"<div class='extrait'><b>{html.escape(titre)} : {html.escape(doc)}, p. {page}</b>"
                             f"<pre>{html.escape(t)}</pre></div>")
    question = e.get("question") or json.dumps(e, ensure_ascii=False)
    cle = f"{nom}|{s['id']}"
    return f"""
<section data-cle="{html.escape(cle)}" data-id="{html.escape(s['id'])}" data-jeu="{html.escape(nom)}"
         data-programme="{html.escape(l['verdict'])}">
 <h2>{n}. {html.escape(s['id'])} <small>({html.escape(nom)}, {html.escape(s['type'])}, compte {html.escape(str(s['compte']))})</small></h2>
 <p><b>Question :</b> {html.escape(question)}</p>
 <p><b>Réponse :</b></p><pre>{html.escape(str(l.get('reponse') or '(aucune)'))}</pre>
 <p><b>Sources de la réponse :</b> {html.escape(', '.join(l.get('sources') or []) or 'aucune')}</p>
 <p><b>Attendu :</b> <code>{html.escape(json.dumps(a, ensure_ascii=False))}</code></p>
 <p><b>Vérification de l'attente :</b> {html.escape(s.get('verification', ''))}</p>
 <p><b>Pourquoi à relire :</b> {html.escape('; '.join(l['a_relire']))}</p>
 {passages or '<p><i>Aucun extrait de page à montrer.</i></p>'}
 <details><summary>Verdict du programme (replié)</summary><p>{html.escape(l['verdict'])} — contrôles :
 {html.escape(json.dumps(l['controles'], ensure_ascii=False))}</p></details>
 <p class="choix"><b>Votre verdict :</b>
  <label><input type="radio" name="v{n}" value="juste"> juste</label>
  <label><input type="radio" name="v{n}" value="partiel"> partiel</label>
  <label><input type="radio" name="v{n}" value="faux"> faux</label>
  <input type="text" class="commentaire" placeholder="commentaire (facultatif)" size="60"></p>
</section>"""


def main():
    tous = list(cas())
    corps = "\n".join(bloc(n, nom, s, l) for n, (nom, s, l) in enumerate(tous, start=1))
    SORTIE.write_text(f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><title>Relecture humaine — évaluation MaintiDoc</title>
<style>
 body {{ font-family: system-ui, sans-serif; max-width: 980px; margin: 2em auto; line-height: 1.4; color: #222; }}
 section {{ border: 1px solid #bbb; border-radius: 6px; padding: .8em 1.2em; margin: 1.2em 0; }}
 pre {{ white-space: pre-wrap; background: #f5f5f5; padding: .6em; border-radius: 4px; }}
 .extrait pre {{ background: #eef4fb; }} .choix label {{ margin-right: 1.2em; }}
 #barre {{ position: sticky; top: 0; background: white; padding: .6em 0; border-bottom: 1px solid #ccc; }}
</style></head><body>
<h1>Relecture humaine des cas « à relire »</h1>
<p>{len(tous)} cas jugés par programme comme incertains. Lisez la question, la réponse, l'attente et les extraits du
manuel, puis choisissez un verdict. Rien n'est rempli à l'avance. Les choix restent dans ce navigateur
(localStorage) ; « Télécharger le CSV » les enregistre dans un fichier.</p>
<div id="barre"><button id="csv">Télécharger le CSV</button> <span id="compte"></span></div>
{corps}
<script>
const sections = [...document.querySelectorAll('section')];
const cle = s => 'relecture:' + s.dataset.cle;
function compter() {{
  const n = sections.filter(s => s.querySelector('input[type=radio]:checked')).length;
  document.getElementById('compte').textContent = n + ' / ' + sections.length + ' cas relus';
}}
sections.forEach(s => {{
  const garde = JSON.parse(localStorage.getItem(cle(s)) || '{{}}');
  if (garde.verdict) s.querySelector(`input[value="${{garde.verdict}}"]`).checked = true;
  if (garde.commentaire) s.querySelector('.commentaire').value = garde.commentaire;
  s.addEventListener('change', () => {{
    const v = s.querySelector('input[type=radio]:checked');
    localStorage.setItem(cle(s), JSON.stringify({{verdict: v ? v.value : '',
                                                  commentaire: s.querySelector('.commentaire').value}}));
    compter();
  }});
}});
compter();
const champ = t => '"' + String(t).replaceAll('"', '""') + '"';
document.getElementById('csv').onclick = () => {{
  const lignes = [['id', 'jeu', 'verdict_programme', 'verdict_humain', 'commentaire'].join(';')];
  sections.forEach(s => {{
    const v = s.querySelector('input[type=radio]:checked');
    lignes.push([s.dataset.id, s.dataset.jeu, s.dataset.programme, v ? v.value : '',
                 s.querySelector('.commentaire').value].map(champ).join(';'));
  }});
  const lien = document.createElement('a');
  lien.href = URL.createObjectURL(new Blob(['\\ufeff' + lignes.join('\\n')], {{type: 'text/csv;charset=utf-8'}}));
  lien.download = 'relecture_humaine.csv';
  lien.click();
}};
</script></body></html>""", encoding="utf-8")
    print(f"{SORTIE.name} : {len(tous)} cas")


if __name__ == "__main__":
    main()
