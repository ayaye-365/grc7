# Catégories NER et pipeline local

## Catégories reconnues

Le schéma conserve les catégories des règles déjà présentes dans `app.py`.
Les noms canoniques du dataset sont ceux de la première colonne; les alias
historiques de l'API sont conservés pour ne pas casser les détections existantes.

| Catégorie du dataset | Alias API existant | Exemple de données synthétiques | Détection prioritaire |
|---|---|---|---|
| `PERSONNE` | `PERSONNE` | Nom Faker suivi d'un identifiant `Test` unique | NER local et civilités |
| `CIN` | `CIN_MAROC` | CIN à deux lettres et six chiffres; préfixe `ZZ` réservé au test | Expression régulière, puis NER |
| `PASSEPORT` | `PASSEPORT` | Identifiant préfixé par `TEST` | Expression régulière, puis NER |
| `TELEPHONE` | `TELEPHONE_MAROC` | Numéro marocain de démonstration | Expression régulière, puis NER |
| `RIB` | `RIB_MAROC` | 24 chiffres: banque (3), agence (3), compte (16), clé (2) | Expression régulière prioritaire |
| `IBAN` | `IBAN` | `MA00` suivi du RIB de test | Expression régulière prioritaire |
| `ADRESSE` | `ADRESSE_POSTALE` | Adresse Faker rendue unique et explicitement fictive | Expression régulière, puis NER |
| `DATE_NAISSANCE` | `DATE_NAISSANCE` | Date au format jour/mois/année | Expression régulière, puis NER |
| `ICE` | `ICE` | 15 chiffres avec préfixe de test non attribué `000` | Expression régulière prioritaire |
| `EMAIL` | `EMAIL` | Domaine réservé `.invalid` | Expression régulière prioritaire |
| `CARTE_BANCAIRE` | `CARTE_BANCAIRE` | Numéro de carte de test documenté par les fournisseurs de paiement | Expression régulière, puis NER |
| `ADRESSE_IP` | `ADRESSE_IP` | Adresse réservée à la documentation (`192.0.2.1`) | Expression régulière, puis NER |
| `API_KEY` | `API_KEY` | Marqueur `TEST` non secret | Expression régulière, puis NER |
| `CLE_PRIVEE` | `CLE_PRIVEE` | En-tête PEM de démonstration, sans clé ni contenu cryptographique | Expression régulière, puis NER |
| `PLAQUE_MAROC` | `PLAQUE_MAROC` | Plaque contenant une séquence de test | Expression régulière, puis NER |
| `SALAIRE` | `SALAIRE` | Montant fictif en MAD | Expression régulière, puis NER |

Les catégories du dataset sont encodées en BIO (`B-CIN`, `I-CIN`, `O`, etc.).
Les offsets sont des intervalles de caractères `[début, fin)` dans le texte
complet. Les expressions régulières existantes restent prioritaires, notamment
pour RIB, IBAN, e-mail et ICE; le modèle local ajoute des détections lorsqu'elles
ne recouvrent pas une détection regex.

Les valeurs de test utilisent des espaces de noms non attribués ou des valeurs
de documentation et des marqueurs fictifs. Le générateur ne crée pas de valeurs
de compte bancaire ou d'identité destinées à être utilisées dans le monde réel.
Faker est utilisé pour varier les noms et les adresses, avec un marqueur unique
`Test`/`TEST` qui rend chaque valeur complète reconnaissable comme fictive.

## Génération et séparation des données

```bash
python generate_dataset.py --count 100 --seed 7 --output data/ner/sample
```

Le script produit `train.jsonl`, `validation.jsonl`, `test.jsonl` et un
`manifest.json`. Les 100 documents synthétiques couvrent des contrats,
factures, e-mails, CV et attestations en français, arabe et anglais. Les
gabarits sont répartis par identifiant avant le split: aucun même gabarit ne
peut se trouver dans plusieurs ensembles. Les phrases, offsets, tokens et tags
BIO sont générés ensemble sans annotation manuelle.

Un corpus public n'est pas redistribué avec le dépôt. Pour l'ajouter, fournir
un fichier CoNLL/WikiNER dont la provenance et les conditions d'utilisation ont
été vérifiées; préciser les mentions exactes de licence et d'attribution:

