# MaintiDoc — Rapport comparatif du reranker (livrable L2.5)

Étape 2, tâche 4. Ce rapport compare trois façons de classer les passages trouvés par la recherche : **sans
reranker** (recherche hybride actuelle), **reranker d'origine** (modèle multilingue public, sans adaptation) et
**reranker adapté** (le même modèle, adapté sur le jeu de données MaintiDoc). Fichiers : mesures brutes
[resultats_reranker.json](resultats_reranker.json), jeu de données [jeu_de_donnees.md](jeu_de_donnees.md), notebook
[04_reranker_colab.ipynb](../notebooks/04_reranker_colab.ipynb), intégration `rag/reranker.py`.

**En bref.** Sur le test (documents fictifs), le reranker adapté améliore nettement le nDCG@5 (0,743 → 0,829) ;
le gain de MRR@10 (0,902 → 0,948) n'est pas démontré, car les intervalles se chevauchent. Sur les vrais manuels, il
ne dégrade pas les moyennes (MRR@10 0,720 → 0,814), mais le modèle d'origine y fait un peu mieux. Sur 12 réponses
finales, 7 justes avec le reranker adapté contre 5 sans. **Décision : reranker adapté activé par défaut**
(`MAINTIDOC_RERANKER=adapte`), au prix d'environ 0,9 Go de RAM et 10 s par recherche sur ce PC.

## 1. Méthode

- **Recherche actuelle** (inchangée) : recherche vectorielle (nomic-embed-text) et plein texte PostgreSQL,
  fusionnées par RRF, avec le filtre d'accès du profil dans chaque requête SQL.
