"""Test de l'extraction : affiche les tableaux et figures trouvés dans un PDF.

Usage : python test_extraction.py [chemin_du_pdf]   (par défaut data/pdf/MN403.pdf)
"""
import sys

from rag.config import DOSSIER_PDF
from rag.extraction import extraire_tout

chemin = sys.argv[1] if len(sys.argv) > 1 else DOSSIER_PDF / "MN403.pdf"
contenu = extraire_tout(chemin)
for d in sorted(contenu["tableaux"] + contenu["images"], key=lambda d: d.metadata["page"]):
    m = d.metadata
    print(f"p.{m['page']:<3} {m['type']:<8} {m['legende'] or '(sans légende)'}  ->  {m.get('chemin_image', '-')}")
