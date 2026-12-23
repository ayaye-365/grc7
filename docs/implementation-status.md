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
- NER local spaCy `xx_ent_wiki_sm` 3.8.0: le code du modèle est MIT; ses données WikiNER sont CC BY 4.0. Le modèle multilingue n'est pas une garantie de rappel, notamment pour l'arabe.
- Pipeline de dataset synthétique BIO, split groupé par gabarit, fine-tuning local Transformers/seqeval et branchement facultatif du modèle entraîné dans les détections.
- Checkpoint smoke `storage/ner-smoke-model` activé en complément des regex et de spaCy; il reste expérimental (1 époque sur 100 documents synthétiques, F1 observé à 0 %) et ne remplace aucune règle fixe.
- Import CoNLL/WikiNER local avec provenance/licence obligatoire; aucun corpus public n'est redistribué par le dépôt.
- Collecte de corrections NER désactivée par défaut et explicitement limitée aux phrases synthétiques.
- Mesure de régression synthétique des détecteurs ciblés: 11/11 exemples (100 %); ce résultat ne représente pas la précision/rappel en production.
- Interface responsive avec écrans accueil, upload, documents, risques, conformité, assistant, audit et administration.
- Valeurs du tableau de bord lues directement depuis MariaDB.
- Tests automatisés pour détection, secrets C3 et blocage du fournisseur.

## Limites connues

- OCR Tesseract/PaddleOCR non encore intégré.
- Aucun checkpoint NER GRC7 affiné n'est distribué; le fine-tuning exige un corpus public vérifié et les poids XLM-RoBERTa/CamemBERT localement disponibles.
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
