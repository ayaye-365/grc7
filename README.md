# GRC7 — Plateforme GRC avec masquage des données avant IA

## Le problème que ce projet résout

Une entreprise reçoit des documents sensibles : contrats, dossiers RH, pièces
d'identité, relevés bancaires, rapports d'audit. Elle veut utiliser l'IA pour
les lire, les résumer et en tirer des risques et des contrôles — mais elle ne
peut pas envoyer ces documents tels quels à un LLM, qui verrait alors des
noms, des numéros de compte, des données médicales ou des secrets
d'entreprise.

GRC7 résout ce problème par une règle simple : **aucune donnée sensible en
clair ne doit jamais atteindre le LLM.** Avant toute question posée à l'IA,
le document passe par une détection et un masquage automatiques, vérifiés
par un humain, puis seule la version masquée part vers le modèle.

## Comment ça marche, étape par étape

1. **Upload** — L'utilisateur dépose un fichier (PDF, Word, Excel,
   PowerPoint, e-mail, image, archive ZIP). Le fichier est contrôlé : type
   réel, taille, absence de macro, protection contre les bombes ZIP.
2. **Extraction** — Le texte est extrait intégralement : pages, tableaux,
   en-têtes, pieds de page, pièces jointes dans les ZIP et les e-mails.
3. **Détection** — Le texte est scanné à la recherche de données
   personnelles et confidentielles : e-mails, téléphones marocains, RIB,
   IBAN, cartes bancaires, adresses IP, ICE, clés API, clés privées, noms de
   personnes.
4. **Classification** — Le document reçoit un niveau : C0 (public), C1
   (données personnelles courantes), C2 (données sensibles au sens légal :
   santé, origine, religion...), C3 (secrets techniques). Un document C2 ou
   C3 doit être validé par un humain avant d'aller plus loin.
5. **Masquage** — Chaque donnée trouvée est remplacée par un jeton stable
   (`[PERSONNE_1]`, `[RIB_2]`...). La correspondance entre le jeton et la
   vraie valeur est chiffrée et stockée à part, dans la table
   `mapping_entries`, jamais envoyée au LLM.
6. **Vérification humaine** — Pour les documents C2/C3, une personne valide
   ou bloque le document avant tout envoi au LLM.
7. **Question à l'IA** — Seul le texte masqué, et la question de
   l'utilisateur, partent vers le LLM. Le document original ne quitte
   jamais le serveur.
8. **Audit** — Chaque action (upload, validation, appel au LLM, blocage) est
   enregistrée dans un journal, sans donnée sensible en clair.

## Ce que contient le dépôt

| Fichier / dossier | Rôle |
|---|---|
| `app.py` | API FastAPI : upload, extraction, détection, masquage, classification, validation humaine, appel au LLM, journal d'audit |
| `llm_gateway.py` | Point de passage unique vers le LLM (API NVIDIA pour ce prototype) ; bloque l'envoi si le document n'est pas validé, si c'est du C3, ou si un secret/canari subsiste dans le texte masqué |
| `generators.py`, `generate_dataset.py`, `ner_data.py` | Génération des données fictives, annotations BIO à offsets exacts, provenance et splits par gabarit |
| `train_ner.py` | Fine-tuning local XLM-RoBERTa/CamemBERT et métriques seqeval par catégorie |
| `docs/ner-categories.md` | Catégories NER, provenance, entraînement local, corpus publics et limites |
| `migrations/001_initial.sql` | Schéma de base initial |
| `migrations/002_full_mvp.sql` | Schéma complet (détections, mapping, policies, audit, GRC) |
| `mockup/` | Maquette HTML/CSS/JS des écrans (tableau de bord, documents, détections) |
| `docs/architecture.md` | Architecture cible (processus, réseau, stockage) |
| `docs/data-model.md` | Modèle de données |
| `docs/threat-model.md` | Modèle de menaces |
| `docs/phase1-plan.md` | Plan de mise en œuvre |
| `docs/implementation-status.md` | État d'avancement réel vs prévu |
| `tests/test_security.py` | Tests sur la détection, la classification et le blocage du LLM |

## Installation

### Prérequis

- Python 3.10 ou plus
- MySQL ou MariaDB (XAMPP convient pour le développement local)
- Une clé API NVIDIA si vous voulez tester l'appel réel au LLM (facultatif
  pour tester le reste)

### Étapes

```bash
git clone https://github.com/ayaye-365/grc7.git
cd grc7
python -m venv venv
source venv/bin/activate        # sous Windows : venv\Scripts\activate
pip install -r requirements.txt
```

### Dataset et NER local

Générez d'abord 100 documents de validation (français, arabe, anglais) :

```bash
python generate_dataset.py --count 100 --seed 7 --output data/ner/sample
```

L'entraînement complet n'est pas lancé automatiquement. Après vérification
d'un corpus public/licence et préparation des splits, démarrez-le explicitement
sur la machine locale:

```bash
python generate_dataset.py --count 5000 --output data/ner/dataset --public-corpus chemin/vers/corpus.conll --public-license "licence" --public-attribution "source"
python train_ner.py --data data/ner/dataset --base-model xlm-roberta-base
```

