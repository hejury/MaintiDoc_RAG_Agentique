# Installer MaintiDoc sous Windows, à partir de zéro

Ce guide suppose un PC Windows 10 ou 11 sans carte graphique, avec 8 Go de RAM : c'est la machine de développement
du projet. Deux façons de lancer les services, au choix : **avec Docker** (section 6) ou **sans Docker** (section 7).
Dans les deux cas, Ollama tourne directement sur Windows.

## 1. Prérequis

| Outil | Rôle | Installation |
|---|---|---|
| Git | récupérer le code | https://git-scm.com/download/win |
| Docker Desktop (WSL 2) | base PostgreSQL + pgvector ; services avec Docker | https://www.docker.com/products/docker-desktop/ |
| Ollama | modèles de rédaction, de vision et d'embeddings, sur le PC | https://ollama.com/download/windows |
| uv | Python 3.11 et dépendances (sans Docker, indexation, tests) | `powershell -c "irm https://astral.sh/uv/install.ps1 \| iex"` |

Espace disque : environ 3 Go pour les modèles Ollama, 3 Go pour l'image Docker, 2 Go pour l'environnement Python.

## 2. Code

```powershell
git clone https://github.com/hejury/MaintiDoc_RAG_Agentique.git
cd MaintiDoc_RAG_Agentique
uv sync
```

`uv sync` installe Python 3.11 si besoin et crée `.venv` (environ 2 Go, torch compris).

## 3. Fichier `.env`

Le fichier `.env` contient les mots de passe et les secrets : il n'est jamais versionné ni copié dans l'image
Docker (`.gitignore`, `.dockerignore`). Il est lu au démarrage de chaque service.

```powershell
copy .env.example .env
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Lancer la seconde commande une fois par secret, et coller chaque valeur dans `.env` :

| Variable | Contenu |
|---|---|
| `MAINTIDOC_JWT_SECRET` | secret des jetons de connexion (obligatoire : sans lui, l'API ne démarre pas) |
| `MAINTIDOC_APPROVAL_SECRET` | secret des jetons d'approbation des tickets, **différent** du précédent |
| `MAINTIDOC_MDP_MOTEURS`, `MAINTIDOC_MDP_POMPES`, `MAINTIDOC_MDP_RESPONSABLE` | mots de passe des trois comptes de démonstration (8 à 72 caractères) |
| `MAINTIDOC_TELEGRAM_TOKEN`, `MAINTIDOC_BOT_SECRET` | facultatif : bot Telegram ([docs/bot_telegram.md](bot_telegram.md)) |

Les autres lignes (`PG_*`, `OLLAMA_*`) gardent les valeurs de l'exemple. Docker Compose remplace, dans les
conteneurs, les adresses prévues pour le PC (base, Ollama, API, serveur MCP) : le même `.env` sert aux deux façons.

## 4. Modèles

**Ollama** (une fois, environ 3 Go) :

```powershell
ollama pull qwen3-vl:2b-instruct
ollama pull nomic-embed-text
```

Ollama écoute sur `http://127.0.0.1:11434`. Les conteneurs le joignent par `host.docker.internal` (section 6).

**Modèles Hugging Face** (CLIP pour les figures, traduction anglais → français) : téléchargés au premier usage dans
`%USERPROFILE%\.cache\huggingface`. Les conteneurs lisent ce dossier sans rien télécharger ; il doit donc être
rempli avant le premier lancement avec Docker :

```powershell
uv run python -c "from rag import modeles, traduction; modeles.clip(); traduction.traduire(['Check the pump.'])"
```

**Reranker adapté** (facultatif, poids hors git) : dézipper `reranker_maintidoc.zip` dans `.cache\reranker\`
(`.cache\reranker\modele\model.safetensors` et `.cache\reranker\parametres.json`). Sans lui, la recherche garde
son ordre hybride (`MAINTIDOC_RERANKER=aucun` dans `.env` pour le désactiver explicitement).

## 5. Base et indexation

```powershell
docker compose up -d pgvector            # PostgreSQL 16 + pgvector sur 127.0.0.1:5434 (volume pgdata)
```

Puis l'une des deux façons :

- **Restaurer** la base remise séparément : `docker exec -i rag-pgvector psql -U rag -d ragdb < ragdb_manuels.sql`
- **Indexer** : les 27 manuels fictifs et l'article *Attention* sont dans `data/pdf/` ; les 4 manuels réels (ABB
  Baldor et Pentair, non versionnés) se téléchargent depuis les liens du [détails techniques](details_techniques.md#manuels-utilisés) et
  se placent dans `data/pdf/`. Ensuite : `uv run python indexer_tout.py` (environ une heure sur CPU).

Données fictives de maintenance (historique, tickets) pour le serveur MCP, une fois :

```powershell
uv run python -m mcp_maintenance.donnees
```

## 6. Lancer avec Docker

```powershell
docker compose up -d --build             # base, serveur MCP, API, Streamlit
docker compose --profile bot up -d       # en plus : le bot Telegram
docker compose ps                        # état et healthchecks
```

| Service | Adresse | Publié |
|---|---|---|
| Streamlit | http://127.0.0.1:8502 | 127.0.0.1 seulement |
| API | http://127.0.0.1:8000 (documentation : `/docs`) | 127.0.0.1 seulement |
| Base | 127.0.0.1:5434 | 127.0.0.1 seulement |
| Serveur MCP | `http://mcp:8765/mcp`, réseau interne | non publié : seule l'API l'appelle |
| Bot Telegram | long polling, aucun port | profil `bot` |