- **Reranker** : un cross-encoder lit chaque couple (question de l'utilisateur, passage) et lui donne un score ; les
  **20 premiers candidats** de la recherche sont reclassés par ce score. Chaque passage est précédé de sa ligne
  « Reference | Version | Equipment | Section » (`rag/documents.passage_complet`), à l'entraînement comme dans
  l'application.
- **Modèle de départ** : `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`, révision
  `1427fd652930e4ba29e8149678df786c240d8825`, 118 millions de paramètres, licence Apache-2.0. Il a été entraîné sur
  mMARCO, traduction de MS MARCO, dont les données sont réservées à un usage non commercial : à vérifier avant tout
  usage commercial.
- **Jeu de données** : 1 101 exemples des 27 manuels fictifs (aucun texte d'ABB ou de Pentair), séparés par
  équipement : entraînement 783, validation 158, test 160 (voir [jeu_de_donnees.md](jeu_de_donnees.md)).
- **Entraînement** (Google Colab, GPU Tesla T4) : 3 915 paires (positif, négatif difficile et 3 négatifs pris dans
  les documents d'entraînement), perte BCE, AdamW, lot 16, longueur maximale 512, graine 2026. Taux d'apprentissage
  essayés : 1e-5, 2e-5, 3e-5 ; arrêt dès qu'une époque n'améliore pas le nDCG@5 de validation. Retenu : **3e-5,
  1 époque** (environ 65 s par époque). Versions : Python 3.13.18, torch 2.14.1+cu130, transformers 5.27.1 ; données
  lues au commit `99ea3bc` avec l'empreinte SHA-256 de chaque fichier (`versions.json` du zip).
- **Mesures** : sur les **mêmes 20 candidats** pour les trois systèmes, **nDCG@5** (les bons passages sont-ils dans
  les 5 premiers, et tôt ?) et **MRR@10** (1 / rang du premier bon passage, 0 s'il est au-delà du 10e). Intervalle de
  confiance à 95 % par bootstrap sur les questions (2 000 tirages). Réglages choisis sur la validation ; **le test
  a été mesuré une fois par lancement, donc deux fois au total**, à la fin de chaque lancement.
- **Deux lancements.** Le notebook a été lancé deux fois avec les mêmes réglages, car les fichiers de la première
  session Colab ont été perdus. Seul le JSON des résultats du premier lancement a été gardé ; le modèle intégré est
  celui du second. Les deux lancements ne donnent pas exactement les mêmes chiffres (calcul sur GPU non
  déterministe) et n'ont pas retenu le même taux : l'écart de validation qui a décidé du choix (0,002 à 0,005) est
  plus petit que la variation d'un lancement à l'autre.

| Lancement | Taux retenu | nDCG@5 validation | nDCG@5 test [IC 95 %] | MRR@10 test [IC 95 %] |
|---|---|---|---|---|
| 1er (fichier du 26 décembre ; modèle perdu) | 1e-5 | 0,926 | 0,847 [0,815 ; 0,878] | 0,925 [0,891 ; 0,957] |
| 2e (27 décembre ; modèle intégré) | 3e-5 | 0,928 | 0,829 [0,795 ; 0,861] | 0,948 [0,917 ; 0,975] |

Les chiffres ci-dessous sont ceux du second lancement.

## 2. Résultats sur le test (documents fictifs, 160 questions)

| Système | Questions | nDCG@5 [IC 95 %] | MRR@10 [IC 95 %] |
|---|---:|---|---|
| Sans reranker | 160 | 0,743 [0,702 ; 0,783] | 0,902 [0,863 ; 0,939] |
| Reranker d'origine | 160 | 0,792 [0,757 ; 0,826] | 0,883 [0,843 ; 0,923] |
| Reranker adapté | 160 | 0,829 [0,795 ; 0,861] | 0,948 [0,917 ; 0,975] |

- **nDCG@5** : 0,743 → 0,829 avec le reranker adapté ; les intervalles ne se chevauchent pas. Les bons passages
  remontent dans les 5 premiers.
- **MRR@10** : 0,902 → 0,948. **Le gain de MRR@10 n'est pas démontré, car les intervalles se chevauchent**
  ([0,863 ; 0,939] et [0,917 ; 0,975]). Le premier bon passage était déjà presque toujours en tête.
- Le reranker d'origine améliore le nDCG@5 (0,792) mais pas le MRR@10 (0,883, un peu plus bas que sans reranker).
- Le chevauchement des intervalles est un critère prudent : une comparaison appariée (mêmes questions) serait plus
  sensible ; elle n'a pas été faite.

Validation (158 questions, a servi à choisir les réglages, donc optimiste) :

| Système | nDCG@5 [IC 95 %] | MRR@10 [IC 95 %] |
|---|---|---|
| Sans reranker | 0,821 [0,787 ; 0,855] | 0,906 [0,871 ; 0,939] |
| Reranker d'origine | 0,842 [0,805 ; 0,876] | 0,911 [0,873 ; 0,944] |
| Reranker adapté | 0,928 [0,903 ; 0,950] | 0,975 [0,952 ; 0,992] |

## 3. Résultats par type de question (test)

nDCG@5 [IC 95 %] :

| Type | Questions | Sans | Origine | Adapté |
|---|---:|---|---|---|
| alarme | 26 | 0,777 [0,709 ; 0,849] | 0,848 [0,780 ; 0,916] | 0,770 [0,710 ; 0,830] |
| entretien | 22 | 0,840 [0,740 ; 0,921] | 0,921 [0,874 ; 0,961] | 0,965 [0,933 ; 0,994] |
| panne | 21 | 0,638 [0,572 ; 0,699] | 0,550 [0,456 ; 0,647] | 0,601 [0,482 ; 0,706] |
| procédure | 21 | 0,782 [0,646 ; 0,903] | 0,714 [0,594 ; 0,828] | 0,834 [0,744 ; 0,915] |
| sécurité | 21 | 0,811 [0,685 ; 0,923] | 0,971 [0,912 ; 1,000] | 0,987 [0,960 ; 1,000] |
| valeur | 24 | 0,712 [0,591 ; 0,818] | 0,710 [0,647 ; 0,773] | 0,857 [0,788 ; 0,923] |
| voyant | 25 | 0,653 [0,556 ; 0,749] | 0,820 [0,722 ; 0,898] | 0,796 [0,697 ; 0,878] |

MRR@10 [IC 95 %] :

| Type | Questions | Sans | Origine | Adapté |
|---|---:|---|---|---|
| alarme | 26 | 1,000 [1,000 ; 1,000] | 0,955 [0,885 ; 1,000] | 1,000 [1,000 ; 1,000] |
| entretien | 22 | 0,886 [0,773 ; 0,977] | 1,000 [1,000 ; 1,000] | 1,000 [1,000 ; 1,000] |
| panne | 21 | 0,881 [0,762 ; 0,976] | 0,648 [0,511 ; 0,786] | 0,778 [0,619 ; 0,921] |
| procédure | 21 | 0,881 [0,762 ; 0,976] | 0,696 [0,544 ; 0,845] | 0,873 [0,770 ; 0,952] |
| sécurité | 21 | 0,762 [0,619 ; 0,897] | 0,976 [0,929 ; 1,000] | 1,000 [1,000 ; 1,000] |
| valeur | 24 | 0,907 [0,793 ; 1,000] | 1,000 [1,000 ; 1,000] | 1,000 [1,000 ; 1,000] |
| voyant | 25 | 0,960 [0,880 ; 1,000] | 0,867 [0,747 ; 0,973] | 0,960 [0,880 ; 1,000] |

- Gains nets du reranker adapté sur **entretien, sécurité et valeur** (intervalles du nDCG@5 disjoints ou presque).
- **Pannes : moins bien que sans reranker** (nDCG@5 0,638 → 0,601, MRR@10 0,881 → 0,778), intervalles qui se
  chevauchent ; le reranker d'origine fait encore moins bien. Les passages de dépannage se ressemblent beaucoup d'un
  symptôme à l'autre.
- **Alarmes** : pas de changement (0,777 → 0,770). Procédure et voyant : en hausse, non démontrée.
- 21 à 26 questions par type : les intervalles sont larges, les écarts par type sont des indications.

## 4. Vrais manuels (ABB et Pentair, 14 questions)

Les 14 questions de contrôle existantes dont la preuve a été relevée dans les PDF (questions 1 à 8, C1 à C5, N1 ;
MN403, MN408, MN414, f00637), avec les 20 premiers candidats de la recherche actuelle
(`uv run python scripts/reranker_reels.py preparer`, puis `evaluer .cache/reranker`, inférence sur CPU). Ces
manuels n'ont jamais servi à l'entraînement. Les textes restent dans `.cache/`, hors git.

| Système | nDCG@5 | MRR@10 |
|---|---|---|
| Sans reranker | 0,774 | 0,720 |
| Reranker d'origine | 0,815 | 0,869 |
| Reranker adapté | 0,809 | 0,814 |

Rang du premier passage pertinent :

| Question | Sans | Origine | Adapté |
|---|---:|---:|---:|
| 1 (MN403, quantité de graisse 254-286) | 4 | 6 | 2 |
| 2 (MN403, graissage du seal carrier) | 2 | 1 | 1 |
| 3 (MN403, profondeur d'immersion) | 6 | 2 | 5 |
| 4 (MN408, fréquence d'inspection) | 1 | 2 | **2** |
| 5, 6, 7, 8, C1, C3, C5 | 1 | 1 | 1 |
| C2 (MN408, graisse d'usine) | 3 | 1 | 1 |
| C4 | 2 | 1 | 1 |
| N1 (moteur qui chauffe, dépannage) | 3 | 1 | **5** |

- Le reranker adapté **ne dégrade pas les vrais manuels en moyenne** : nDCG@5 0,774 → 0,809, MRR@10 0,720 → 0,814.
  Il recule sur 2 questions (4 : rang 1 → 2 ; N1 : rang 3 → 5, une question de dépannage, le type le plus faible
  sur le test) et avance sur 5 (1, 2, 3, C2, C4).
- Sur ces manuels, **le reranker d'origine fait un peu mieux que l'adapté** (MRR@10 0,869 contre 0,814) : l'adaptation
  aux manuels fictifs, très réguliers, se transfère en partie seulement.
- 14 questions seulement : aucun écart ici n'est démontré ; ces chiffres servent à vérifier l'absence de dégradation.
- L'intégration dans `rechercher` a été contrôlée : elle donne exactement les mêmes rangs que `evaluer` pour les
  14 questions.

## 5. Intégration dans l'application

`rag/reranker.py`, appelé par `rag/recherche.rechercher` :

- les candidats arrivent **déjà filtrés par les droits d'accès** (condition dans le WHERE SQL) : le reranker ne voit
  jamais un passage que le profil ne peut pas lire ;
- il reclasse les **20 premiers** candidats avec `passage_complet()` ; la suite garde l'ordre hybride ;
- la question donnée au reranker est celle de l'utilisateur, en français (comme à l'entraînement) ;
- réglage **`MAINTIDOC_RERANKER`** dans `.env` : `aucun`, `origine` ou `adapte` (défaut : `adapte`) ; le modèle
  adapté est lu dans `.cache/reranker/` (zip dézippé, hors git) ;
- si le modèle manque ou échoue, la recherche continue dans l'ordre actuel (un avertissement dans le journal) ;
- **CLIP et le reranker ne sont jamais en mémoire ensemble** : chacun libère l'autre avant de se charger
  (`modeles.clip` et `reranker.charger`). Les trois (CLIP, modèle de vision, reranker) ne sont donc jamais chargés
  ensemble ;
- la version du reranker est tracée dans chaque réponse (`versions.modeles.reranker` : `aucun`, le modèle d'origine
  et sa révision, ou `adapte@` suivi des 12 premiers caractères du SHA-256 des poids) ;
- tests : `tests/test_reranker_integration.py` (réglage, modèle absent, échec, 20 premiers seulement, ligne de
  contexte, cache, exclusion avec CLIP).

**Mémoire et durée** (ce PC : 8 Go de RAM, CPU, 4 fils de calcul ; mesuré sur les 14 questions des vrais manuels) :

| | Sans reranker | Reranker d'origine | Reranker adapté |
|---|---|---|---|
| Mémoire ajoutée au processus | — | environ 1,0 Go | environ 0,9 Go (pic du processus 1,5 Go) |
| Premier chargement | — | 9 s | 25 s (lecture des 470 Mo de poids) |
| Durée d'une recherche (20 candidats) | 0,6 s | 9,8 s | 10,7 s (max 14,1 s) |

Sur les 12 questions de la section 6, la phase de recherche d'une question (plusieurs appels à `rechercher`, les
scores déjà calculés étant réutilisés) passe de 12,9 s à 21,4 s en moyenne (+8,5 s ; 56,5 s pour la première
question, qui charge le modèle). La durée totale d'une question ne s'allonge pas en moyenne (58,7 s sans, 54,8 s avec,
sans la question 4), car la rédaction varie davantage d'une réponse à l'autre. La durée totale de la question 4 avec
reranker n'est pas utilisable (l'horloge du PC a été changée pendant la mesure).

## 6. Réponses finales (12 questions, sans et avec le reranker adapté)

Mêmes 12 questions posées à l'agent complet (profil responsable), une fois avec `MAINTIDOC_RERANKER=aucun`, une fois
avec `adapte`. Choix fixé avant de lancer : la première question du test de chaque type, sauf sécurité (déjà à
1,0 avec le reranker) ; sur les vrais manuels, les questions où le reranker adapté change le rang du premier bon
passage (sauf C4, même cas que C2). Chaque réponse a été relue une par une : **juste** = bonne information et bonne
source citée ; **partiel** = information juste mais mal présentée, mal sourcée ou incomplète ; **faux** = information
fausse ou absente. Les réponses complètes restent dans `.cache/reponses_finales/` (textes des vrais manuels).

| Question | Sans reranker | Avec reranker adapté | Relecture |
|---|---|---|---|
| tes-0001 alarme : P11 sur la PMP310 | juste | juste | même réponse (tableau 4-2, p. 2) |
| tes-0027 entretien : bruit, vibrations, température du MTR202 (« Every week ») | faux | faux | les deux répondent par le dépannage « surchauffe » au lieu du tableau d'entretien |
| tes-0049 panne : PMP310 bruyante | juste | juste | cavitation et débit minimal 12,6 m3/h |
| tes-0070 procédure : amorçage, sans équipement nommé | faux | partiel | sans : étapes inventées ; avec : étapes de démarrage exactes du manuel Pentair (p. 17), mais pas le détail de l'amorçage et pas de question sur l'équipement |
| tes-0112 valeur : pression max. PMP310 (16 bar) | juste | juste | avec : cite le tableau 2-1 (p. 1) ; sans : le code d'alarme P20 (p. 2), qui donne aussi 16 bar |
| tes-0136 voyant : orange clignotant PMP310 | faux | faux | « Je ne trouve pas cette information » dans les deux cas |
| 1 (MN403) graisse pour 254-286 | juste | juste | 1.0 cu. in., MN403 p. 13 |
| 2 (MN403) graissage du seal carrier | partiel | **juste** | sans : 6 mois, mais page 14 non citée ; avec : 6 mois, MN403 p. 14 |
| 3 (MN403) profondeur d'immersion | faux | **partiel** | sans : 160 pieds (valeur de MN414) ; avec : valeur rédigée rejetée par le garde-fou, extrait brut MN403 p. 9 « Maximum depth is 30 ft » |
| 4 (MN408) fréquence d'inspection | juste | juste | 500 h ou 3 mois, MN408 p. 21 |
| C2 (MN408) graisse d'usine | partiel | **juste** | Polyrex EM ; sans : cite p. 23 ; avec : p. 21 |
| N1 moteur qui chauffe | partiel | partiel | causes justes (surcharge, ventilation) mais tirées des manuels fictifs MTR, pas de Baldor MN408 p. 25 |

**Bilan** : sans reranker 5 justes, 3 partielles, 4 fausses ; avec le reranker adapté **7 justes, 3 partielles,
2 fausses**. Aucune réponse ne recule ; 4 s'améliorent (tes-0070, 2, 3, C2). Les questions 4 et N1, dont le rang
baisse avec le reranker, gardent la même réponse. 12 questions seulement : c'est une indication, pas une preuve.

Le tableau est gardé tel qu'il a été mesuré. **tes-0136 a été corrigé ensuite** : la question « voyant orange
clignotant » sur PMP310, posée en texte, ne passait pas par la recherche exacte des photos. Un voyant ou un code
d'alarme demandé par écrit avec un équipement nommé reçoit maintenant la ligne du tableau 4-1 ou 4-2, sa traduction
relue et sa source, sans modèle (`rag/photo.repondre_texte`, `tests/test_voyant_texte.py`). Cette correction ne
dépend pas du reranker ; les deux colonnes du tableau n'ont pas été remesurées.

## 7. Décision

**Le reranker adapté est activé par défaut** (`MAINTIDOC_RERANKER=adapte`, valeur prise si la ligne manque dans
`.env`). Critère fixé dans la consigne : l'activer seulement s'il ne dégrade pas les vrais manuels.

- Vrais manuels : nDCG@5 0,774 → 0,809 et MRR@10 0,720 → 0,814 ; 2 questions reculent d'un ou deux rangs (4, N1),
  5 avancent ; les réponses finales de 4 et N1 sont inchangées. Pas de dégradation.
- Réponses finales : 7 justes au lieu de 5, aucune qui recule.
- Réserves : le modèle d'origine fait un peu mieux sur les vrais manuels (MRR@10 0,869) ; le dépannage recule sur le
  test ; le coût est de 0,9 Go et environ 10 s par recherche. Pour revenir en arrière : `MAINTIDOC_RERANKER=aucun`
  (ou `origine`) dans `.env`, sans autre changement.

## 8. Vérification des données

Vérification. Un échantillon de 100 exemples sur 1 101 a été relu : 98 corrects, 1 incorrect (ent-0422) et 1 douteux
(val-0062). Parmi eux, 20 exemples tirés au hasard et répartis sur les 7 types ont été contrôlés à la main :
20 corrects. Les 1 101 exemples ont aussi passé les contrôles automatiques.

Défaut connu. La relecture a révélé un problème pour la question « comment ouvrir la vanne de refoulement ». Pour
13 exemples sur 1 101 (1,2 %), le passage marqué pertinent contient la valeur du débit, mais pas l'étape demandée.
La règle automatique considérait qu'une valeur identique suffisait. Le jeu et le modèle n'ont pas été modifiés.

Contrôlé par le code (`tests/test_reranker.py`) : les 13 exemples (9 en entraînement, 2 en validation, 2 en test),
la présence de ent-0422 et val-0062 dans l'échantillon, et ent-0422 seul des 13 dans l'échantillon. Dans
`a_verifier.csv`, la colonne `ok` contient 20 « oui » et 80 cases vides ; les 20 exemples contrôlés à la main sont
ent-0083, ent-0103, ent-0365, ent-0393, ent-0414, ent-0485, ent-0540, ent-0558, ent-0583, ent-0725, tes-0032,
tes-0043, tes-0052, tes-0132, tes-0145, tes-0152, val-0020, val-0035, val-0062, val-0128 (les 7 types, les 3
parties ; ent-0422 n'en fait pas partie). **À signaler :** val-0062, classé douteux, est l'un des 20 marqués « oui ».
Deux des 13 cas sont dans le test (tes-0071, tes-0082) : pour ces deux
questions, la mesure compte comme bon un passage qui ne contient pas l'étape.

## 9. Limites

- **Documents fictifs** : l'adaptation et le test portent sur 27 manuels générés, très réguliers. Le gain mesuré sur
  le test vaut pour ces documents ; sur les vrais manuels (14 questions), l'adapté ne fait pas mieux que le modèle
  d'origine.
- **Peu de questions** : 160 en test, 21 à 26 par type, 14 sur les vrais manuels ; intervalles larges.
- **Variabilité de l'entraînement** : deux lancements identiques ont donné des modèles et des chiffres différents
  (section 1) ; le choix du taux d'apprentissage tenait à un écart plus petit que cette variation.
- **Défaut connu du jeu** : 13 positifs sans l'étape demandée (section 8).
- **Durée** : environ 10 s de plus par recherche sur ce PC sans GPU ; c'est le principal coût.
- **Pannes** : le reranker adapté classe moins bien les passages de dépannage que la recherche actuelle (test, et
  question N1 sur les vrais manuels).
- **Licence** : modèle de départ sous Apache-2.0, mais entraîné sur des données (MS MARCO) réservées à un usage non
  commercial.
