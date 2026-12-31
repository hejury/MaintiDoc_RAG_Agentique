"""Liens des fichiers Markdown : fichier cible présent et ancre existante (scripts/verifier_liens.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import verifier_liens  # noqa: E402


def test_ancre_comme_github():
    assert verifier_liens.ancre("8. Tâche 4 : second passage") == "8-tâche-4--second-passage"
    assert verifier_liens.ancre("Corpus : 32 documents (5 réels, 27 fictifs)") == "corpus--32-documents-5-réels-27-fictifs"


def test_lien_casse_detecte(tmp_path):
    page = tmp_path / "page.md"
    page.write_text("# Titre\n\n[bon](#titre) [ancre](#absente) [fichier](absent.md)\n", encoding="utf-8")
    raisons = [r for _, _, r in verifier_liens.liens_casses([page])]
    assert raisons == ["ancre absente", "fichier absent"]


def test_aucun_lien_casse_dans_le_depot():
    assert verifier_liens.liens_casses() == []