Le modèle affiné peut être activé comme complément des règles avec
`GRC7_NER_MODEL_DIR=chemin/vers/models/grc7-ner`. Le chargement est local
uniquement. Voir [les catégories et le pipeline NER](docs/ner-categories.md)
pour les licences, seuils d'évaluation, commandes et estimation matérielle.

### Base de données

Démarrez MySQL/MariaDB (XAMPP : démarrer le module MySQL), puis créez la
base et jouez les migrations dans l'ordre :

```bash
mysql -u root -e "CREATE DATABASE IF NOT EXISTS grc7;"
mysql -u root grc7 < migrations/001_initial.sql
mysql -u root grc7 < migrations/002_full_mvp.sql
```

### Variables d'environnement

Créez un fichier `.env` ou exportez ces variables avant de lancer l'API :

```bash
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=
MYSQL_DATABASE=grc7

# Facultatif, seulement pour tester un vrai appel au LLM :
NVIDIA_API_KEY=votre_cle
NVIDIA_MODEL=nom_du_modele
```

Sans `NVIDIA_API_KEY`, l'appel au LLM est automatiquement bloqué — c'est
voulu, pas un bug.

### Lancer l'API

```bash
uvicorn app:app --reload
```

- Maquette : http://localhost:8000/
- API : http://localhost:8000/api/...
- Documentation interactive générée par FastAPI : http://localhost:8000/docs

## Comment tester

### Tests automatisés

```bash
pytest tests/ -v
```

Ces tests vérifient, sans toucher à la base de données :
- que les motifs (e-mail, téléphone marocain) sont bien détectés ;
- qu'un secret (`api_key=...`) est bien classé C3 ;
- que l'appel au LLM est bloqué sans configuration ;
- qu'un format non supporté (`.msg`) est rejeté proprement.

### Tester manuellement le flux complet

1. Préparez un fichier **avec des données fictives uniquement** (jamais une
   vraie donnée personnelle), par exemple un `.txt` contenant :
   ```
   Contact : Mme Khadija Test, khadija.test@exemple.com, +212 6 12 34 56 78
   RIB : 230123456789012345678901
   ```
2. Envoyez-le à l'API :
   ```bash
   curl -F "file=@exemple.txt" http://localhost:8000/api/documents
   ```
   La réponse donne un `document_id`, une `classification` et un nombre de
   détections.
3. Consultez les détections trouvées :
   ```bash
   curl http://localhost:8000/api/detections/<document_id>
   ```
4. Si le document est classé C2 ou C3, validez-le :
   ```bash
   curl -X POST http://localhost:8000/api/documents/<document_id>/review \
        -d "decision=valide"
   ```
5. Posez une question au LLM (nécessite une clé NVIDIA configurée) :
   ```bash
   curl -X POST http://localhost:8000/api/documents/<document_id>/llm \
        -d "question=Résume ce document"
   ```
6. Vérifiez le journal d'audit :
   ```bash
   curl http://localhost:8000/api/audit
   ```

### Ce qu'il faut vérifier à chaque test

- Le texte envoyé au LLM (visible dans `masked_text`) ne contient **aucune**
  vraie donnée, seulement des jetons `[TYPE_N]`.
- Un document non validé, ou classé C3, refuse l'appel au LLM
  (`LLMBlockedError`, HTTP 403).
- Un format corrompu ou non supporté passe en statut `non_analyse`, jamais
  `valide`.

## Règles de sécurité à ne jamais casser

1. Aucune donnée sensible en clair ne doit atteindre un fournisseur externe.
2. Le processus qui appelle le LLM ne doit jamais lire la table
   `mapping_entries`.
3. En cas de doute, d'échec d'analyse ou de panne d'un contrôle, l'envoi est
   bloqué — jamais autorisé par défaut.
4. La ré-identification (remplacer un jeton par la vraie valeur) se fait
   uniquement côté serveur, pour un utilisateur autorisé.

## Limites connues de ce prototype

Ce projet est un prototype de développement. Toute donnée utilisée doit être
synthétique, jamais une vraie donnée sensible.

- Aucun checkpoint NER GRC7 affiné n'est inclus. Le pipeline local de génération,
  entraînement et chargement est disponible, mais il faut fournir un corpus
  public dont la licence a été vérifiée et exécuter l'entraînement localement.
- Le modèle spaCy fourni reste une baseline; ses résultats ne garantissent pas
  les seuils de rappel visés, en particulier pour l'arabe.
- L'OCR (lecture du texte dans les images et les scans) n'est pas encore
  branché : les images sont actuellement rejetées.
- Un seul client (tenant) est géré pour l'instant ; l'isolation
  multi-clients reste à construire et à tester.
- Le code tourne en un seul programme ; la séparation en plusieurs
  processus isolés (décrite dans `docs/architecture.md`) n'est pas encore
  faite.

## Documents de référence

- [Architecture cible](docs/architecture.md)
- [Modèle de données](docs/data-model.md)
- [Modèle de menaces](docs/threat-model.md)
- [Plan de mise en œuvre](docs/phase1-plan.md)
- [État d'avancement](docs/implementation-status.md)