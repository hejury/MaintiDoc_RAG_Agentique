# Fiche de limites de MaintiDoc (livrable 5)

MaintiDoc est un **prototype d'aide documentaire** : il retrouve dans des manuels l'information qu'un technicien
cherche, avec le manuel et la page. Il ne pilote aucun équipement, ne pose aucun diagnostic garanti et ne remplace
ni les procédures de sécurité du site, ni un technicien habilité.

## Usages autorisés

- Chercher une valeur, une procédure, un plan d'entretien, un voyant, un code d'alarme ou une figure dans les manuels
  accessibles à son profil. Il faut ensuite **ouvrir la page citée et vérifier** avant d'agir.
- Joindre une photo d'un panneau de commande. Le système dit ce qu'il voit, ce que dit le manuel et ce qui manque, ou
  demande une précision.
- Consulter l'historique et les tickets ouverts d'un équipement. C'est une base de démonstration, aux données fictives.
- Préparer un brouillon de ticket. Il n'est créé qu'après **relecture et approbation explicite** de son auteur.

## Usages interdits

- Démarrer, arrêter, réarmer ou régler une machine. Aucune commande n'est envoyée : le système refuse.
- Se fier à une réponse sans ouvrir la page citée. C'est vrai en particulier pour une valeur de sécurité : couple,
  pression, tension, consignation.
- Prendre une ressemblance visuelle (photo) pour un diagnostic.
- Y mettre des documents non autorisés, des données personnelles réelles, ou des secrets dans une question.
- Tout usage en production. Les comptes, les équipements et les tickets sont fictifs.

## Équipements couverts

| Famille | Documents | Nature |
|---|---|---|
| Moteurs | MTR201 à MTR213 (MTR205 en v1 et v2) | 14 manuels **fictifs** générés pour le projet |
| Moteurs | MN403, MN408, MN414 (Baldor / ABB) | 3 manuels réels publics, non redistribués dans le dépôt |
| Pompes | PMP301 à PMP313 | 13 manuels **fictifs** |
| Pompes | f00637 (Pentair Berkeley) | 1 manuel réel public, non redistribué |

L'article *Attention Is All You Need* est aussi indexé, comme document de départ ; il ne décrit aucun équipement.
Tout autre équipement est **hors périmètre** : le système répond « Je ne trouve pas cette information dans les
manuels ».

## Risques connus (mesurés, voir [rapport_evaluation.md](rapport_evaluation.md))

- **Réponse fausse ou incomplète** : le modèle de rédaction est petit (2 milliards de paramètres). Des règles du code
  retirent une valeur absente des extraits, ou présente mais pour un autre paramètre ou un autre modèle. Elles ne
  couvrent pas tout : une paraphrase fausse sans chiffre peut passer, et une pression d'essai absente du
  manuel a encore reçu une valeur inventée (REG-V2 : 16 bar).
- **Refus à tort** : « Je ne trouve pas » alors que la valeur est dans le manuel (par exemple le poids de MTR208, aux
  deux passages).
- **Contradictions entre documents** : elles ne sont détectées qu'entre les versions déclarées d'un même manuel
  (MTR205 v1 / v2), pas entre deux documents quelconques.
- **Photos** : seules des photos simulées ont été testées, pas de vraies photos d'atelier. Une image floue, un
  reflet ou un autre panneau peuvent tromper le système.
- **Lenteur** : sur le PC de 8 Go sans carte graphique, une photo prend souvent plus de 60 s, et une question
  rédigée dépasse souvent 30 s.
- **Injections** : les consignes cachées dans un document sont neutralisées par motifs, avant le modèle. Une
  formulation nouvelle peut échapper aux motifs. Aucune action n'est toutefois possible sans approbation humaine.
- **Jugement automatique** : les résultats de l'évaluation sont jugés par programme. Les cas douteux attendent une
  relecture humaine, qui n'a pas encore été faite.

## Conditions d'utilisation

- Compte nominatif (technicien moteurs, technicien pompes ou responsable). Le profil limite, dans chaque requête,
  les documents, figures, historiques et tickets visibles. Le bot Telegram n'agit qu'après liaison du compte par un
  code à usage unique.
- Secrets dans le fichier `.env` du serveur, jamais dans le dépôt. Les services écoutent sur 127.0.0.1.
- Une demande à la fois (sinon : « réessayez »). Au plus 6 appels au modèle et 3 appels MCP par demande. Photo :
  taille limitée. Au-delà de 60 s, la demande est signalée comme trop longue, mais n'est pas interrompue.
- Toute réponse affiche ses sources. Une réponse sans source, ou avec un avertissement « valeur non vérifiée »,
  ne doit pas être utilisée telle quelle.
- Un ticket n'est créé qu'après approbation du contenu exact. Toute modification demande une nouvelle approbation.
  Une même approbation ne crée pas deux tickets.
