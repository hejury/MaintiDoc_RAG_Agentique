"""Test de l'extraction : affiche les tableaux et figures trouvés dans chaque PDF.

Usage : python test_extraction.py [pdf1 pdf2 ...]   (par défaut les 4 manuels et l'article « Attention »)
"""
import sys
from pathlib import Path

from rag.config import DOSSIER_PDF
from rag.extraction import extraire_tout

MANUELS = ["MN403.pdf", "MN408.pdf", "MN414_0224.pdf", "f00637-frame-mounted-centrfugal-pump-iom.pdf",
           "attention_is_all_you_need.pdf"]

for chemin in sys.argv[1:] or [DOSSIER_PDF / nom for nom in MANUELS if (DOSSIER_PDF / nom).exists()]:
    contenu = extraire_tout(chemin)
    tableaux, figures = contenu["tableaux"], contenu["images"]
    print(f"\n=== {Path(chemin).name} : {len(contenu['texte'])} pages, "
          f"{len(tableaux)} tableaux, {len(figures)} figures ===")
    for d in sorted(tableaux + figures, key=lambda d: d.metadata["page"]):
        m = d.metadata
        alerte = "/!\\ FIGURE SANS LÉGENDE" if m["type"] == "image" else "(tableau sans légende)"
        fichier = Path(m["chemin_image"]).name if "chemin_image" in m else ""
        auto = "  [légende auto]" if m.get("legende_auto") else ""
        print(f"p.{m['page']:<3} {m['type']:<8} {m['legende'] or alerte}  {fichier}{auto}")
    print(f"Figures sans légende : {sum(not d.metadata['legende'] for d in figures)}"
          f" | légendes de secours : {sum(d.metadata.get('legende_auto', False) for d in figures)}")
