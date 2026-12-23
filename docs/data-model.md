# Modèle de données — Phase 1

## Entités principales

### Tenant

Tenant client isolé. Chaque clé de chiffrement et chaque jeu de données doivent être scopés par `tenant_id`.

### User et Role

Utilisateur SSO/MFA, rôles administrateur, DPO, auditeur, analyste et lecteur.

### Document

- `id`, `tenant_id`, `status`, `classification`, `original_hash`
- `original_path` chiffré hors accès web
- `masked_version_hash`, `last_rule_version`
- `created_by`, `created_at`, `validated_at`

Statuts: reçu, analyse, à vérifier, validé, bloqué, échec, non analysé.

### Artifact

Partie ou pièce jointe liée à un document. Contient le format réel, les métadonnées minimales, la page/feuille/entrée source, le hash et son statut d'extraction.

### Extraction

Unités de texte localisées: page, section, ligne, tableau, feuille ou pièce jointe.

### Detection

- `id`, `tenant_id`, `document_id`, `artifact_id`
- `type`, `category`, `page`, `position`
- `confidence`, `method`, `policy_action`
- `masked_preview`, jamais la valeur complète

La valeur complète ne doit pas être stockée dans cette entité.

### MappingEntry

- `id`, `tenant_id`, `document_id` ou `folder_id`
- `token`, `entity_type`, `encrypted_value`, `key_id`, `created_at`
- La valeur correspondante est chiffrée par tenant.
- Accès réservé au worker ingestion/détection et au service de ré-identification.
- Interdit au processus passerelle LLM.
- Interdit aux logs, API liste et exports sans besoin spécial.

### Review

Décision humaine, corrections, faux positifs, ajout manuel, motif de retrait spécial et horodatage.

### Policy

Version approuvée, règles par type/catégorie/niveau, action autoriser, masquer, généraliser, supprimer ou bloquer.

### AuditEvent

Identifiant infalsifiable, tenant, acteur, action, cible, horodatage, provenance et résultat.
Aucune valeur originale ou question sensible n'est enregistrée.

## Entités GRC

Traitement, finalité, base juridique, destinataires, durée de conservation, risque, propriétaire, mesure, référentiel, contrôle, preuve, politique, approbation, audit, constat, incident, échéance et notification.

## Relations

```text
Tenant 1..n Documents
Tenant 1..n Users
Document 1..n Artifacts
Document 1..n Detections
Document 1..n Reviews
Document 1..n MappingEntries
Document 1..n AuditEvents
Policy 1..n Detections
Document n..m Controls
Risk n..m Controls
```

## Règles d'intégrité

- Toute modification du document ou des règles invalide la validation précédente.
- Une détection C2/C3 exige une revue humaine.
- Une réponse masquée est liée à un document, une empreinte, une politique et une version de règle.
- Le mapping doit être isolé par tenant et supprimé avec le document selon la politique de conservation.
