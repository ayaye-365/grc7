# Architecture cible — Phase 1

## 1. Objectif

Fournir une plateforme GRC on-premise qui conserve les documents originaux isolés des services, masque les données avant toute assistance IA et bloque toute sortie lorsque les contrôles échouent.

## 2. Hypothèses validées

- Hébergement: Linux on-premise.
- LLM initial: Ollama local.
- Charge: prototype inférieur à 100 documents par mois.
- Budget initial: open-source.
- Langues: français, arabe et anglais.
- Base locale du prototype: MariaDB fourni par XAMPP. PostgreSQL reste l'option cible pour la production due à ses garanties avancées d'isolation, sauvegarde et transactions.

## 3. Découpage des processus

```text
Navigateur
  |
  v
API FastAPI
  |-- dossier ingéré, métadonnées, utilisateurs, politiques
  |-- gestion des documents et état de validation
  |
  +--> Worker ingestion/détection
  |      |-- extraction
  |      |-- OCR local
  |      |-- détection locale
  |      |-- masquage
  |      +--> accès au coffre de correspondances
  |
  +--> Service ré-identification
  |      |-- autorisé uniquement après validation LLM
  |      +--> accès limité à Mapping
  |
  +--> Passerelle LLM locale
         |-- reçoit uniquement texte/question masqués
         |-- aucun accès base Mapping
         |-- aucune sortie réseau externe
         |-- injection des données comme contenu
```

## 4. Services

### API FastAPI

- Authentification, autorisations, politiques et validation.
- Gestion des documents, statuts, annotations et journaux.
- N'accepte jamais de données en clair dans les traces.
- Ne transmet à la passerelle que la sortie finale du contrôle masqué.

### Worker ingestion/détection

- Extraction PDF, Office, images, e-mails, archives et pièces jointes.
- OCR Tesseract en priorité, PaddleOCR pour les cas nécessitant une meilleure couverture arabe.
- Détection Microsoft Presidio, expressions régulières et NER local.
- Création des jetons cohérents et écriture isolée dans la table `mapping_entries`.
- Produit une représentation masquée vérifiable sans modifier l'original.

### Service de ré-identification

- Hébergé dans le périmètre API/processeur de confiance.
- Vérifie les droits, le document, l'état validé et la provenance de la réponse.
- Lit les correspondances uniquement pour remplacer les jetons dans la réponse destinée à l'utilisateur autorisé.
- Ne reçoit aucune opération ni donnée provenant directement d'une sortie réseau externe.

### Passerelle LLM

- Seul service autorisé à appeler Ollama.
- Aucun accès réseau externe; bind réseau local uniquement.
- Aucun accès au PostgreSQL de correspondances, au stockage des originaux ou au coffre.
- Accès `Mapping` formellement interdit: aucun rôle SQL, aucune clé réseau, aucune route applicative ni secret permettant de lire ou écrire la table `mapping_entries`.
- Reçoit: texte masqué, question masquée, consigne système structurée et métadonnées non sensibles.
- Rejette les entrées si validation, politique, contrôle final ou droits sont invalides.

## 5. Stockage

- PostgreSQL pour métadonnées, détection, politiques, GRC et audit.
- Fichiers originaux dans un dossier chiffré hors du dossier web.
- Clés applicatives dans le coffre local ou un KMS; séparation des clés par tenant.
- Fichiers temporaires OCR supprimés dès la fin du traitement.
- Backups chiffrés avec tests de restauration.

## 6. Flux principal

1. Upload reçu et vérifié par type réel, taille, antivirus, archive et macro.
2. Le worker extrait intégralement le contenu autorisé.
3. Le moteur détecte, classifie et applique les actions de politique.
4. Le worker produit une vue masquée et une empreinte cryptographique du contenu masqué.
5. Un humain vérifie les détections C2/C3.
6. Le contrôle final rejette toute fuite détectée ou toute erreur.
7. La passerelle reçoit le texte masqué et l'interrogation filtrée.
8. Ollama produit une réponse masquée.
9. Le service de ré-identification vérifie les droits puis remplace les jetons autorisés.
10. La réponse est auditable sans écrire de valeur sensible dans les logs.

## 7. Réseau

- Le conteneur ou le système hôte de la passerelle n'a aucune route vers l'internet.
- Seule la passerelle peut accéder à Ollama sur l'interface loopback ou réseau privé local.
- API, worker, PostgreSQL et stockage utilisent des comptes d'accès distincts.
- PostgreSQL ne doit pas être accessible depuis les processus de rendu ou LLM.

## 8. Bibliothèques à confirmer avant usage

- Microsoft Presidio: licences Apache-2.0 à vérifier sur la version retenue.
- FastAPI/Pydantic/Uvicorn: versions maintenues compatibles.
- Tesseract OCR: licence Apache-2.0 et paquet/outil système sous licence disponible.
- PaddleOCR: dépendances et licences à auditer avant activation.
- Ollama: licence du runtime et du modèle à documenter par modèle sélectionné.
- python-docx, openpyxl, python-pptx, pypdf, PyMuPDF: versions et licences à vérifier dans le manifeste.