```bash
python generate_dataset.py --count 5000 --output data/ner/dataset \
  --public-corpus chemin/vers/corpus.conll \
  --public-license "licence vérifiée de la version téléchargée" \
  --public-attribution "source et citation requises par cette licence"
```

Le lecteur accepte le format CoNLL (token et étiquette, séparés par ligne) et
WikiNER (`token|POS|étiquette`). Les entités `PER` du corpus public sont
alignées sur `PERSONNE`; les autres tags sont conservés comme `O`. Les exemples
publics et les valeurs synthétiques gardent leur source et leur provenance dans
le JSONL. Il faut vérifier que la licence de la version choisie autorise bien
l'usage prévu avant de l'incorporer ou de redistribuer le modèle.

## Entraînement et évaluation

`train_ner.py` affine `xlm-roberta-base` avec PyTorch et Transformers. Il
entraîne uniquement sur la machine, enregistre le modèle dans `models/grc7-ner`
et calcule avec seqeval précision, rappel et F1 par catégorie sur le split test.
Les poids de base doivent être présents dans le cache ou dans un chemin local;
`--allow-model-download` autorise explicitement leur téléchargement préalable,
mais aucun service d'entraînement distant n'est appelé.
Le script refuse par défaut un jeu sans exemples publics; il faut d'abord
générer le dataset avec un corpus public vérifié comme indiqué ci-dessus.

```bash
python train_ner.py --data data/ner/dataset --base-model xlm-roberta-base
```

Les seuils de suivi affichés sont 99 % de rappel pour CIN, ICE et RIB, et 95 %
pour PERSONNE. Ce sont des objectifs à mesurer, pas une garantie du modèle.
Un échantillon de 100 documents est destiné à valider le format et l'exécution,
pas à démontrer ces niveaux de rappel. Une validation de production exige un
jeu de test indépendant, représentatif, vérifié humainement et strictement
synthétique/anonymisé.

Pour un smoke test explicitement synthétique sans corpus public, le script
accepte `--allow-synthetic-only`:

```bash
python train_ner.py --data data/ner/sample --allow-synthetic-only --epochs 1
```

Cette option ne doit pas être utilisée pour la préparation du modèle de
production.

Pour 5 000 documents (environ 100–250 tokens par document, trois époques),
prévoir à titre indicatif:

- GPU local avec 12 Go de VRAM ou plus: environ 1 à 4 heures;
- CPU moderne 8 cœurs et 32 Go de RAM: une à plusieurs journées, typiquement
  24 à 72 heures ou davantage.

Le temps varie selon la longueur des textes, le nombre de langues, le matériel,
la taille du lot et la vitesse de stockage. CamemBERT peut être choisi avec
`--base-model camembert-base` pour un corpus strictement français; il ne
convient pas au corpus arabe/anglais.

## Corrections humaines

L'écran de vérification accepte une correction dans un champ séparé, à partir
d'une phrase entièrement synthétique et de la sélection exacte de la valeur.
La collecte est désactivée par défaut. Pour l'activer localement, définir
`GRC7_NER_CORRECTIONS_ENABLED=true`; les corrections sont ajoutées à
`data/ner/corrections.jsonl`, au même format que le dataset et regroupées par
gabarit normalisé. Aucune valeur de document réel ne doit être saisie dans ce
flux. Le fichier et les modèles entraînés sont exclus de Git.

Pour réentraîner ultérieurement, intégrer le JSONL de corrections au dataset,
refaire les splits par gabarit puis exécuter `train_ner.py`:

```bash
python generate_dataset.py --count 5000 --output data/ner/dataset \
  --public-corpus chemin/vers/corpus.conll \
  --public-license "licence vérifiée" \
  --public-attribution "source et citation" \
  --corrections data/ner/corrections.jsonl
python train_ner.py --data data/ner/dataset --base-model xlm-roberta-base
```

Les poids pré-entraînés et le modèle final restent locaux.

Le checkpoint expérimental `storage/ner-smoke-model` est chargé automatiquement
comme complément des règles lorsqu'il est présent sur le disque. Il n'était
entraîné qu'une époque sur 100 documents synthétiques et ses rappels observés
sont nuls sur ce smoke test; il doit donc être remplacé avant toute validation
de production. Pour désactiver explicitement ce chargement automatique, définir
`GRC7_NER_MODEL_DIR=` vide ou démarrer avec une valeur de chemin différente.
