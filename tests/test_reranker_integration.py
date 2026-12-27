"""Intégration du reranker dans la recherche (rag/reranker.py), sans base ni vrai modèle : faux modèle à scores."""
import pytest
import torch

from rag import config, modeles, reranker


def _resultats(n):
    return [{"texte": f"passage {i}", "element_id": f"e{i}", "source": "PMP301_v1.pdf", "type": "texte",
             "section": "3 Maintenance"} for i in range(n)]


class _Tokenizer:
    def __init__(self):
        self.vus = []

    def __call__(self, requetes, textes, **_):
        self.vus += textes
        return {"ids": torch.tensor([[int(t.rsplit(" ", 1)[1])] for t in textes])}


class _Modele:
    def __init__(self, echec=False):
        self.echec = echec

    def __call__(self, ids):
        if self.echec:
            raise RuntimeError("modèle abîmé")
        return type("S", (), {"logits": ids.float()})()          # score = numéro du passage


@pytest.fixture(autouse=True)
def etat_propre(monkeypatch):
    reranker._scores.clear()
    reranker._echecs.clear()
    monkeypatch.setattr(reranker, "_etat", {"nom": None, "modele": None, "tokenizer": None, "longueur": 512})
    yield
    reranker._scores.clear()
    reranker._echecs.clear()


def _faux(monkeypatch, echec=False):
    tok = _Tokenizer()
    etat = {"nom": "adapte", "modele": _Modele(echec), "tokenizer": tok, "longueur": 512}
    monkeypatch.setattr(reranker, "charger", lambda choix=None: etat)
    return tok


@pytest.mark.parametrize("valeur, attendu", [("adapte", "adapte"), ("Adapté", "adapte"), (" ORIGINE ", "origine"),
                                             ("aucun", "aucun"), ("oui", "aucun"), ("", "aucun")])
def test_reglage(monkeypatch, valeur, attendu):
    monkeypatch.setattr(config, "RERANKER", valeur)
    assert reranker.reglage() == attendu


def test_modele_absent_la_recherche_continue(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RERANKER", "adapte")
    monkeypatch.setattr(config, "RERANKER_DOSSIER", tmp_path)
    resultats = _resultats(25)
    assert reranker.reclasser("question", resultats) == resultats
    assert reranker.charger() is None and reranker.version() == "aucun"


def test_reclasse_les_20_premiers_avec_la_ligne_de_contexte(monkeypatch):
    tok = _faux(monkeypatch)
    resultats = _resultats(25)
    sortie = reranker.reclasser("question", resultats)
    assert [r["element_id"] for r in sortie[:20]] == [f"e{i}" for i in range(19, -1, -1)]
    assert sortie[20:] == resultats[20:]                       # au-delà des 20 candidats : ordre inchangé
    assert len(tok.vus) == 20 and all(t.startswith("Reference: PMP301 | ") for t in tok.vus)


def test_echec_du_modele_ordre_d_origine(monkeypatch):
    _faux(monkeypatch, echec=True)
    resultats = _resultats(5)
    assert reranker.reclasser("question", resultats) == resultats


def test_scores_en_cache(monkeypatch):
    tok = _faux(monkeypatch)
    reranker.reclasser("question", _resultats(5))
    reranker.reclasser("question", _resultats(5))
    assert len(tok.vus) == 5                                   # deuxième appel : aucun passage recalculé


def test_clip_et_reranker_jamais_ensemble(monkeypatch, tmp_path):
    """Charger le reranker libère CLIP d'abord (même si le chargement échoue ensuite)."""
    appels = []
    monkeypatch.setattr(modeles, "liberer_clip", lambda: appels.append("clip libéré"))
    monkeypatch.setattr(config, "RERANKER", "adapte")
    monkeypatch.setattr(config, "RERANKER_DOSSIER", tmp_path)
    reranker.charger()
    assert appels == ["clip libéré"]