Ordre de démarrage, vérifié par les healthchecks : base → serveur MCP → API → Streamlit et bot.

Mesuré sur ce PC : image de 909 Mo ; mémoire après une question, une photo de voyant et un ticket : API 730 à
955 Mo (torch, reranker), serveur MCP 60 à 120 Mo, Streamlit 64 Mo, bot 48 Mo, base 36 à 52 Mo ; Ollama, sur le PC,
en plus. La première construction télécharge environ 1 Go de paquets.

Choix :
- **Une seule image Python** (`Dockerfile`) pour les quatre services, torch en version CPU, utilisateur non root ;
  ni secret, ni manuel, ni modèle dans l'image. Les manuels (`data/`), le reranker (`.cache/reranker`) et les
  modèles Hugging Face sont montés en volumes.
- **Ollama reste sur le PC** : dans Docker, les modèles (environ 3 Go en mémoire) tourneraient dans la machine
  virtuelle WSL 2, limitée par défaut à la moitié de la RAM (4 Go ici), à côté de torch, du reranker et de CLIP ; ils
  seraient aussi téléchargés une seconde fois. Sans carte graphique, le conteneur n'apporterait aucun gain de vitesse.
- **Bot dans un profil séparé** : Telegram n'accepte qu'un seul long polling par jeton. Avant de lancer le bot avec
  Docker, arrêter celui lancé sans Docker (et inversement).
- Le volume existant de la base (`maintidoc_rag_agentique_pgdata`) est réutilisé tel quel.

## 7. Lancer sans Docker

La base reste dans Docker (`docker compose up -d pgvector`) ; les services tournent dans `.venv`, un terminal
chacun :

```powershell
uv run python -m mcp_maintenance                      # serveur MCP : http://127.0.0.1:8765/mcp
uv run python -m api                                  # API : http://127.0.0.1:8000
uv run streamlit run app.py --server.port 8502        # interface : http://127.0.0.1:8502
uv run python -m bot_telegram                         # facultatif
```

Les deux façons utilisent les mêmes ports : arrêter l'une avant de lancer l'autre.

## 8. Arrêter

```powershell
docker compose --profile bot stop        # arrête les conteneurs ; données et volumes restent
```

Sans Docker : `Ctrl+C` dans chaque terminal. **Ne jamais lancer `docker compose down -v`** ni `docker volume rm` ni
`docker system prune` : ils suppriment le volume de la base (texte indexé, vecteurs, tickets).

## 9. Sauvegarder et restaurer la base

```powershell
mkdir .cache\sauvegardes
docker exec rag-pgvector sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > .cache\sauvegardes\ragdb.dump
```

Sous PowerShell 5, `>` réécrit le flux en texte : lancer cette commande depuis Git Bash, ou utiliser
`docker exec rag-pgvector sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -f /tmp/ragdb.dump'` puis
`docker cp rag-pgvector:/tmp/ragdb.dump .cache\sauvegardes\ragdb.dump`.

Restaurer (remplace le contenu des tables sauvegardées) :

```powershell
docker cp .cache\sauvegardes\ragdb.dump rag-pgvector:/tmp/ragdb.dump
docker exec rag-pgvector sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists /tmp/ragdb.dump'
```

## 10. Vérifier

```powershell
uv run pytest -m "not modele"            # tests rapides, environ 5 min (base et Ollama démarrés)
```

Puis se connecter dans Streamlit avec `tech.pompes` et le mot de passe choisi, et demander : « Quelle est la
température maximale du fluide de la pompe PMP301 ? » (réponse attendue : 90 °C, lue dans le tableau du manuel).

## 11. Erreurs fréquentes

| Symptôme | Cause et solution |
|---|---|
| `Démarrage impossible : MAINTIDOC_JWT_SECRET…` | secret absent ou trop court dans `.env` (section 3) |
| L'API répond, mais chaque question échoue (« modèle indisponible ») | Ollama arrêté : lancer l'application Ollama ; `ollama list` doit montrer les deux modèles |
| Avec Docker, Ollama injoignable depuis les conteneurs | vérifier qu'Ollama tourne sur le PC (`curl http://127.0.0.1:11434/api/version`). Docker Desktop relaie `host.docker.internal` vers le PC même si Ollama n'écoute que sur 127.0.0.1 (vérifié sur ce PC) ; sans Docker Desktop (Docker sous Linux), Ollama doit écouter sur l'adresse du pont Docker |
| `port is already allocated` (8000, 8502, 5434) | les services tournent déjà sans Docker, ou un autre conteneur utilise le port |
| `Conflict… container name "/rag-pgvector"` | un ancien conteneur porte ce nom : `docker compose up -d` le reprend s'il vient de ce projet ; sinon l'arrêter (sans supprimer son volume) |
| CLIP ou la traduction échoue dans un conteneur (`offline mode`) | dossier Hugging Face vide : lancer la commande de la section 4 sur le PC |
| Réponses lentes (plus d'une minute) | normal pour une réponse rédigée par le modèle sur CPU ; les valeurs lues dans un tableau et les voyants répondent en moins d'une seconde |
| Mémoire saturée pendant une photo | le modèle de vision, CLIP et l'OCR se succèdent (Ollama est déchargé avant l'OCR) ; fermer les autres applications |
| Le bot ne répond plus, « Conflict: terminated by other getUpdates » | deux bots tournent avec le même jeton (Docker et sans Docker) : en arrêter un |
