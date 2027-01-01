# Guide utilisateur MaintiDoc

Ce guide est pour vous, technicien ou responsable de maintenance. Il explique comment utiliser MaintiDoc, pas
comment il fonctionne. Vous n'avez besoin d'aucune connaissance en informatique.

**MaintiDoc en une phrase** : vous posez une question en français sur un moteur ou une pompe, et MaintiDoc vous
répond à partir des manuels, en vous montrant la page et la ligne du manuel qu'il a utilisées.

> ⚠ MaintiDoc est une **aide pour trouver une information dans les manuels**. Il ne remplace ni les consignes de
> sécurité, ni un technicien habilité. Avant d'intervenir, vérifiez toujours l'information dans le manuel.

Toutes les images de ce guide montrent des manuels d'exemple, créés pour le projet.

## Sommaire

1. [Se connecter](#1-se-connecter)
2. [Poser une question](#2-poser-une-question)
3. [Lire la source](#3-lire-la-source)
4. [Envoyer une photo](#4-envoyer-une-photo)
5. [Consulter l'historique d'un équipement](#5-consulter-lhistorique-dun-équipement)
6. [Préparer, modifier, approuver ou refuser un ticket](#6-préparer-modifier-approuver-ou-refuser-un-ticket)
7. [Utiliser Telegram](#7-utiliser-telegram)
8. [Ce que MaintiDoc ne fait pas](#8-ce-que-maintidoc-ne-fait-pas)
9. [Messages fréquents et leur sens](#9-messages-fréquents-et-leur-sens)

## 1. Se connecter

1. Ouvrez votre navigateur (Chrome, Edge ou Firefox) à l'adresse donnée par votre responsable. Sur le PC de
   démonstration : **http://127.0.0.1:8502**.
2. Tapez votre **identifiant** et votre **mot de passe**, puis cliquez sur **Se connecter**.

![Page de connexion](captures/11_connexion.png)

Il existe trois comptes, un par métier :

| Identifiant | Pour qui | Ce que le compte voit |
|---|---|---|
| `tech.moteurs` | technicien moteurs | les manuels et les équipements **moteurs** |
| `tech.pompes` | technicien pompes | les manuels et les équipements **pompes** |
| `responsable` | responsable de maintenance | **tout**, et peut ajouter des manuels |

Chaque compte ne voit que ce qui le concerne. C'est normal : un technicien pompes ne reçoit rien d'un manuel de
moteur.

**Pour partir** : cliquez sur **Paramètres**, puis **Se déconnecter**. Vos conversations sont alors effacées.

## 2. Poser une question

1. Écrivez votre question dans la grande case en bas : « Décrivez votre problème ou posez votre question… ».
2. Appuyez sur **Entrée** (ou cliquez sur la flèche).
3. Attendez. Une ligne « MaintiDoc consulte la documentation… » s'affiche. **Une réponse prend de quelques secondes
   à une minute, et jusqu'à deux minutes avec une photo.** Ne reposez pas la question pendant l'attente.

**Conseils pour une bonne réponse :**
- **Donnez la référence de l'équipement** : « moteur MTR203 », « pompe PMP305 », ou son numéro « POMPE-001 ».
  Sans référence, MaintiDoc vous demandera de la préciser.
- Posez **une seule question à la fois**.
- Écrivez simplement, comme à un collègue : « Le moteur MTR210 fait du bruit aux roulements, que faire ? »

Exemples de questions :
- « Quelle est la puissance du moteur de la pompe PMP305 ? »
- « Tous les combien faut-il graisser le moteur MTR207 ? »
- « Que signifie le voyant orange clignotant de la PMP310 ? »
- « Je voudrais voir le schéma d'installation de la pompe PMP309. »

Pour changer de sujet, cliquez sur **＋ Nouvelle conversation** (en haut à gauche). Vos conversations récentes
restent dans la liste « Récentes », tant que vous êtes connecté.

## 3. Lire la source

Chaque réponse montre d'où vient l'information.

![Réponse avec sa source](captures/04_question_reponse.png)

- **La réponse** est en haut, avec la valeur en gras (ici : 3.0 kW). Entre parenthèses, le mot exact du manuel,
  en anglais (« Rated power »).
- **Source** : le manuel et la page (ici : manuel MTR203, page 1). Vous pouvez aller vérifier dans le manuel papier
  ou PDF.
- **Extrait du manuel** : la ligne exacte du tableau ou du texte du manuel. **C'est elle qui compte** : si la
  réponse et l'extrait ne disent pas la même chose, croyez l'extrait et prévenez votre responsable.
- **Détails** (replié) : informations techniques pour l'équipe informatique. Vous n'en avez pas besoin.

Quand la question demande un schéma ou une figure, l'image du manuel s'affiche sous la réponse, avec sa page.

![Réponse avec une figure](captures/05_figure.png)

Les manuels sont en anglais : MaintiDoc traduit la réponse, mais garde toujours le texte original du manuel à côté.

## 4. Envoyer une photo

Vous pouvez photographier un panneau de commande ou ses voyants.

1. Cliquez sur **＋** à gauche de la case de question (ou faites glisser la photo dans la case).
2. Choisissez la photo (format **JPEG ou PNG**, **5 Mo au plus**).
3. Écrivez votre question, par exemple « Le voyant orange est allumé sur ce panneau, qu'est-ce que ça veut dire ? »,
   puis **Entrée**.
4. Attendez : **une photo demande environ 1 à 2 minutes** sur ce PC.

![Réponse à une photo](captures/14_photo_reponse.png)

La réponse est rangée en trois parties :
- **Ce que je vois** : ce que MaintiDoc a lu sur la photo (référence, voyant allumé, couleur) ;
- **Ce que dit le manuel** : le sens du voyant, avec la source et la ligne du tableau ;
- **Ce qui manque** : ce qu'il faut vérifier vous-même.

**Si la photo ne suffit pas**, MaintiDoc ne devine pas : il vous pose une question. Le plus souvent, il demande la
**plaque signalétique** (l'étiquette avec la référence de l'équipement).

![Demande de précision](captures/15_photo_clarification.png)

Pour une bonne photo : de face, nette, sans reflet, avec la **référence de l'équipement lisible**.

**Recherche par image** (bouton à gauche) : envoyez une photo, MaintiDoc montre les figures des manuels qui lui
ressemblent le plus. Un pourcentage de ressemblance s'affiche ; ce n'est **pas** une certitude.

## 5. Consulter l'historique d'un équipement

Demandez avec le **numéro de l'équipement** (par exemple `POMPE-001` ou `MOTEUR-002`) :

- « Quelles sont les dernières interventions sur MOTEUR-002 ? »
- « Consulte l'historique et les tickets ouverts de POMPE-001. »

MaintiDoc affiche :
- **Dernières interventions** : date, type (préventive, corrective, alarme), ce qui a été fait, durée ;
- **Tickets ouverts** : les demandes d'intervention pas encore terminées.

Ces informations viennent du **service de maintenance** ; elles sont affichées telles quelles. Vous voyez seulement
les équipements de votre métier. Pour un équipement d'un autre métier, MaintiDoc répond qu'il ne le trouve pas.

Si vous donnez la référence d'un modèle (« pompe PMP310 ») au lieu du numéro, et que plusieurs équipements ont ce
modèle, MaintiDoc vous demande lequel (par exemple POMPE-005 ou POMPE-006).

## 6. Préparer, modifier, approuver ou refuser un ticket

### Préparer

Demandez-le simplement, avec le numéro de l'équipement :
« Que signifie le voyant orange clignotant de POMPE-001 ? Consulte les dernières interventions et prépare un
ticket. »

MaintiDoc affiche le sens du voyant, l'historique, les tickets ouverts, puis un **brouillon de ticket**.

![Brouillon de ticket](captures/18_brouillon_boutons.png)

**Rien n'est créé à ce moment-là.** Le brouillon est « en attente de validation ». Lisez-le en entier : c'est ce
texte exact qui sera envoyé. Si un ticket ouvert semblable existe déjà, il est signalé : évitez les doublons.

Sous le brouillon, trois boutons :

### Approuver

**Approuver et créer** : le ticket est créé. Son numéro (par exemple `TCK-1014`) s'affiche **seulement après** la
réponse du service de maintenance.

![Ticket créé](captures/19_ticket_cree.png)

Cliquer deux fois ne crée pas deux tickets.

### Modifier

**Modifier** ouvre le titre et la description. Corrigez, puis **Enregistrer les modifications**. Le nouveau contenu
s'affiche ; **il faut de nouveau cliquer sur « Approuver et créer »** : toute modification annule l'approbation
précédente. **Annuler** ferme le formulaire sans rien changer.

### Refuser

**Refuser** : le brouillon est abandonné, **aucun ticket n'est créé**.

![Brouillon refusé](captures/20_refus.png)

## 7. Utiliser Telegram

Vous pouvez utiliser MaintiDoc depuis votre téléphone, avec l'application **Telegram**.

> ⚠ Les messages et les photos passent par les serveurs de Telegram. **N'envoyez aucun document confidentiel.**

### Relier votre compte (une seule fois)

1. Sur le PC, dans MaintiDoc : **Paramètres** → **Relier Telegram**. Un code de 8 caractères s'affiche, valable
   **5 minutes**, utilisable **une seule fois**.
2. Sur le téléphone, ouvrez la discussion avec le bot MaintiDoc et envoyez : `/link` suivi du code
   (exemple : `/link AB12CD34`).
3. Le bot confirme le compte relié. Aucun mot de passe ne passe par Telegram.

![Compte relié](captures/21_telegram_compte_relie.png)

### Les commandes

| Vous envoyez | Ce qui se passe |
|---|---|
| un message simple | une question sur les manuels (comme `/ask`) |
| une photo avec une légende | la légende est la question sur la photo |
| `/history POMPE-001` | l'historique de l'équipement |
| `/tickets POMPE-001` | les tickets ouverts ; `/tickets` seul : votre dernier brouillon |
| `/create_ticket POMPE-001 voyant orange clignotant` | prépare un brouillon de ticket |
| `/approve` | approuve le brouillon affiché |
| `/cancel` | refuse le brouillon affiché (ou annule une modification) |
| `/logout` | délie votre téléphone : il ne reçoit plus rien |
| `/help` | la liste des commandes |

Le brouillon s'affiche avec trois boutons : **Approuver**, **Modifier**, **Refuser**. Comme sur le PC, rien n'est
créé avant **Approuver**, et le numéro du ticket s'affiche après la réponse du service de maintenance.

| | |
|---|---|
| ![Brouillon sur Telegram](captures/24_telegram_brouillon.png) | ![Ticket créé sur Telegram](captures/25_telegram_ticket_cree.png) |

Le bot répond seulement en **discussion privée**, jamais dans un groupe. Vous pouvez aussi délier votre téléphone
depuis le PC : **Paramètres** → **Délier Telegram**.

## 8. Ce que MaintiDoc ne fait pas

- **Il ne commande aucune machine.** Il ne démarre, n'arrête et ne réinitialise rien.
- **Il ne garantit pas un diagnostic.** Il donne ce que disent les manuels ; c'est vous qui décidez, sur place.
- **Il ne remplace pas les consignes de sécurité** (consignation, habilitation électrique, équipements de
  protection).
- **Il ne crée jamais un ticket sans votre clic sur « Approuver ».**
- **Il ne connaît que les manuels chargés.** Une information absente des manuels (un prix, un fournisseur…) n'est
  pas donnée : il répond « Je ne trouve pas cette information dans les manuels ».
- **Il ne donne pas de pourcentage de confiance.** Il montre la source ; à vous de la vérifier.
- **Il peut se tromper**, surtout sur une question rédigée longue ou une photo floue. **Vérifiez toujours l'extrait
  et la page citée.** Une erreur ? Signalez-la à votre responsable avec la question posée.
- **Il est lent** sur ce PC : quelques secondes à une minute par question, une à deux minutes avec une photo.
- Il ne lit pas les manuels des autres métiers, même si vous le lui demandez.

## 9. Messages fréquents et leur sens

| Message | Ce que ça veut dire | Que faire |
|---|---|---|
| « Je ne trouve pas cette information dans les manuels. » | Aucun manuel accessible à votre compte ne contient la réponse. | Vérifiez la référence de l'équipement, reformulez, ou cherchez dans le manuel papier. |
| « … de quel moteur ou de quelle pompe s'agit-il ? » | La réponse dépend du modèle. | Répondez avec la référence (ex. MTR203). |
| « Je ne trouve pas l'équipement … parmi ceux accessibles avec votre compte. » | Numéro inconnu, ou équipement d'un autre métier. | Vérifiez le numéro sur la plaque ; sinon, demandez à un collègue du bon métier. |
| « Aucun manuel accessible ne correspond à l'équipement de la photo. » | L'équipement photographié n'est pas dans vos manuels. | Vérifiez la référence ; c'est peut-être un équipement d'un autre métier. |
| Demande de la **plaque signalétique** | La photo ne permet pas d'identifier l'équipement. | Photographiez l'étiquette avec la référence, ou écrivez-la. |
| « L'analyse de la photo a échoué : réessayez ou décrivez le voyant. » | La photo n'a pas pu être lue. | Réessayez, ou écrivez la couleur et l'état du voyant. |
| « Historique indisponible : le serveur de maintenance ne répond pas. » | Le service de maintenance est arrêté. La réponse vient des manuels seulement. | Prévenez votre responsable ; réessayez plus tard. |
| « Une autre génération est en cours : réessayez dans un instant. » | MaintiDoc répond déjà à une autre question (une seule à la fois). | Attendez quelques secondes, puis renvoyez. |
| « Délai maximal dépassé … : réessayez ou reformulez la question. » | La réponse a pris trop de temps. | Posez une question plus courte, avec la référence. |
| « Identifiant ou mot de passe incorrect. » | Erreur de saisie. | Vérifiez les majuscules et réessayez. |
| « Trop d'essais : réessayez dans quelques minutes. » | Trop d'erreurs de mot de passe de suite. | Attendez quelques minutes. |
| « Votre session a expiré : reconnectez-vous. » | Vous êtes resté connecté trop longtemps. | Reconnectez-vous. |
| « La photo doit être une image PNG ou JPEG valide. » / « Image trop grande » | Mauvais format ou photo trop lourde. | Envoyez une photo JPEG ou PNG de moins de 5 Mo. |
| « Approbation refusée par le serveur de maintenance (expirée ou contenu différent) » | Le brouillon a changé ou l'approbation est trop ancienne. **Aucun ticket n'a été créé.** | Relisez le brouillon affiché, puis approuvez de nouveau. |
| « Vous n'avez plus accès à cet équipement : aucun ticket n'a été créé. » | Vos droits ont changé. | Demandez à votre responsable. |
| « Action réservée au profil responsable. » | Seul le responsable peut ajouter un manuel. | Demandez au responsable. |
| Telegram : « Compte Telegram non relié à MaintiDoc… » | Votre téléphone n'est pas relié. | Faites la partie « Relier votre compte » (section 7). |
| Telegram : « Code invalide, expiré ou déjà utilisé… » | Code faux, trop vieux (plus de 5 minutes) ou déjà servi. | Demandez un nouveau code dans Paramètres → Relier Telegram. |
| Telegram : « ⏳ Une demande est déjà en cours : attendez sa réponse. » | Le bot travaille sur votre message précédent. | Attendez la réponse. |
| Telegram : « MaintiDoc ne répond qu'en discussion privée… » | Vous avez écrit dans un groupe. | Écrivez au bot directement. |
| « L'API MaintiDoc ne répond pas » ou page blanche | Le programme est arrêté. | Prévenez la personne qui gère le PC. |

Pour l'installation et les questions techniques : [installation.md](installation.md) et
[details_techniques.md](details_techniques.md). Limites et usages autorisés : [fiche_limites.md](fiche_limites.md).
