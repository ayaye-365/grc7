# GRC7 — Phase 1

Prototype de plateforme GRC pour ingestion, détection, masquage et assistance LLM sécurisée.

Cette phase livre le cadrage, pas un système de production. Toute donnée utilisée doit être synthétique.

## Livrables

- [Architecture cible](docs/architecture.md)
- [Modèle de données](docs/data-model.md)
- [Modèle de menaces](docs/threat-model.md)
- [Plan de mise en oeuvre](docs/phase1-plan.md)
- [Maquette HTML](mockup/index.html)

## Maquette

Ouvrir `mockup/index.html` directement dans un navigateur moderne. La maquette illustre les écrans et les flux prévus; elle ne traite aucun document réel.

## Configuration locale

L'application charge `.env` au démarrage. Ce fichier est ignoré par Git.
Après avoir révoqué toute clé NVIDIA publiée et créé une nouvelle clé, renseignez
`NVIDIA_API_KEY` dans `.env`, positionnez `NVIDIA_API_ENABLED=true`, puis redémarrez l'API.
Les appels distants sont désactivés par défaut. Le modèle initial est
`meta/llama-3.1-8b-instruct`; vérifiez qu'il est disponible dans votre compte NVIDIA.
La route `/api/config/status` indique uniquement si les champs sont configurés,
sans renvoyer leurs valeurs.

## Contraintes fondatrices

1. Aucune donnée sensible en clair ne peut atteindre un fournisseur externe.
2. Le processus passerelle LLM n'a aucun accès à la table `mapping_entries`.
3. Toute entrée ou sortie est bloquée en cas de doute ou de panne de contrôle.
4. La ré-identification est effectuée côté serveur, séparément de la passerelle LLM, uniquement pour un utilisateur autorisé.
