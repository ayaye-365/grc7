# Modèle de menaces — Phase 1

## Actifs

- Documents originaux et pièces jointes.
- Correspondances pseudonymes/originales.
- Clés de chiffrement et secrets.
- Texte masqué envoyé à Ollama.
- Réponses de l'assistant et citations.
- Historique GRC, audit et preuves.
- Identité des utilisateurs et droits inter-clients.

## Hypothèses

- Le serveur on-premise est administré de manière sécurisée.
- Ollama est exécuté sans voie réseau externe.
- La machine dispose d'un antivirus local et d'une mise à jour maintenue.
- Les extensions de navigateur ne reçoivent pas de données sensibles.

## Menaces prioritaires

### Fuite vers un LLM ou un service externe

Prévention:
- seule la passerelle a accès à Ollama;
- la passerelle n'a aucun accès au Mapping;
- filtrage final strict avant envoi;
- egress réseau bloqué ailleurs;
- aucun contenu en clair dans les questions, noms de fichier ou historique non contrôlé.

Détection:
- test canari;
- journaux de flux réseau;
- analyse du payload sortant avant appel.

### Accès inter-clients

Prévention:
- `tenant_id` obligatoire sur chaque requête et ligne sensible;
- clés séparées par tenant;
- tests de matrice d'autorisation;
- stockage et index vectoriels scopés.

### Injection de prompt

Prévention:
- tout contenu documentaire est marqué comme donnée non instructive;
- instructions applicatives séparées du contenu;
- aucune commande issue du document n'est interprétée;
- validation humaine des actions proposées.

### Fichier malveillant

Prévention:
- type réel vérifié;
- taille maximale;
- antivirus;
- protection contre les bombes ZIP;
- désactivation ou refus des macros;
- sandbox/isolation du worker si possible.
- échec sécurisé vers `Non analysé` ou `Échec`.

### Compromission du Mapping

Prévention:
- chiffrement séparé;
- service limité;
- aucune lecture depuis la passerelle;
- accès break-glass motivé;
- journal sans valeur ré-identifiée.

### Logs ou erreurs sensibles

Prévention:
- liste de champs autorisés;
- redaction automatique;
- pas de stack traces incluant du contenu;
- identifiants opaques;
- tests canari sur logs et traces.

### Panne de contrôle, OCR, NER ou coffre

Prévention:
- panne = refus ou blocage;
- aucun défaut permissif;
- reprise idempotente;
- état explicite de chaque service;
- aucune validation automatique si un contrôle obligatoire échoue.

### Ré-identification abusive

Prévention:
- droits vérifiés;
- motif et opération autorisés;
- liaison à la session, au document et à la politique;
- ré-identification uniquement dans la réponse finale autorisée.

## Tests obligatoires

- Canaris absents de toutes les requêtes Ollama et tous les logs.
- Aucun endpoint ne peut joindre `mapping_entries` depuis la passerelle.
- Matrice de rôles et isolation inter-clients.
- Prompt injection dans fichiers et questions.
- Archives récursives, zip bombes, macros et fichiers corrompus.
- Pannes OCR/NER/coffre/file: aucune sortie LLM.
- Révocation d'accès durant une session.
- Export irréversible: absence de texte, OCR, métadonnées et Mapping.
