# Etat d'implementation — Phase 1 à 8

## Implémenté et exécuté

- Base MariaDB `grc7` via XAMPP.
- API FastAPI avec upload, détection, masquage, revue, audit et tableau de bord.
- Stockage chiffré des fichiers originaux hors dossier web.
- Table de correspondance chiffrée séparée.
- Formats PDF, DOCX, XLSX, PPTX, TXT, CSV, EML et ZIP.
- Détection regex des e-mails, téléphones marocains, IBAN/RIB, cartes, adresses IP, ICE, clés API et clés privées.
- Heuristique minimale pour noms introduits par une civilité.
- Blocage du LLM NVIDIA sans clé, modèle ou validation du document.
- Tout document avec détection attend une revue; les documents C3 sont bloqués.
- Re-détection du texte masqué et de la question juste avant la passerelle.
- Appels NVIDIA désactivés par défaut; activation explicite nécessaire après rotation des clés.
- Interface responsive avec écrans accueil, upload, documents, risques, conformité, assistant, audit et administration.
- Valeurs du tableau de bord lues directement depuis MariaDB.
- Tests automatisés pour détection, secrets C3 et blocage du fournisseur.

## Limites connues

- OCR Tesseract/PaddleOCR non encore intégré.
- NER local multilingue complet non encore intégré.
- Extraction MSG non encore intégrée.
- SSO/MFA et permissions par rôle non encore intégrés.
- Antivirus local et sandbox du worker non encore intégrés.
- Haute disponibilité, Vault/KMS, sauvegardes automatiques et suppression de sauvegardes non encore intégrés.
- NVIDIA API n'est pas appelée sans `NVIDIA_API_KEY` et `NVIDIA_MODEL`.
- Les tests peuvent utiliser uniquement des données synthétiques.

## Configuration NVIDIA

Variables dans `.env.example`:

- `NVIDIA_API_KEY`
- `NVIDIA_BASE_URL`
- `NVIDIA_MODEL`

La clé ne doit jamais être commitée. C3, document non validé, texte non masqué ou panne de contrôle bloquent la requête.
