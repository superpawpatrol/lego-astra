# Astra · Atelier de construction

Astra crée une maquette BrickLink Studio à partir de votre inventaire. Vous pouvez essayer une petite maison sans compte ni clé. Pour imaginer d’autres objets, connectez le modèle de votre choix.

![Petite maison générée avec le set exemple](examples/maison.png)

## Première installation sur Windows 10 ou 11 en 64 bits

1. Installez [BrickLink Studio 2.0](https://www.bricklink.com/v3/studio/download.page). Ouvrez-le une première fois, laissez les bibliothèques se mettre à jour et fermez-le.
2. Installez [Python 3.12 pour Windows x64](https://www.python.org/downloads/release/python-31210/) avec le lanceur **py** puis [Git pour Windows](https://git-scm.com/download/win) en conservant les options proposées.
3. Récupérez [l’archive ZIP du projet](https://github.com/superpawpatrol/lego-astra/archive/refs/heads/main.zip). Faites un clic droit sur l’archive, choisissez **Extraire tout** puis ouvrez le dossier qui contient **Installer.cmd**. Choisissez un dossier court dans vos Documents, accessible en écriture. Ne lancez rien depuis l’archive.
4. Double-cliquez sur **Installer.cmd** avec Internet disponible. Attendez la mention « Installation terminee ». Cette opération télécharge les dépendances dans le dossier du projet. Elle ne modifie pas Studio.
5. Pour chaque utilisation, double-cliquez sur **Lancer.cmd**. Laissez la console ouverte pendant la session.

## Construire la maison, sans API

1. Gardez **Exemple local** et le set de 21 pièces déjà affiché. L’image initiale est un aperçu.
2. Cliquez sur **Envoyer** avec la demande « Construis une petite maison ». Les contrôles et les rendus peuvent prendre une minute ou davantage.
3. Le résultat attendu est une maison de 19 pièces en sept étapes. Il reste une brique jaune 3001 et une brique noire 3005. La fenêtre affiche la dernière étape. Utilisez **Préc.** et **Suiv.** pour parcourir le montage et cochez **Ajouts en rose** pour repérer les nouvelles pièces.
4. Cliquez sur **Notice** pour lire le guide dans votre navigateur. Pour un PDF, choisissez **Ctrl + P**, puis **Enregistrer au format PDF**. Conservez les images PNG dans le même dossier que la notice.
5. Cliquez sur **Ouvrir dans Studio**. Vérifiez la présence des sept étapes dans Studio. Le bouton **Dossier** affiche aussi le fichier LDraw et les listes de pièces.

## Créer librement avec l’IA

Cliquez sur **Configuration IA**. Si Windows le demande, choisissez le Bloc-notes pour ouvrir le fichier local `config.json`. Modifiez uniquement les valeurs entre guillemets, puis enregistrez. Les paramètres sont relus à chaque envoi. Un fournisseur compatible avec **Chat Completions** et les réponses JSON en texte est nécessaire.

Pour travailler entièrement en local avec un serveur déjà lancé sur votre PC, par exemple llama.cpp, adaptez le nom du modèle et le port.

```json
{
  "base_url": "http://127.0.0.1:8080/v1",
  "model": "nom-du-modele-charge",
  "api_key": "",
  "caveman": true,
  "attempts": 3
}
```

Pour une API distante, utilisez son adresse HTTPS de base, son identifiant de modèle et sa clé. Astra ajoute automatiquement `/chat/completions`. La variable d’environnement `ASTRA_API_KEY` peut remplacer une clé distante vide. La clé inscrite dans le fichier reste en clair. Ne partagez jamais ce fichier. Le modèle distant reçoit la demande, le stock admissible et ses dimensions, les trois derniers échanges et, en cas de correction, la proposition refusée et son diagnostic. Chaque essai peut être facturé par votre fournisseur. Aucun autre abonnement n’est requis.

Sélectionnez **Assistant IA**, puis envoyez par exemple « Construis un petit phare avec un socle large ». Vous pouvez demander une modification ou une variante. Chaque nouveau plan remplace le modèle actif et repart du set initial. Les constructions précédentes restent dans leurs propres dossiers. Pour assembler un deuxième objet uniquement avec les pièces non utilisées, importez le fichier des pièces restantes. Changer de mode ou de set réinitialise la discussion.

## Utiliser vos pièces

- **Set vide** permet de repartir de zéro. Cliquez sur **+ Ajouter** puis indiquez la référence LDraw, le code couleur LDraw et la quantité. Pour corriger une ligne, retirez-la puis saisissez-la à nouveau.
- **Importer CSV / XML** remplace le set après lecture complète. **Enregistrer** conserve le set entier au format CSV. Sauvegardez vos saisies avant de remplacer le set ou de fermer la fenêtre.
- En CSV UTF-8, les colonnes peuvent être séparées par une virgule ou un point-virgule. Utilisez des codes **LDraw**. Le noir vaut 0, le bleu 1, le vert 2, le rouge 4 et le jaune 14. Voir [le CSV exemple](examples/maison.csv).
- En XML **BrickLink**, utilisez une liste INVENTORY de pièces P, avec ITEMID, COLOR et MINQTY ou QTY. Les couleurs BrickLink ne sont pas les codes LDraw. Astra les convertit via les tables de Studio. Voir [le XML équivalent](examples/maison.xml).
- Les doublons identiques s’additionnent. Les fichiers dépassant 2 Mo, les quantités non entières ou non positives et les couleurs héritées sont refusés. Les références ou couleurs non vérifiables sont exclues des propositions IA.

## Résultats et limites

Chaque réussite crée un dossier daté dans `sorties`. Il contient `modele.io`, `modele.ldr`, `notice.html`, deux vues PNG par étape, `set.csv`, `utilisees.csv`, `restantes.csv`, `plan.json` et `controles.json`. Les ajouts en rose servent uniquement au repérage.

Le modèle IA choisit les pièces, positions et étapes. Astra vérifie le cumul par référence et couleur avant toute pose, puis appelle le serveur Studio en Python. Après chaque étape, il contrôle les collisions, les connexions, les couleurs et la nomenclature réelle. Tous les contrôles sont répétés sur le LDraw final. Si une étape échoue, l’IA peut corriger son plan dans la limite de 1 à 5 essais. En cas d’échec définitif, aucun nouveau modèle n’est publié. Le mode exemple utilise un plan local fixe et n’appelle aucun modèle.

Cette version vise les petites constructions classiques, jusqu’à 200 pièces et 40 étapes, avec rotations horizontales par quarts de tour. Les attaches simplement supposées, les géométries manquantes et les couleurs inconnues bloquent la validation. Le contrôle géométrique applique les tolérances du serveur amont. Il ne garantit ni la résistance mécanique, ni la stabilité, ni la fidélité artistique à votre demande. Les modifications faites ensuite dans Studio ne sont pas réimportées.

## Dépannage

| Problème | Action |
| --- | --- |
| Studio absent | Vérifiez le dossier par défaut `C:\Program Files\Studio 2.0`. Sinon, ouvrez « Modifier les variables d’environnement pour votre compte » dans Windows, créez `STUDIO_DIR` avec le dossier contenant Studio.exe puis relancez Astra. |
| Clé ou modèle manquant | Complétez la configuration ou revenez à Exemple local et Set exemple. |
| Erreur de fournisseur | Vérifiez le modèle, l’adresse, la clé et le quota. Pour une IA locale, vérifiez que le serveur fonctionne. |
| Set vide ou insuffisant | Ajoutez des pièces, vérifiez les codes de couleur ou demandez un objet plus petit. |
| Téléchargement interrompu | Relancez Installer.cmd. Si le serveur est incomplet, renommez le dossier vendor puis réessayez. |
| Caveman indisponible | La requête utilise le JSON complet. Relancez l’installation pour rétablir la compression. |

## Intégrations et essais

Le programme démarre par `python -m astra`. L’installation utilise un environnement Python 3.12 isolé et clone [BrickLink Studio MCP](https://github.com/kacper673/BrickLink-Studio-MCP/tree/3b3668b73c8dde949f3a0585c436a01657db07f2) (MIT, Kacper Raczka) sous `vendor`, sans modification. Elle installe [Caveman MCP](https://github.com/JuliusBrussee/caveman/tree/main/mcp) (Apache 2.0, Julius Brussee), binaire x64 bin-v5.1.0 contrôlé par empreinte. Les appels stdio encodent et redécodent le catalogue. Le format TOON est retenu uniquement si les données sont identiques et le texte plus court. La réduction réelle du nombre de jetons dépend du modèle.

Pour vérifier votre installation Windows, double-cliquez sur **Verifier.cmd**. Ce diagnostic lance les tests, génère la maison dans un nouveau dossier et demande son ouverture réelle dans Studio. Vérifiez visuellement les 19 pièces et les sept étapes.

Pour exécuter les tests depuis le dossier de l’application, utilisez `.venv\Scripts\python.exe -m unittest discover -v`. Les essais géométriques exigent la bibliothèque Studio. Les tests unitaires simulent le clic d’ouverture. Le diagnostic Windows effectue ensuite un lancement réel. Aucun test ne consomme de crédit IA.

Projet indépendant. LEGO et BrickLink sont des marques de leurs propriétaires respectifs. Les données de Studio ne sont pas redistribuées.
