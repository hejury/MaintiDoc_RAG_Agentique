"""Indexer tous les PDF de data/pdf/ sans effacer les manuels déjà indexés.

Usage :
    python indexer_tout.py                     # indexe les PDF pas encore indexés
    python indexer_tout.py --forcer            # réindexe aussi ceux déjà présents
    python indexer_tout.py MN403.pdf           # seulement certains PDF de data/pdf/
    python indexer_tout.py --sans-description  # sans le modèle vision (beaucoup plus rapide)

Les descriptions d'images déjà faites (data/descriptions.json) sont reprises : après une
interruption, relancer la commande reprend là où elle s'était arrêtée.
"""
import argparse
import sys
import time

from rag.config import DOSSIER_PDF
from rag.indexation import indexer_pdf, manuels_indexes


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdfs", nargs="*", help="noms de PDF de data/pdf/ (par défaut : tous)")
    parser.add_argument("--forcer", action="store_true", help="réindexer les PDF déjà indexés")
    parser.add_argument("--sans-description", action="store_true", help="ne pas décrire les images")
    args = parser.parse_args()

    tous = sorted(DOSSIER_PDF.glob("*.pdf"))
    pdfs = [p for p in tous if not args.pdfs or p.name in args.pdfs]
    inconnus = set(args.pdfs) - {p.name for p in tous}
    if inconnus:
        sys.exit(f"Introuvables dans {DOSSIER_PDF} : {', '.join(sorted(inconnus))}")

    deja = manuels_indexes("responsable")              # script d'administration : tous les documents
    debut, bilan = time.time(), []
    for numero, pdf in enumerate(pdfs, start=1):
        print(f"\n[{numero}/{len(pdfs)}] {pdf.name}")
        if pdf.name in deja and not args.forcer:
            print(f"  déjà indexé {deja[pdf.name]} : ignoré (--forcer pour le refaire)")
            bilan.append((pdf.name, "ignoré", 0))
            continue
        compte = indexer_pdf(pdf, decrire=not args.sans_description, progression=lambda m: print(f"  {m}"))
        bilan.append((pdf.name, f"{compte['passages']} passages, {compte['tableaux']} tableaux, "
                                f"{compte['images']} images", compte["duree"]))

    print(f"\nBilan ({round(time.time() - debut, 1)} s au total) :")
    for nom, resultat, duree in bilan:
        print(f"  {nom:<50} {resultat}" + (f"  ({duree} s)" if duree else ""))


if __name__ == "__main__":
    main()
