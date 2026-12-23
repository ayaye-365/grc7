# Plan de phase 1

## Livrable réalisé

- Architecture de référence.
- Modèle de données logique.
- Modèle de menaces initial.
- Maquette statique de navigation.
- Décisions techniques à valider avant implémentation.

## Maquette

La maquette couvre:
- tableau de bord;
- upload;
- liste des documents;
- vérification côte à côte;
- assistant IA masqué;
- administration;
- terminal de pipeline.

Elle est clairement identifiée comme maquette sans comportement de traitement réel.

## Points de validation requis

1. Structure des rôles et droits.
2. Emplacement exact du service de ré-identification.
3. Formats initiaux prioritaires.
4. Modèle Ollama retenu et modèle NER local.
5. Rétention par tenant.
6. Source du certificat et du coffre local.
7. Hors-scope de la phase 1.

## Hors-scope

- Authentification réelle.
- Upload réel.
- Détection réelle.
- Fourniture de données réelles.
- Appels LLM réels.
- Déploiement Kubernetes ou haute disponibilité.

## Critères de sortie

- Les flux réseau rendent impossible l'accès du LLM au Mapping.
- Le modèle de menaces couvre les actifs et pannes critiques.
- Les écrans de travail sont accessibles et responsive.
- Les décisions open-source ont leurs licences documentées avant implantation.
- Une revue humaine approuve l'architecture avant la phase 2.
