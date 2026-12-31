"""Vérifie les liens des fichiers Markdown versionnés : fichier cible présent et ancre existante.

    uv run python scripts/verifier_liens.py            # liste les liens cassés ; code de sortie 1 s'il y en a

Les liens vers le web (http, https, mailto) ne sont pas suivis. Une ancre est comparée aux titres du fichier cible,
transformés comme le fait GitHub : minuscules, ponctuation retirée, espaces remplacés par des tirets, suffixe -1, -2…
pour un titre répété. Les blocs de code sont ignorés.
"""
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

RACINE = Path(__file__).resolve().parent.parent
LIEN = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
TITRE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
ANCRE_HTML = re.compile(r"<a\s+(?:name|id)=\"([^\"]+)\"")


def sans_code(texte):
    """Retire les blocs ``` et le code en ligne, où un crochet n'est pas un lien."""
    lignes, dans_bloc = [], False
    for ligne in texte.split("\n"):
        if ligne.lstrip().startswith("```"):
            dans_bloc = not dans_bloc
            lignes.append("")
            continue
        lignes.append("" if dans_bloc else re.sub(r"`[^`]*`", "", ligne))
    return lignes


def ancre(titre):
    """Ancre GitHub d'un titre Markdown."""
    titre = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", titre)       # lien : son texte seulement
    titre = re.sub(r"<[^>]+>", "", titre).replace("`", "")
    titre = unicodedata.normalize("NFC", titre).strip().lower()
    titre = "".join(c for c in titre if c.isalnum() or c in " -_")
    return titre.replace(" ", "-")


def ancres(fichier, cache={}):
    if fichier not in cache:
        vues, resultat = {}, set()
        for ligne in sans_code(fichier.read_text(encoding="utf-8")):
            resultat.update(ANCRE_HTML.findall(ligne))
            m = TITRE.match(ligne)
            if m:
                a = ancre(m.group(2))
                n = vues.get(a, 0)
                resultat.add(a if n == 0 else f"{a}-{n}")
                vues[a] = n + 1
        cache[fichier] = resultat
    return cache[fichier]


def fichiers_markdown():
    sortie = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "*.md"],
                            cwd=RACINE, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return [RACINE / f for f in sortie.split("\n") if f]


def liens_casses(fichiers=None):
    casses = []
    for fichier in fichiers or fichiers_markdown():
        for numero, ligne in enumerate(sans_code(fichier.read_text(encoding="utf-8")), 1):
            for cible in LIEN.findall(ligne):
                if re.match(r"(https?|mailto):", cible):
                    continue
                chemin, _, fragment = unquote(cible).partition("#")
                cible_fichier = (fichier.parent / chemin).resolve() if chemin else fichier
                nom = fichier.relative_to(RACINE).as_posix() if fichier.is_relative_to(RACINE) else fichier.name
                endroit = f"{nom}:{numero}"
                if not cible_fichier.exists():
                    casses.append((endroit, cible, "fichier absent"))
                elif fragment and cible_fichier.suffix == ".md" and fragment not in ancres(cible_fichier):
                    casses.append((endroit, cible, "ancre absente"))
    return casses


if __name__ == "__main__":
    casses = liens_casses()
    for endroit, cible, raison in casses:
        print(f"{endroit}  {cible}  ({raison})")
    print(f"{len(casses)} lien(s) cassé(s) dans {len(fichiers_markdown())} fichiers Markdown")
    sys.exit(1 if casses else 0)
