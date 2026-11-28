---
id: overview
title: CyTools_AIChat
description: Discutez avec des agents en ligne de commande, des fournisseurs HTTP ou un modèle GGUF local. Gardez plusieurs conversations en onglets et ajoutez la dictée ou la lecture des réponses lorsque les moteurs correspondants sont instal
section: Guide
order: 0
previous:
next: installation#start
sourceRevision: 24a84891136d46c6
---

Discutez avec des agents en ligne de commande, des fournisseurs HTTP ou un modèle GGUF local. Gardez plusieurs conversations en onglets et ajoutez la dictée ou la lecture des réponses lorsque les moteurs correspondants sont installés.

## Premiers pas {#getting-started}

Suivez ce parcours avec un exemple court ou jetable avant de lancer un traitement important.

```steps
{"items": [{"title": "Connecter un fournisseur", "body": "Ouvrez Providers et lancez la détection. Sélectionnez un fournisseur installé et connecté, ou configurez sa connexion API.", "result": "Le fournisseur devient disponible dans le sélecteur de la conversation.", "troubleshooting": "Consultez son état dans **Fournisseurs**. Si un compte est nécessaire, connectez-vous dans l’application du fournisseur."}, {"title": "Choisir le modèle", "body": "Pour un modèle local, installez le moteur CPU ou CUDA et des poids compatibles dans Models. Vérifiez le fournisseur et le modèle sélectionnés dans l’en-tête de la conversation.", "result": "L’en-tête de la conversation indique le fournisseur et le modèle qui répondront.", "troubleshooting": "Pour llama.cpp, vérifiez que le moteur et le modèle choisi sont installés."}, {"title": "Envoyer un message d’essai", "body": "Créez un onglet de conversation, saisissez un message et envoyez-le. Utilisez l’annulation pour arrêter une réponse ; exportez la conversation pour en conserver une copie séparée.", "result": "Une réponse apparaît. Vous pouvez arrêter la génération ou exporter la conversation."}]}
```

```diagram
{"type": "flow", "title": "Premier parcours", "description": "Visualisez les étapes qui précèdent le premier résultat.", "nodes": [{"id": "step-1", "label": "Connecter un fournisseur", "x": 0, "y": 0}, {"id": "step-2", "label": "Choisir le modèle", "x": 285, "y": 0}, {"id": "step-3", "label": "Envoyer un message d’essai", "x": 570, "y": 0}], "edges": [{"from": "step-1", "to": "step-2"}, {"from": "step-2", "to": "step-3"}]}
```

[Lire le guide d’utilisation](doc:guide-lisez-moi).

## Choisir une rubrique {#topics}

- [Installation et modèles](doc:installation)
- [Réglages et configurations enregistrées](doc:settings)
- [Résoudre un problème](doc:troubleshooting)
- [Automatisation et API](doc:operations)
