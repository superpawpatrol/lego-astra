# Astra 3.0.1 · Atelier de construction

Astra crée une maquette BrickLink Studio à partir de votre inventaire. Explorez plusieurs constructions sans compte ni clé ou demandez des idées sur un thème libre au modèle de votre choix.

![Petite maison générée avec le set exemple](examples/maison.png)

## Corriger l’accès à une clé enregistrée dans Astra 3.0.0

Fermez Astra et installez **3.0.1** sur le même PC, sous le même compte Windows, par-dessus la version précédente. Gardez votre fichier `config.json` et les entrées du coffre. Vous n’avez pas besoin d’importer la V2, de dissocier la clé ou de la ressaisir si elle est toujours dans le coffre.

La version 3.0.1 corrige l’erreur `ModuleNotFoundError` à la relecture du profil. Dans **Configuration IA**, le test peut utiliser la clé en cours de saisie. Pour vérifier la clé enregistrée, fermez puis relancez Astra et utilisez **Tester la connexion IA** dans la fenêtre principale. Vérifiez le nom du profil et le fournisseur. Ce test effectue un appel au modèle. Une nouvelle clé doit désormais être relue avec succès avant que le profil soit remplacé.

## Installer Astra 3.0.1 sur Windows 10 ou 11 x64

1. Installez [BrickLink Studio 2.0](https://www.bricklink.com/v3/studio/download.page). Ouvrez-le une fois, laissez les bibliothèques se mettre à jour et fermez-le. Studio reste une application séparée.
2. Téléchargez l’installateur depuis les [versions publiées](https://github.com/superpawpatrol/lego-astra/releases). Pour essayer la V3.0.1 avant sa publication, ouvrez la [dernière compilation réussie de la branche V3](https://github.com/superpawpatrol/lego-astra/actions/workflows/distribution.yml?query=branch%3Av3.0.1-coffre-windows+is%3Asuccess). Connectez-vous à GitHub, choisissez **Astra-3.0.1-Windows-x64** en bas de la page, puis **Extraire tout** sur le ZIP. Les archives de code source sont réservées au lancement manuel décrit plus bas.
3. Double-cliquez sur **Astra-3.0.1-Windows-x64.exe**, puis suivez l’assistant. Windows peut signaler un éditeur inconnu car cette édition ne porte pas de signature Authenticode. Vérifiez la provenance du fichier en cas de doute. Ne désactivez aucune protection.
4. Ouvrez **Astra** depuis le menu Démarrer. L’installation concerne votre compte et ne demande ni Python, ni Git, ni droits administrateur. Les composants de calcul sont inclus.
5. Si vous utilisiez la V2, importez vos données avant de personnaliser la V3. Sinon, choisissez **Maison**, puis **Exemple local**. Demandez « Construis une petite maison », cliquez sur **Envoyer**, puis **Ouvrir dans Studio**. Vérifiez les 19 pièces, les sept étapes et les deux pièces restantes. Ce test n’utilise aucune clé.

Si Studio manque, Astra peut quand même démarrer. Dans **Assistance et mises à jour**, vérifiez le dossier détecté. Au besoin, cliquez sur **Choisir le dossier de Studio**, sélectionnez celui qui contient `Studio.exe` et relancez Astra. La variable Windows `STUDIO_DIR` reste prioritaire sur ce choix. En son absence, Astra vérifie votre choix mémorisé, les répertoires habituels puis le registre Windows.

### Reprendre une installation V2

Fermez l’ancienne application et conservez son dossier. Dans la nouvelle, cliquez sur **Assistance et mises à jour → Importer la V2**, puis choisissez votre ancien dossier contenant **Lancer.cmd**. Confirmez uniquement pour votre propre installation. Le programme vérifie les fichiers avant de copier les profils IA, la collection, les correspondances, le journal d’activité et les reprises automatiques. Si la destination contient déjà vos propres réglages ou une collection utilisée, l’import s’arrête pour éviter un écrasement. Les reprises de même nom déjà présentes sont ignorées.

L’import conserve les originaux, y compris les éventuelles clés en clair de l’ancienne configuration. Protégez ce dossier. Ouvrez les projets enregistrés manuellement avec **Mes projets**. Les maquettes et notices déjà exportées restent dans l’ancien dossier `sorties`. Le catalogue facultatif peut être téléchargé à nouveau. Vérifiez le profil actif et utilisez **Tester la connexion IA** avant la prochaine génération en ligne.

### Retrouver ses fichiers et sauvegarder

**Assistance et mises à jour → Ouvrir le dossier** affiche les données personnelles. Vous pouvez aussi coller `%LOCALAPPDATA%\Astra` dans la barre d’adresse de l’Explorateur. Ce dossier contient notamment `config.json`, la collection et `sorties`. Le programme est installé séparément dans `%LOCALAPPDATA%\Programs\Astra`. Les fichiers d’exemple sont dans son sous-dossier `_internal\examples`.

- **Sauvegarder** crée un dossier daté sous `sauvegardes` pour les réglages, les correspondances, le journal d’activité et la collection existants. Une sauvegarde est aussi réalisée avant un changement de version sur des données existantes. Une migration du schéma de collection conserve en plus une copie SQLite avant transformation.
- Copiez séparément vos projets `.astra`, vos reprises et les sorties qui vous intéressent sur un autre support. Une sauvegarde locale des réglages ne couvre ni ces fichiers ni le coffre Windows.
- Pour restaurer sur ce PC, fermez Astra, conservez une copie du dossier de données actuel, puis recopiez dans un dossier de données vide les fichiers du dossier daté choisi. Replacez aussi votre dossier `sorties` et vos projets. Utilisez la même version d’Astra ou une plus récente. Les références aux clés nécessitent le même compte Windows et l’accès à son coffre.

### Mettre à jour, diagnostiquer ou désinstaller

Avec **Assistance et mises à jour → Rechercher une mise à jour**, Astra interroge GitHub à votre demande. Seules les versions stables publiées sont proposées. Une branche de test n’apparaît pas dans cette liste. **Télécharger** sauvegarde vos réglages puis vérifie la taille et l’empreinte SHA-256 annoncées par GitHub. Une fois la vérification réussie, fermez Astra et lancez le fichier indiqué dans le dossier ouvert. L’installateur ne se lance jamais automatiquement. En cas d’interruption, relancez la recherche.

**Exporter le diagnostic JSON** produit un rapport local que vous pouvez relire avant de le partager. Il indique les versions techniques, la présence de Studio et de sa bibliothèque, le numéro de schéma SQLite et jusqu’à 200 événements horodatés en UTC à la minute. Les événements contiennent une catégorie et un état. Les textes des erreurs, chemins, profils, projets, conversations et clés en sont exclus. Aucun rapport n’est envoyé automatiquement. Le journal d’activité IA et les fichiers de sauvegarde sont distincts et peuvent contenir des informations personnelles.

Pour désinstaller, ouvrez **Paramètres Windows → Applications → Astra → Désinstaller**. Les données, sorties et entrées du coffre sont conservées pour une réinstallation.

### Lancement facultatif depuis les sources

Ce parcours reste utile pour le développement. Il utilise le dossier du projet pour les données et les réglages. Pour passer à l’application installée, utilisez la reprise décrite ci-dessus. La nouvelle version du schéma SQLite exige Astra 3.0 ou ultérieur. Travaillez dans une copie séparée de votre dossier V2.

1. Installez [BrickLink Studio 2.0](https://www.bricklink.com/v3/studio/download.page). Ouvrez-le une première fois, laissez les bibliothèques se mettre à jour et fermez-le.
2. Installez [Python 3.12 pour Windows x64](https://www.python.org/downloads/release/python-31210/) avec le lanceur **py** puis [Git pour Windows](https://git-scm.com/download/win) en conservant les options proposées.
3. Récupérez [l’archive ZIP du projet](https://github.com/superpawpatrol/lego-astra/archive/refs/heads/v3.0.1-coffre-windows.zip). Faites un clic droit sur l’archive, choisissez **Extraire tout** puis ouvrez le dossier qui contient **Installer.cmd**. Choisissez un dossier court dans vos Documents, accessible en écriture. Ne lancez rien depuis l’archive.
4. Double-cliquez sur **Installer.cmd** avec Internet disponible. Attendez la mention « Installation terminee ». Cette opération télécharge les dépendances dans le dossier du projet. Elle ne modifie pas Studio.
5. Pour chaque utilisation, double-cliquez sur **Lancer.cmd**. Laissez la console ouverte pendant la session.

## Nouveautés de la V2.4 · Notices professionnelles

Astra crée deux notices après les contrôles du montage. Elles utilisent le même plan, les mêmes couleurs et le même ordre de pose. La génération s’effectue sur votre ordinateur, sans appel supplémentaire à l’IA. Le générateur PDF est inclus dans la distribution Windows.

### Premier essai avec la maison

1. Choisissez **Maison**, puis **Exemple local**. Envoyez « Construis une petite maison ».
2. Cliquez sur **PDF** sous la maquette. La notice A4 s’ouvre dans votre lecteur habituel. Ses dix pages comprennent la couverture, l’inventaire illustré, les quatre sous-ensembles et les sept étapes. Les signets permettent de naviguer. Cliquez sur une vue de sous-ensemble pour rejoindre sa première étape.
3. Cliquez sur **Notice** pour ouvrir la version interactive. Dépliez l’inventaire et les sachets, puis choisissez **Commencer**. Utilisez **Suivant**, **Précédent**, les flèches du clavier ou le champ **Étape**. Touchez une image pour l’ouvrir en grand.
4. Activez **Mode enfant** pour agrandir les consignes et les commandes. Touchez chaque lot de pièces préparé pour le cocher. Le bouton **Suivant** reste accessible pour permettre la lecture accompagnée.
5. Fermez puis rouvrez **Notice**. Cliquez sur **Reprendre à l’étape…**. Le navigateur mémorise localement l’étape, le mode enfant et les cases cochées pour ce plan. Cette reprise dépend du navigateur et de son autorisation de stockage local. Elle ne suit pas le fichier sur un autre appareil.

### Lire les illustrations et organiser les pièces

- **Vue d’ensemble** conserve le même angle au fil du montage. **Détail** agrandit la zone des ajouts. Astra compare trois angles, privilégie celui qui montre le plus de pièces nouvelles et limite les rotations inutiles. Le nom de la vue figure sur la page.
- **Ajouts en rose** distingue les nouvelles pièces. Les flèches indiquent leurs emplacements visibles. Des flèches trop proches sont omises et leur nombre est limité à 32 par vue. Elles ne simulent pas la trajectoire mécanique d’insertion. Si des ajouts restent cachés, la notice le signale. Vérifiez la liste des pièces et, si nécessaire, faites pivoter la maquette dans **Atelier 3D**.
- **Motif ×2**, **×4**, **×8** ou autre indique le nombre d’occurrences d’une disposition identique, à un déplacement près. Les couleurs et les orientations doivent coïncider. Chaque occurrence est déjà comptée dans les étapes et le stock. Ne multipliez pas les quantités indiquées.
- **Sachets virtuels** regroupe les pièces dans l’ordre du montage. Un sachet contient au plus dix étapes et vise 50 pièces au maximum. Une étape de plus de 50 pièces reste entière dans son propre sachet. L’inventaire général est la somme des sachets.
- **Sous-ensembles** montre séparément les modules de l’architecte, les groupes conservés à l’import ou dans l’atelier 3D et les éléments de la maison de démonstration. La vue isolée sert à se repérer. Elle ne change ni l’ordre de montage ni la structure du fichier Studio.

### Imprimer, partager et reprendre un projet

Pour imprimer ou envoyer la notice seule, utilisez **Dossier → notice.pdf**. Le PDF contient toutes les illustrations. Pour lire la version interactive sur tablette, copiez le dossier de sortie entier, extrayez-le si nécessaire et ouvrez **notice.html** dans un navigateur local. Chaque modèle d’un atelier simultané possède ses deux notices.

Astra 2.4 relit les projets antérieurs et recrée les notices à l’ouverture. Les nouveaux projets portables contiennent le PDF. Pour les rouvrir, utilisez Astra 2.4 ou une version compatible. Conservez une copie de vos anciens projets avant de les réenregistrer.

## Assistant créatif

### Que puis-je construire ?

1. Choisissez **Maison** dans **Mon set**, puis **Exemple local** dans la conversation. Cliquez sur **Que puis-je construire ?** puis sur **Explorer localement**. Aucune clé n’est nécessaire. Depuis l’architecte, le bouton **Idées** ouvre la même fenêtre.
2. Comparez jusqu’à six propositions. Cliquez sur une ligne pour faire tourner la maquette à la souris. Chaque ligne indique le nombre de pièces, la part du stock, les étapes et la difficulté estimée sur cinq étoiles. Sur le set Maison, la maison utilise 19 pièces sur 21, soit 90,5 %.
3. Cliquez sur **Variantes locales** pour essayer un modèle plus court ou une autre couleur disponible. Vous pouvez aussi partir d’un plan ouvert ou en cours de conception. Pour retrouver les suggestions initiales, relancez l’exploration.
4. Cliquez sur **Examiner le plan** puis sur **Valider et construire** dans l’architecte. La recherche seule ne modifie ni le projet ni le stock.

Vous pouvez commencer par une demande dans la conversation. **Envoyer** reconnaît les formulations suivantes et ouvre les critères correspondants. Vérifiez les réglages avant de lancer la recherche.

| Demande | Effet |
|---|---|
| « Utilise au moins 90 % de mon stock » | Le seuil s’applique au total du lot, avant arrondi, y compris les pièces non reconnues dans le stock de départ. |
| « Propose-moi trois constructions réalisables simultanément » | Choisissez un, deux ou trois modèles distincts. Astra additionne les quantités par référence et couleur. Le menu au-dessus de la vue 3D permet de voir chaque modèle du lot. |
| « Trouve une construction adaptée à un enfant de 7 ans » | Chaque modèle doit avoir au plus 40 pièces, 15 étapes, 5 pièces par étape et aucun avertissement d’appui ou d’accès. Ce filtre indicatif ne remplace pas la supervision d’un adulte. |
| « Construis avec mes pièces restantes » | Astra soustrait les pièces du modèle ouvert. Les pourcentages portent sur le reliquat. Si le projet est vide, ouvrez d’abord une maquette. |
| « Propose une construction maximale » | Les résultats sont classés par nombre décroissant de pièces. Le premier est le meilleur résultat trouvé parmi les idées examinées. La recherche ne garantit pas l’optimum absolu. |

### Construire plusieurs modèles ensemble

Avec **Maison**, réglez **Modèles simultanés** sur **3** et cochez **Maximum de pièces**. Lancez l’exploration locale. Le pont, l’avion miniature et la tente de camping totalisent 16 pièces et en laissent 5. Avec **Phare**, les mêmes critères permettent de répartir les 1 200 briques entre une enceinte, un beffroi et une tour de guet.

Pour un lot ou pour les pièces restantes, cliquez sur **Construire et exporter séparément**. Une page récapitulative s’ouvre après validation de toutes les maquettes. Retrouvez-la dans **Ouvrir le dossier → index.html**. Chaque modèle dispose d’un projet `.astra` limité à ses propres pièces, de deux notices, de fichiers `.io` et `.ldr` et d’un rapport de contrôle. Les trois CSV à la racine donnent le stock de départ de la recherche, la consommation cumulée et les pièces restantes. La maquette ouverte reste en place. Pour poursuivre avec le reliquat de ce lot, importez son fichier `restantes.csv` dans un nouveau projet.

### Créer sur un thème libre

Sélectionnez **Assistant IA** avant d’ouvrir **Que puis-je construire ?**. Indiquez un thème, par exemple « des véhicules de secours », puis choisissez **Explorer avec l’IA**. Le profil actif reçoit la consigne, les critères et les références utilisables, ainsi que le programme de départ pour les variantes. Le fournisseur peut facturer les essais dans la limite configurée. **Explorer localement** reste disponible et utilise uniquement les recettes intégrées et les filtres.

Astra écarte les modèles hors stock, les doublons et les propositions présentant des collisions, des pièces isolées, des tenons bloqués ou des attaches incertaines à une étape. Les étoiles tiennent compte de la taille, du nombre d’étapes, du nombre maximal de pièces par étape et des avertissements. La difficulté d’un lot correspond au modèle le plus exigeant. Les contrôles Studio restent obligatoires à l’export. Un résultat vide signifie qu’aucune des idées essayées n’a satisfait les critères. Réduisez le minimum, changez les critères ou essayez un autre thème.

## Créer depuis une photo ou un dessin

Dans **Architecte V3.0 → Photo ou dessin**, ouvrez une photographie, une illustration, un croquis ou l’image d’une construction LEGO. Vous pouvez créer un volume avec un modèle capable de lire des images, ou composer une mosaïque à plat sans clé. Le stock, les contrôles de montage et les exports Studio restent communs aux deux parcours.

### Premier essai sans clé

1. Dans **Mon set**, cliquez sur **Importer CSV / XML** et choisissez [mosaique.csv](examples/mosaique.csv) dans le dossier `examples`. Il contient une plaque de 16 × 16 tenons et 390 petites plaques de sept couleurs.
2. Sélectionnez **Exemple local** dans la conversation, puis **Architecte V3.0 → Photo ou dessin**.
3. Cliquez sur **Exemple maison**, puis **Mosaïque locale**. Conservez les réglages initiaux. Vous devriez voir l’image de la maison à gauche et une mosaïque de 16 × 11 cases à droite, sur sa plaque de support. Elle utilise 177 pièces en 12 étapes. Il en reste 214.
4. Cliquez sur **Vue 3D** ou glissez la maquette pour la tourner. **Dessus** retrouve la vue de comparaison. Pour essayer votre propre photo, cliquez sur **Importer une image…** et relancez **Mosaïque locale**.
5. Cliquez sur **Revoir dans l’architecte**, contrôlez les étapes, puis **Valider et construire** pour produire les fichiers. Utilisez ensuite **Notice**, **Ouvrir dans Studio** ou **Mes projets → Enregistrer sous…**.

La mosaïque adapte la résolution aux proportions de la photo, à la plaque et au nombre de carrés 1 × 1 disponibles. Elle utilise une seule couche de plaques 3024 ou de briques 3005. Les supports reconnus sont les références 3020, 3027, 3028, 3031, 3032, 3033, 3036, 3811, 3867, 3958, 41539, 91405 et 92438. Un minimum de quatre carrés de même référence est nécessaire. Le mode **Silhouette** utilise les niveaux de gris. **Détails** conserve davantage de contours.

### Générer et améliorer une maquette en volume avec l’IA

1. Configurez un profil dans **Configuration IA** avec un modèle qui accepte les images. Pour la comparaison et la révision, il doit accepter deux images dans un même message. Le test de connexion habituel vérifie le texte uniquement. Aucun nouveau champ dans `config.json` n’est nécessaire.
2. Chargez votre inventaire. Sélectionnez **Assistant IA → Architecte V3.0 → Photo ou dessin**. Vérifiez le fournisseur, le modèle et la destination affichés avant de lancer une action IA.
3. Importez une image cadrée sur un objet principal. Précisez vos priorités, par exemple « Garde les proportions de la façade, la porte bleue et le toit rouge. Simplifie les fenêtres si nécessaire. »
4. **Analyser · IA** remplit les observations avec le sujet, les volumes, les proportions, les couleurs, les détails et les compromis possibles avec le stock. Corrigez le texte si besoin. Cette étape est facultative.
5. **Proposer · IA** génère un nouveau plan à partir de la référence et des observations. Astra vérifie les quantités, les dimensions et la géométrie de chaque étape avant d’afficher la maquette. La photo ne montre pas nécessairement les faces cachées. Le modèle en estime la forme.
6. Orientez la vue 3D comme la photo. Utilisez **Comparer · IA** pour lire les ressemblances et les écarts. La comparaison remplace le texte des observations. Relisez ou modifiez les corrections proposées.
7. **Affiner · IA** révise le programme courant. Vous pouvez répéter les étapes 6 et 7, ou utiliser **Variante précédente**. Si un essai échoue, le dernier aperçu reste disponible. Chaque action IA peut coûter des crédits selon le profil.
8. Quand le résultat vous convient, cliquez sur **Revoir dans l’architecte**, puis **Valider et construire**. Pour comparer une ancienne création, ouvrez son projet, choisissez **Reprendre le plan** et réimportez sa référence.

| Réglage | Effet au prochain calcul |
| --- | --- |
| Fidélité | Priorité à la silhouette, compromis équilibré ou détails caractéristiques. |
| Solidité | En mode renforcé, chaque étape doit présenter une marge d’appui positive et aucun porte-à-faux détecté. Cette estimation reste géométrique. |
| Côté max. | Limite la largeur et la profondeur, en tenons. La hauteur reste libre. |
| Pièces max. | Limite l’utilisation du stock à la quantité choisie, dans la limite de 1 200 pièces. |
| Couleurs | **Proches** privilégie la ressemblance. **Libres** permet de privilégier d’autres teintes du stock. Les substitutions de références restent soumises au réglage **Pièces manquantes** de l’architecte. |
| Complexité | **Simple** autorise 15 étapes au maximum, **Intermédiaire** 60 et **Avancée** 200. |

La fidélité et les couleurs guident le modèle. Les limites de taille, de pièces et d’étapes sont vérifiées par Astra pour chaque nouvelle proposition visuelle. Si vous modifiez ensuite la construction dans l’architecte ou l’atelier 3D, vérifiez à nouveau les dimensions et le bilan.

### Confidentialité et dépannage

- Importez une image fixe JPEG, PNG ou WebP de 20 Mio et 24 millions de pixels au maximum. Astra corrige l’orientation, place les zones transparentes sur fond blanc, réduit le plus grand côté à 1 280 pixels au maximum et réencode les pixels sans métadonnées. Les pastilles indiquent les couleurs dominantes de l’image, fond compris.
- L’import, la palette, la mosaïque, la rotation et les contrôles restent locaux. Avec un profil distant, chaque bouton IA envoie la référence traitée, la consigne, les réglages et le stock utilisable. **Proposer** et **Affiner** envoient les observations. **Comparer** et **Affiner** envoient aussi la vue 3D affichée. **Affiner** ajoute le programme courant.
- **Proposer** et **Affiner** peuvent effectuer des essais de correction textuels jusqu’à la limite `attempts`. Les images ne sont jointes qu’au premier appel de l’action. **Interrompre** prend effet au prochain point de contrôle. Une requête déjà transmise peut aboutir chez le fournisseur.
- La référence n’est pas incluse dans le projet ou le journal. **Retirer** efface l’image et les observations de la fenêtre. Fermer l’architecte libère la référence. Le projet conserve la maquette, ses paramètres de construction et la consigne retenue. Le fournisseur applique ses propres règles de conservation.
- En cas de refus HTTP, vérifiez que le modèle actif accepte les images. Si une seule image est admise, utilisez la comparaison côte à côte et relancez **Proposer** après avoir décrit vos corrections. Aucun autre fournisseur n’est appelé automatiquement.

## Nouveautés de la V2.1 · Qualité et optimisation

Ces outils fonctionnent dans **Architecte V3.0**. Le calcul du bilan, les substitutions et les corrections proposées se font sur votre ordinateur, sans appel IA supplémentaire. Les projets V1.5 et V2.0 restent lisibles. Vous pouvez reprendre un programme V2.0 en ouvrant le projet puis en choisissant **Architecte V3.0 → Reprendre le plan**.

### Repérer et renforcer un porte-à-faux en deux minutes

1. Cliquez sur **Maison** pour charger le stock de 21 pièces. Gardez **Exemple local** et tapez « Construis une console ».
2. Ouvrez **Architecte V3.0 → Préparer l’exemple → Qualité et optimisation**. L’étape 3 signale une brique en surplomb. Cliquez sur **Voir dans la 3D** pour la repérer.
3. Rouvrez **Qualité et optimisation** et cliquez sur **Renforcer**. Astra propose une brique jaune 2×2 sous l’extrémité libre. La console passe de trois à quatre pièces, sur trois étapes. Il reste 17 pièces.
4. Cliquez sur **Plan précédent** pour comparer les deux versions. Un second clic permet de revenir à la variante. Ouvrez **Qualité et optimisation → Modifications** pour lire le détail.
5. Quand la proposition vous convient, cliquez sur **Valider et construire**. Après les contrôles Studio, vous trouverez le bilan dans `qualite.json` à côté de la notice et des maquettes.

### Utiliser un set incomplet

Importez [pont-equivalents.csv](examples/pont-equivalents.csv) avec **Importer CSV / XML**. Sélectionnez **Exemple local** après l’import, saisissez « Construis une passerelle » et ouvrez **Architecte V3.0**. Le menu **Pièces manquantes** détermine les adaptations autorisées au prochain calcul.

| Option | Comportement |
| --- | --- |
| Références exactes | Mode initial. **Préparer l’exemple** signale ici le manque d’une brique 3001 de couleur 4. |
| Équivalents de même couleur | Relancez **Préparer l’exemple**. Deux briques rouges 3003 remplacent la 3001 à l’étape 7. Le modèle utilise les 11 pièces du fichier. |
| Autres couleurs autorisées | Astra privilégie la couleur demandée, puis peut proposer une autre couleur disponible. Examinez les changements avant validation. |

Le journal emploie la notation `référence/couleur LDraw`. Les quantités nécessaires aux étapes suivantes sont réservées avant la recherche. Les équivalences géométriques couvrent des briques et plaques rectangulaires courantes, les pavages réguliers, la superposition de trois plaques et le regroupement de deux pièces adjacentes dans une même étape. La recherche est limitée et peut manquer une combinaison possible. Les pentes et les pièces spéciales ne sont jamais assimilées à un bloc rectangulaire.

Un changement conserve les étapes et les positions des autres pièces. Pour figer les placements, Astra peut convertir les opérations concernées ou leurs dépendances en placements individuels. **Plan précédent** conserve une proposition en mémoire pendant la revue. Le projet enregistre le programme retenu. Le journal des transformations de cette revue se trouve dans le dossier d’export.

### Lire le tableau de qualité

Chaque ligne représente la construction cumulée à la fin d’une étape. Activez **Étapes à examiner uniquement** pour isoler les alertes. Le double-clic affiche l’étape dans la vue 3D. Les nombres des colonnes de défauts comptent les pièces concernées, sauf **Liaisons** qui compte les attaches supposées.

- **Collisions, tenons bloqués, pièces isolées et liaisons supposées** signalent des défauts à corriger. Une construction qui échoue aux contrôles de Studio ne peut pas être publiée.
- **Marge** indique en tenons la distance signée du centre de gravité estimé aux bords du polygone d’appui au sol. Une valeur nulle ou négative demande une vérification. La position du centre est donnée en unités LDraw.
- **En surplomb** signale les pièces sans appui inférieur détecté ou dont le centre arrive sur le bord ou en dehors de leurs appuis. **Accès** signale un possible obstacle à l’insertion verticale depuis le haut. Ce signal reste visible aux étapes suivantes.
- **Stock** détaille les références, couleurs, quantités utilisées et restantes. Les couleurs utilisées sont vérifiées dans le catalogue local, puis dans le fichier construit.

La stabilité est estimée à partir du volume des boîtes des corps hors tenons, des connexions détectées et de leurs zones de recouvrement. Le poids réel, la force de serrage et les efforts mécaniques ne sont pas simulés. Une alerte sur un pont ou une pièce suspendue peut être acceptable. Contrôlez physiquement les appuis et l’accès au montage.

### Améliorations locales proposées

| Action | Portée |
| --- | --- |
| Autocorriger | Cherche de petits déplacements sur cinq sous-ensembles au maximum. Corrigez le premier sous-ensemble dans **Paramètres** si nécessaire. |
| Renforcer | Cherche un pilier en briques 3003, 3004 ou 3005 sous un porte-à-faux. Vérifiez que le pilier ne ferme pas une ouverture souhaitée. |
| Économiser des pièces | Regroupe des briques ou plaques voisines si le stock contient une référence plus grande de même couleur et de même volume. |

Les variantes sont recalculées sur l’inventaire réel et examinées à chaque étape avant d’être proposées. Si aucune variante admissible n’est trouvée, la proposition précédente reste disponible. L’utilisateur garde la décision de construire. Les limites de 1 200 pièces et 200 étapes restent applicables.

## Architecte V3.0

**Architecte V3.0** prépare un plan que vous pouvez examiner, modifier et approuver avant le montage. **Envoyer** conserve le fonctionnement de la V1.5, notamment pour modifier une sélection depuis l’atelier 3D.

### Essayer une passerelle sans clé

1. Cliquez sur **Maison** pour charger ses 21 pièces. Gardez le mode **Exemple local** et remplacez le texte par « Construis une passerelle ».
2. Cliquez sur **Architecte V3.0**, puis **Préparer l’exemple**. Vérifiez le résultat attendu dans la barre du haut. La passerelle utilise 10 pièces en 7 étapes et en laisse 11 disponibles.
3. Cliquez sur une rampe dans la vue 3D. Son sous-ensemble et ses références s’affichent à gauche. Faites glisser la vue pour tourner et utilisez la molette pour zoomer. Décochez **Surbrillance** pour voir les couleurs réelles et **Vue complète** pour masquer les étapes suivantes.
4. Cliquez sur **Paramètres** pour explorer les dimensions ou la position des pièces. **Recalculer** met à jour la proposition localement. Un dépassement de stock est refusé. Pour conserver le modèle de démonstration, cliquez sur **Annuler**.
5. Cochez **Pause après chaque sous-ensemble**, puis **Valider et construire**. Après les fondations, décochez la pause et cliquez sur **Valider et poursuivre**. À la fin des six sous-ensembles, ouvrez la **Notice** ou cliquez sur **Ouvrir dans Studio**.

Vous pouvez aussi demander « maison » avec le même stock ou cliquer sur **Phare · 1 200 pièces** avant d’ouvrir l’architecte. Le phare compte 12 sous-ensembles et 200 étapes. Prévoyez plusieurs minutes pour les contrôles et les 400 images.

### Concevoir avec l’IA

Choisissez **Assistant IA**, décrivez votre objet, ouvrez **Architecte V3.0** et cliquez sur **Proposer avec l’IA**. Le fournisseur actif reçoit votre demande, le stock utilisable avec les dimensions des pièces et, le cas échéant, le programme de conception en cours. L’architecte peut proposer une variante ou expliquer ce qui manque. La qualité dépend du modèle et de sa capacité à respecter le format demandé. Une proposition incorrecte peut déclencher de nouveaux essais dans la limite configurée.

Le modèle propose des sous-ensembles et des opérations. Le moteur Python calcule les placements, réserve chaque référence dans la bonne couleur et affiche les dimensions, le détail des étapes et le solde prévu. Les boutons de validation lancent les contrôles locaux sans appel IA. L’aperçu seul ne garantit pas la faisabilité.

### Corriger et poursuivre

Si une étape échoue, l’architecte sélectionne le sous-ensemble concerné. Vous pouvez alors choisir l’une de ces actions.

- **Ajuster localement** cherche un petit déplacement du sous-ensemble en cas de défaut géométrique après le premier module. Vérifiez la position proposée dans l’aperçu.
- **Paramètres** permet de modifier vous-même l’opération.
- **Réviser avec l’IA** demande au fournisseur de réécrire seulement le sous-ensemble sélectionné. Précisez votre consigne dans la zone de texte. Le diagnostic de l’étape est joint lorsqu’il est disponible.

Les opérations suivantes peuvent dépendre du module corrigé. Examinez le résultat complet puis validez à nouveau. Astra reprend après le dernier sous-ensemble contrôlé si les étapes déjà validées et le format de travail restent identiques. Sinon les contrôles recommencent au début. **Interrompre** demande une pause au prochain point de contrôle. Gardez la fenêtre ouverte pour conserver la progression temporaire. Fermer l’architecte abandonne la proposition en cours. La maquette précédente reste disponible jusqu’à la réussite de tous les contrôles et de l’export.

### Retrouver les paramètres

Après une construction V2, le dossier de sortie contient aussi `architecture.json`. Enregistrez le projet avec **Mes projets → Enregistrer sous…**. Pour le modifier plus tard, ouvrez le fichier `.astra`, puis **Architecte V3.0 → Reprendre le plan**. Ce recalcul est local. Une modification ultérieure par **Envoyer** ou l’atelier 3D conserve la maquette mais détache le programme devenu obsolète. Enregistrez une version avant ce type de modification.

Astra 2 lit les projets de la V1.5. Ils ne contiennent pas de programme paramétrique. Conservez une copie des originaux si vous souhaitez continuer à utiliser l’ancienne application. Les nouveaux projets utilisent le format 2.

### Opérations disponibles pour les utilisateurs avancés

Dans **Paramètres → JSON avancé**, vous pouvez coller le contenu de [l’exemple de passerelle](examples/pont.json) avec le stock Maison. Les coordonnées sont en unités LDraw. Un tenon mesure 20 unités, une plaque 8 et une brique 24 en hauteur. L’axe Y descend. Les références aux pièces et aux sous-ensembles commencent à 1.

| Opération | Usage |
| --- | --- |
| `grid`, `foundation`, `beam`, `column`, `chassis`, `decoration` | Poser une pièce ou la répéter sur les trois axes. |
| `build_wall`, `facade`, `partition`, `arch`, `tunnel`, `pillar` | Assembler des rangs droits ou décalés avec des ouvertures rectangulaires. |
| `roof`, `tower` | Construire un toit à deux pans en pentes 3039 ou une tour creuse en briques 3004. |
| `copy`, `stack` | Répéter un module avec déplacement, rotation ou symétrie sur les références compatibles, ou poser une pièce sur une autre. |
| `place` | Indiquer des placements individuels pour les détails. |

## Mes projets · Nouveautés de la version 1.5

### Enregistrer et reprendre

1. Lancez une construction ou ouvrez simplement un inventaire. Cliquez sur **Mes projets** dans la barre du haut et donnez un nom à votre projet.
2. Choisissez **Enregistrer sous…** et conservez l’extension `.astra`. Pour retrouver votre travail sur un autre ordinateur, copiez ce fichier et installez Astra et Studio sur cet ordinateur.
3. Utilisez **Mes projets → Ouvrir…** pour choisir le fichier. Astra retrouve le stock, la conversation, le texte non envoyé, les versions, les sous-ensembles, l’étape affichée, les ajouts en rose et, le cas échéant, la sélection préparée pour l’IA.
4. Si le projet contient une maquette, Astra la reconstruit localement et contrôle chaque étape avant de remplacer le montage courant. La réouverture peut donc prendre plusieurs minutes sur le phare. **Annuler** demande l’arrêt au prochain point de contrôle. Aucun appel IA ne part pendant l’ouverture, l’import ou la restauration.
5. Pour reprendre après une fermeture, ouvrez **Mes projets**, choisissez une **Sauvegarde automatique** et cliquez sur **Reprendre**. Astra crée une copie de travail et laisse la reprise choisie intacte.

La sauvegarde automatique écrit une reprise compacte dans `sorties/reprises` après une courte pause de saisie, après validation et à la fermeture. Chaque session a son propre fichier. Les rendus sont régénérés à la reprise. Le fichier portable que vous avez ouvert reste inchangé tant que vous ne choisissez pas explicitement **Enregistrer sous…** avec le même nom. Pour une mise à jour, conservez vos fichiers `.astra` et, si vous le souhaitez, recopiez aussi le dossier `sorties/reprises`. Les gestes non validés dans l’atelier 3D restent en mémoire uniquement.

### Tester l’historique sans clé

1. Cliquez sur **Maison** puis **Envoyer**. La première version doit contenir 19 pièces en sept étapes.
2. Dans **Atelier 3D**, sélectionnez la pièce n° 19, cliquez sur **Retirer**, puis **Valider et exporter**. La deuxième version contient 18 pièces en six étapes.
3. Ouvrez **Mes projets**, sélectionnez V2 et choisissez V1 dans **Comparer depuis**. Vérifiez le retrait de la cheminée 3005 noire et le retour d’une pièce au stock disponible. Les changements de position et de rotation sont indiqués en unités LDraw et degrés. Pour plusieurs pièces identiques, les rapprochements sont indicatifs.
4. Sélectionnez V1 puis **Créer une variante** et nommez-la. La copie devient la version de travail. Vous pouvez aussi choisir **Restaurer**. Dans les deux cas, l’origine est indiquée et V2 reste disponible. Utilisez **+ Version** pour conserver un état nommé à tout moment, y compris avant la première construction.
5. Dans l’atelier 3D, sélectionnez plusieurs pièces, cliquez sur **+ Groupe**, donnez un nom au sous-ensemble puis validez l’export. La liste **Sous-ensembles** permet de le sélectionner à nouveau. Une suppression renumérote les membres. Après une réécriture par l’IA, seuls les placements restés identiques sont associés automatiquement au groupe.

### Importer une maquette de Studio ou d’une ancienne version d’Astra

Ouvrez **Mes projets → Importer Studio / LDraw…** et choisissez un fichier `.io`, `.ldr` ou `.mpd`. Pour votre ancienne maison, vous pouvez sélectionner `modele.io` dans le dossier daté de la V1.4.

| Option | Résultat |
| --- | --- |
| **Limiter au stock actuel** cochée | L’import est refusé si des pièces manquent. Si une construction est déjà active, le modèle importé s’ajoute à son historique. |
| Option décochée | Un nouveau projet utilise exactement les pièces du modèle importé. Le stock restant est donc nul. La collection n’est pas modifiée. |

Pour revenir de Studio, enregistrez vos modifications dans une copie du fichier, puis importez cette copie avec la limite de stock cochée. Astra vérifie les maquettes avant de créer le fichier portable. Si les placements du dossier actif ont changé dans Studio, réimportez le modèle modifié.

Les étapes du modèle principal sont conservées. Les sous-modèles intégrés deviennent des groupes sélectionnables à l’étape où ils sont placés. Les exports utilisent des placements individuels. Les étapes internes d’un sous-modèle et les mises en page propres à Studio ne sont pas reproduites. Les limites restent de 1 200 pièces et 200 étapes, avec coordonnées entières et rotations verticales par quarts de tour. Les pièces personnalisées intégrées au fichier, la géométrie libre, les références externes et les transformations incompatibles sont refusées. Un refus laisse le montage courant intact.

### Ce que contient le fichier

Le format `.astra` est une archive ZIP versionnée. Il contient les inventaires initial, utilisé et restant, les états de l’historique et, pour le montage validé actif, les modèles Studio et LDraw, le plan, les notices HTML et PDF, les PNG et les rapports de contrôle. Les versions antérieures sont conservées sous forme de plans et d’états de travail. Pour consulter directement les documents, décompressez une **copie** renommée en `.zip` et ouvrez le dossier `export`. Astra vérifie la structure et l’intégrité du projet avant de l’utiliser. Les documents joints ne sont pas exécutés à l’ouverture.

**Confidentialité.** Les profils IA, le fichier de configuration et les clés du coffre Windows sont exclus. L’archive contient vos messages, le contexte récent de la conversation et le texte en attente, en clair. N’y saisissez aucun secret et vérifiez le contenu avant de partager un projet. À la reprise, Astra utilise le fournisseur configuré sur votre PC. Un prochain envoi peut lui transmettre le contexte restauré.

## Atelier 3D · Nouveautés de la version 1.4

Ouvrez **Maison** puis **Atelier 3D**, dans le panneau **Montage**. La vue s’ouvre immédiatement sur l’exemple, sans génération, sans clé et sans décompter de pièces. Vous pouvez aussi essayer le **Phare** ou ouvrir le montage obtenu après une construction. Pour un inventaire seul, il faut d’abord créer un plan.

| Ce que vous voulez faire | Commande |
| --- | --- |
| Examiner tous les côtés | Maintenez le bouton gauche et glissez. Utilisez **Face**, **Dessus** ou **Recentrer** pour revenir à une vue fixe. |
| Agrandir un détail | Placez le pointeur sur le détail puis tournez la molette. Glissez avec le bouton droit pour déplacer la vue. |
| Identifier une pièce | Cliquez dessus. Le panneau affiche le numéro dans le plan, la référence, la couleur, l’étape, les coordonnées et l’orientation. Pour une pièce cachée, saisissez son numéro dans **Pièce…**. |
| Sélectionner une zone | **Maj + glisser** encadre les pièces visibles. **Ctrl + clic** ajoute ou retire une pièce. **Ctrl + Maj + glisser** étend la sélection. **Effacer** désélectionne sans retirer de pièce du plan. |
| Examiner l’intérieur | Cochez **Transparence**, déplacez **Éclaté** pour séparer les pièces ou **Coupe** pour masquer les niveaux supérieurs selon la hauteur du centre des pièces. **Isoler** garde uniquement la sélection à l’écran. |
| Revoir le montage | Cliquez sur **Lire** depuis la dernière étape pour repartir du début. Réglez la vitesse de × 0,5 à × 4, cliquez sur **Pause** ou choisissez une étape. **Ajouts roses** distingue les nouveautés. |

La sélection apparaît en cyan. Le rouge signale les collisions ou tenons bloqués, l’orange les pièces hors du groupe principal. Cliquez sur **Conflits** ou **Isolées** pour sélectionner toutes les pièces concernées. Les compteurs portent sur le montage jusqu’à l’étape affichée, même si certaines pièces sont masquées. La couleur de sélection est prioritaire. Les défauts de la sélection sont aussi indiqués en texte.

### Corriger et exporter une variante

1. Sur la maison, sélectionnez la cheminée noire, pièce n° 19. Cliquez sur **X+** plusieurs fois pour la déplacer hors du toit. Le compteur **Isolées** doit augmenter. Cliquez sur **Tout rétablir** pour revenir au plan initial.
2. Chaque bouton déplace la sélection du pas indiqué. Un tenon mesure 20 unités LDraw (LDU), une plaque 8 et une brique 24 en hauteur. **Y−** monte, **Y+** descend. Les flèches de rotation tournent chaque pièce de 90° autour de son propre axe vertical. **Retirer** supprime les pièces sélectionnées et les étapes devenues vides. **Annuler le geste** remonte d’une modification.
3. Pour essayer une variante simple, retirez uniquement la cheminée puis cliquez sur **Valider et exporter**. Astra contrôle le stock, les collisions, les connexions et les couleurs à chaque étape. Un refus laisse le brouillon ouvert pour correction. En cas de succès, la maison sans cheminée contient 18 pièces en six étapes. La fenêtre principale affiche le nouveau stock restant. Les fichiers Studio, LDraw, la notice et les inventaires sont dans un nouveau dossier de `sorties`. Les fichiers précédents restent disponibles.

Le brouillon reste en mémoire. Les vues éclatées, les coupes et les effets de couleur ne changent jamais les coordonnées exportées. L’aperçu géométrique est indicatif. Seuls les contrôles de publication décident de l’export. Le logiciel ne simule ni la solidité mécanique ni le trajet réel d’insertion des pièces.

### Demander une modification à l’IA

Sélectionnez une zone puis cliquez sur **Modifier avec l’IA**. Dans la conversation, décrivez le changement, par exemple « Déplace la cheminée de l’autre côté du toit ». Aucun appel ne part avant **Envoyer**. Le fournisseur actif reçoit le plan complet du brouillon, les numéros ciblés, la demande et le stock utilisable. Sur un grand modèle, vérifiez que le contexte du modèle est suffisant.

Astra refuse une réponse qui retire ou change une référence, une couleur, une position ou une orientation hors sélection. Des ajouts et une réorganisation des étapes restent possibles. Pour revoir la cible avant l’envoi, rouvrez **Atelier 3D**. **Annuler la sélection** retire ce contexte et abandonne le brouillon associé. Exportez d’abord toute variante que vous souhaitez conserver.

Le rendu fonctionne localement avec la bibliothèque de Studio. L’indication **OpenGL** signale l’utilisation d’OpenGL 3.3. Si le pilote ne le permet pas, le mode **Processeur** prend le relais. Il peut être nettement plus lent, surtout sur le phare. En transparence, la sélection au clic vise la première pièce visible. Pour atteindre celle de derrière, utilisez la coupe, la vue éclatée ou son numéro.

## Construire la maison, sans API

1. Gardez **Exemple local** et le set de 21 pièces déjà affiché. L’image initiale est un aperçu.
2. Cliquez sur **Envoyer** avec la demande « Construis une petite maison ». Les contrôles et les rendus peuvent prendre une minute ou davantage.
3. Le résultat attendu est une maison de 19 pièces en sept étapes. Il reste une brique jaune 3001 et une brique noire 3005. La fenêtre affiche la dernière étape. Utilisez **Préc.** et **Suiv.** pour parcourir le montage et cochez **Ajouts en rose** pour repérer les nouvelles pièces.
4. Cliquez sur **Notice** pour lire le guide dans votre navigateur. Cliquez sur **PDF** pour ouvrir la version imprimable. Conservez les images PNG dans le même dossier que la notice.
5. Cliquez sur **Ouvrir dans Studio**. Vérifiez la présence des sept étapes dans Studio. Le bouton **Dossier** affiche aussi le fichier LDraw et les listes de pièces.

## Essayer les 1 200 pièces sans clé

Dans **Mon set**, cliquez sur **Phare · 1 200 pièces** puis **Envoyer**. Ce bouton remplace le set courant. Sauvegardez vos saisies au préalable. Vous obtiendrez une tour creuse à rayures, sur une emprise de 16 × 16 tenons. Les 40 rangs utilisent 480 briques blanches, 480 rouges, 150 noires et 90 jaunes de référence 3004. Il ne reste aucune pièce. [Voir le set](examples/phare.csv).

Les 200 étapes sont contrôlées avant le rendu des 400 illustrations. Prévoyez plusieurs minutes. Saisissez un numéro dans le champ **Étape** puis appuyez sur **Entrée** pour accéder directement à une étape. La case **Ajouts en rose** affiche le détail des ajouts sous l’angle choisi automatiquement. Le bouton **Annuler** demande l’arrêt au prochain point de progression. Un appel IA en cours peut encore se terminer et être facturé.

## Ma collection · Nouveautés de la version 1.3

### Combiner plusieurs sets

1. Cliquez sur **Ma collection** dans la barre du haut. La première ouverture crée la base locale `collection.sqlite3` dans le dossier des données.
2. Choisissez **+ Stock de l’atelier** pour conserver le set entier affiché, **+ CSV / XML** pour ajouter un fichier, ou **+ N° de set** pour consulter le catalogue. Le stock provenant déjà d’une combinaison ne peut pas être recopié directement dans la collection.
3. Sélectionnez une ligne pour modifier le nom et le nombre d’**Exemplaires**. Cochez les sets à utiliser. Les références et couleurs identiques s’additionnent. Pour un inventaire identique, augmentez le nombre d’exemplaires au lieu de le réimporter. **Retirer** supprime le set de la liste à la prochaine sauvegarde.
4. Utilisez la recherche, la couleur, la catégorie, les dimensions ou la quantité minimale. Ces filtres changent uniquement l’affichage. Les vignettes visibles sont calculées sur le PC avec les données Studio. Les descriptions et les noms de couleurs suivent la langue du catalogue. Les familles et dimensions sont déduites des descriptions quand elles sont disponibles. Sans Studio, la gestion des sets CSV et la recherche par référence restent accessibles.
5. **Enregistrer** conserve les sets, les quantités et les cases cochées sans changer la construction en cours. **Enregistrer et utiliser** remplace le stock de l’atelier par la sélection complète et ouvre le mode Assistant IA. **Annuler** abandonne les changements de collection. Le catalogue et les correspondances explicitement mémorisées sont indépendants.
6. Au lancement suivant, Astra affiche toujours l’exemple Maison. Ouvrez **Ma collection** puis **Enregistrer et utiliser** pour reprendre votre sélection.

La collection représente les pièces que vous possédez. Une construction ne les déduit pas définitivement. Les quantités utilisées et restantes concernent la maquette de l’atelier. Vérifiez que des fichiers partiellement identiques ne comptent pas deux fois les mêmes pièces physiques. Vous pouvez réunir plus de 1 200 pièces dans le stock, la maquette reste limitée à 1 200 pièces et 200 étapes.

### Ajouter un set par son numéro

1. Dans **Ma collection**, choisissez **+ N° de set**, puis **Télécharger le catalogue gratuit**. Cette action demande Internet uniquement pour récupérer trois [fichiers publics Rebrickable](https://rebrickable.com/downloads/) (`inventories`, `inventory_parts`, `elements`). Aucun compte ni appel à une IA. Prévoyez environ 200 Mo libres pour l’installation ou la mise à jour. Pour travailler hors ligne, copiez le fichier `catalogue.local.sqlite3` déjà créé sur un autre PC.
2. Saisissez par exemple `10696` ou `10696-1`. Sans suffixe, Astra choisit `-1` et utilise la dernière version de cet inventaire. Cochez **Inclure les pièces de rechange** seulement si vous les possédez. Cliquez sur **Vérifier les pièces**.
3. Astra rapproche les références Rebrickable et Studio par l’identifiant d’élément LEGO. **Ligne à vérifier** parcourt les lignes exclues. Pour chaque ligne, contrôlez la variante proposée ou renseignez manuellement les codes LDraw de pièce et de couleur quand il n’y a aucune proposition. Le préfixe **RB** indique un code Rebrickable. Les codes couleur RB, BrickLink et LDraw sont distincts.
4. Contrôlez les quantités et, si besoin, exportez le rapport CSV. Les lignes sans correspondance acceptée ne sont pas ajoutées. Les figurines et les sous-sets ne sont pas décomposés. Le total peut donc différer du nombre annoncé sur la boîte. Validez, puis enregistrez la collection.

Les recherches sont locales après le premier téléchargement. **Actualiser le catalogue** remplace uniquement le cache après indexation, sans modifier les sets enregistrés. Pour corriger un set, retirez-le et réimportez sa nouvelle version avant d’enregistrer. Pour sauvegarder vos données, fermez Astra puis copiez `collection.sqlite3` dans un emplacement sûr.

## Configurer une IA sans éditer de fichier

1. Cliquez sur **Configuration IA**. Si vous avez copié le fichier de la version 1.1.2, vos réglages sont dans **Principal**. Sinon, choisissez le fournisseur dans la liste. L’adresse est préremplie, sauf pour un serveur personnalisé.
2. Pour OpenRouter, cliquez sur **Charger les modèles**, puis cochez **Gratuits uniquement**. Choisissez par exemple `nvidia/nemotron-3.5-super-vl:free` si le modèle est disponible. Ce catalogue public se charge sans clé. Renseignez la clé avant le test ou l’activation. L’identifiant peut aussi être saisi à la main. Le catalogue et la taille de contexte dépendent des informations fournies par le serveur. La présence dans la liste ne garantit pas l’accès au modèle.
3. Réglez les jetons de sortie, le délai réseau, les tentatives, les lots et la compression Caveman. La valeur zéro des jetons correspond au réglage par défaut. Sinon, utilisez de 256 à 128 000 jetons selon votre modèle.
4. Cliquez sur **Tester ce profil** pour vérifier les réglages en cours avant de les sauvegarder. Seuls les clics sur le chargement et le test lancent des requêtes dans cette fenêtre. Un test peut consommer du quota, même si vous annulez ensuite.
5. Pour ajouter un autre fournisseur, cliquez sur **Nouveau profil**. Donnez-lui un nom distinct. Sélectionnez à gauche le profil à utiliser, puis cliquez sur **Enregistrer et activer**. Cette action enregistre tous les profils et réinitialise le contexte envoyé à l’IA. **Annuler** abandonne les changements.
6. Sélectionnez **Assistant IA** et envoyez une petite demande, par exemple « Construis une tour de trois briques avec mon set ». **Exemple local** reste indépendant du fournisseur.

### Clés et mises à jour

Dans la version installée, Astra protège les clés en clair au démarrage et à la reprise de la V2. Sous Windows, le premier enregistrement graphique transfère les clés saisies ou présentes en clair dans les profils vers le Gestionnaire d’informations d’identification Windows. Le fichier `config.json` conserve les références au coffre. Sur un autre PC ou sous un autre compte, saisissez de nouveau les clés. Les clés des copies précédentes du fichier restent en clair. Si Windows signale une session sans coffre (erreur 1312), Astra enregistre dans le profil une clé chiffrée avec la protection Windows DPAPI liée au compte. En cas d’échec de la protection, Astra conserve la configuration précédente.

**Dissocier la clé** retire le lien avec le profil à l’enregistrement. Les anciennes entrées du coffre restent disponibles pour les autres copies de la configuration. Pour les supprimer, ouvrez le Gestionnaire d’informations d’identification, puis **Informations d’identification Windows** et cherchez les entrées commençant par `Astra/`. Une variable d’environnement configurée reste utilisable quand la clé du profil est vide.

Le profil actif reste à la racine de `config.json`. Les autres figurent sous `profiles`. Ne remplacez pas ce fichier par un exemple si vous souhaitez conserver les profils. En cas de JSON illisible, Astra signale l’erreur et ouvre l’éditeur sous Windows.

### Activité et coûts

**Activité IA** affiche les 500 derniers appels consignés dans `journal.local.json`. Utilisez la liste du haut pour isoler une construction ou un test. Le tableau distingue le catalogue, les tests, les générations et les reprises après refus du plan. La durée correspond aux échanges avec le fournisseur, hors rendu Studio.

Les totaux excluent le chargement du catalogue. Astra affiche les jetons déclarés par le fournisseur et le coût USD communiqué par OpenRouter. Un tiret indique une valeur indisponible. Un total partiel ne couvre que les appels renseignés. Les coûts ne constituent pas une facture.

**Exporter le diagnostic JSON** reprend la sélection sans le nom du modèle. Le journal local conserve les identifiants de modèles, les dates, les fournisseurs, les mesures et les états, sans clé, stock, messages ni réponses brutes. Pour repartir de zéro, fermez Astra puis supprimez `journal.local.json`.

### Fournisseurs et exemples de fichiers

Les autres choix intégrés sont **llama.cpp** (port 8080, `LLAMA_API_KEY`), **Ollama** (11434, `OLLAMA_API_KEY`), **OpenAI** (`OPENAI_API_KEY`), **Mistral AI** (`MISTRAL_API_KEY`) et **Compatible OpenAI** (`ASTRA_API_KEY` pour une adresse distante). Utilisez un serveur compatible avec Chat Completions et une adresse de base terminée par `/v1`. LM Studio, llama.cpp et Ollama sont limités à cet ordinateur. Les serveurs distants nécessitent HTTPS.

| Profil à copier | Modèle | Clé si le champ `api_key` est vide |
| --- | --- | --- |
| [LM Studio](examples/configs/config.lmstudio.json) | `auto` ou l’identifiant exact du modèle local | Facultative, variable `LM_API_TOKEN` |
| [OpenRouter](examples/configs/config.openrouter.json) | `anthropic/claude-opus-5.6` ou un autre identifiant OpenRouter | `OPENROUTER_API_KEY` |
| [OpenRouter avec NVIDIA Nemotron](examples/configs/config.openrouter-nemotron.json) | `nvidia/nemotron-3.5-super-vl:free` | `OPENROUTER_API_KEY` |
| [Anthropic direct](examples/configs/config.anthropic.json) | `claude-opus-5-6` | `ANTHROPIC_API_KEY` |

### Tester la connexion IA

Le bouton se trouve à côté de **Configuration IA**. Il utilise le profil enregistré. À chaque clic, Astra relit le fichier du dossier des données. Le test fonctionne même avec un set vide, sans Studio et depuis le mode **Exemple local**. Pour envoyer ensuite une demande de construction au fournisseur, choisissez **Assistant IA**.

Astra accepte les noms `model` et `api_key` ainsi que leurs équivalents `modele` et `cle_api` depuis la version 1.1.2. Utilisez une seule orthographe par champ. Une configuration incorrecte bloque la requête. Aucun basculement automatique vers LM Studio n’est effectué.

Le test demande une réponse « OK » au modèle. Il utilise la même adresse et la même authentification que la construction, sans transmettre le stock ou la conversation. Le plafond de sortie est de 256 jetons et le délai d’inactivité est limité à 30 secondes. L’appel peut consommer du quota ou être facturé. Le résultat indique le modèle demandé, l’adresse, la durée et le chemin de configuration. Une réponse texte non vide confirme que le modèle répond. Elle ne garantit pas la génération d’un plan complet.

Pour OpenRouter, vérifiez que le résultat indique `https://openrouter.ai/api/v1/chat/completions`. Dans `base_url`, conservez uniquement `https://openrouter.ai/api/v1`. Une erreur 401 invite à vérifier la clé, une erreur 404 à vérifier le modèle et les fournisseurs autorisés, une erreur 429 à vérifier les quotas. Ne partagez jamais votre clé pour demander de l’aide.

### LM Studio sur le même PC

Chargez un modèle de conversation dans LM Studio et démarrez son serveur local dans l’onglet Developer. Ouvrez [la liste des modèles](http://127.0.0.1:1234/v1/models). Si la liste contient un seul identifiant, le réglage `auto` convient. Sinon, remplacez `auto` par l’identifiant `id` du modèle de conversation, en conservant les guillemets. Adaptez le port 1234 si nécessaire. Pour un serveur avec authentification, renseignez son jeton. L’adresse de ce profil doit rester locale.

Le fichier exemple LM Studio autorise jusqu’à 20 lots par tentative et 8 192 jetons de sortie par lot. Le modèle doit disposer d’assez de contexte pour les instructions, l’inventaire, la discussion et la réponse. Si le contexte est insuffisant, démarrez une nouvelle discussion et réduisez la taille de l’inventaire ou du projet. [Documentation LM Studio](https://lmstudio.ai/docs/developer/openai-compat).

### OpenRouter ou Anthropic direct

Choisissez un seul fournisseur. Pour OpenRouter, créez une [clé OpenRouter](https://openrouter.ai/settings/keys). Le profil utilise [Claude Opus sur OpenRouter](https://openrouter.ai/anthropic/claude-opus-5.6) via Chat Completions. Pour Anthropic direct, créez une [clé de la plateforme Claude](https://platform.claude.com/settings/keys). Astra utilise l’[API Messages](https://platform.claude.com/docs/en/api/messages/create) et assemble les blocs de texte reçus en flux. Ne rajoutez pas le nom de la route à l’adresse de base.

Dans Windows, cherchez « Modifier les variables d’environnement pour votre compte », créez la variable indiquée dans le tableau et relancez Astra. Autre possibilité, placez votre clé dans `api_key` entre les guillemets. La clé inscrite dans le fichier reste en clair. Ne partagez jamais ce fichier. Les exemples livrés ne contiennent aucun secret.

Les exemples OpenRouter et Anthropic sont réglés à 64 000 jetons de sortie maximum, un lot et deux tentatives. Chaque requête peut être facturée. Pour limiter les coûts, commencez par `attempts` à 1. Le maximum d’appels de génération par envoi est `attempts × max_batches`. Une demande de correction repart du début. Aucune sortie partielle n’est publiée. Les serveurs distants reçoivent la demande, le stock admissible et les dimensions, les trois derniers échanges au plus et, selon le cas, le lot précédent ou les erreurs de validation.

### Réglages des grands plans

- `max_tokens` fixe le plafond de sortie par requête. Vérifiez la limite de votre modèle. Une réponse interrompue est refusée.
- `timeout_seconds` donne le délai réseau d’inactivité. La valeur de 1 800 secondes permet des réponses locales lentes.
- `max_batches` autorise de 1 à 40 lots. Au-delà de 1, Astra invite le modèle à envoyer des groupes d’environ 80 pièces. Le stock est recompté après chaque lot. La limite globale reste de 1 200 pièces et 200 étapes. Les contrôles géométriques démarrent quand le plan complet est reçu.
- `attempts` autorise de 1 à 5 tentatives de planification. La qualité d’un modèle et sa capacité à tenir le contexte influent sur les grands projets.
- `caveman` active la compression réversible de l’inventaire. Les stocks de référence sont toujours contrôlés localement.

Les configurations antérieures sans `provider` restent compatibles avec Chat Completions, y compris llama.cpp. Leur variable de clé distante reste `ASTRA_API_KEY`.

Chaque nouveau modèle repart du set initial. Les constructions précédentes restent dans leurs propres dossiers. Pour assembler un deuxième objet uniquement avec les pièces non utilisées, importez le fichier des pièces restantes. Changer de mode ou de set réinitialise la discussion.

## Utiliser vos pièces

- **Set vide** permet de repartir de zéro. Cliquez sur **+ Ajouter** puis indiquez la référence LDraw, le code couleur LDraw et la quantité. Pour corriger une ligne, retirez-la puis saisissez-la à nouveau.
- **Importer CSV / XML** remplace le set après lecture complète. **Enregistrer** conserve le set entier au format CSV. Sauvegardez vos saisies avant de remplacer le set ou de fermer la fenêtre.
- En CSV UTF-8, les colonnes peuvent être séparées par une virgule ou un point-virgule. Utilisez des codes **LDraw**. Le noir vaut 0, le bleu 1, le vert 2, le rouge 4 et le jaune 14. Voir [le CSV exemple](examples/maison.csv).
- En XML **BrickLink**, utilisez une liste INVENTORY de pièces P, avec ITEMID, COLOR et MINQTY ou QTY. Les couleurs BrickLink ne sont pas les codes LDraw. Astra les convertit via les tables de Studio. Voir [le XML équivalent](examples/maison.xml).
- Les doublons identiques s’additionnent. Les fichiers dépassant 2 Mo, les quantités non entières ou non positives et les couleurs héritées sont refusés. Les références ou couleurs non vérifiables sont exclues des propositions IA.

### Vérifier un import XML

1. Cliquez sur **Importer CSV / XML** et choisissez votre fichier. La fenêtre indique les pièces retenues et les lignes exclues. **Annuler** conserve le set et la construction en cours.
2. Astra reconnaît les correspondances uniques, les codes identiques et les alias LDraw qui renvoient tous à la même pièce sans changer sa couleur ni sa géométrie. Par exemple, dans la bibliothèque Studio testée, BrickLink `3069` donne `30070.dat` et `3069b.dat`. Le premier fichier déclare le second comme cible de son alias. Astra retient donc `3069b` une seule fois.
3. Pour une ligne **Variante à choisir**, sélectionnez la ligne puis le code LDraw dans la liste sous le tableau. La miniature dépend des fichiers installés. Le choix s’applique aux lignes de même référence et couleur BrickLink. En cas de doute, laissez la ligne exclue.
4. Si vous cochez **Mémoriser mes choix**, Astra les conserve après validation dans `correspondances.local.json`, à côté de `config.json`. Ils restent modifiables et sont ignorés si le code disparaît des possibilités. Supprimez ce fichier pour oublier tous vos choix.
5. **Exporter le rapport CSV** enregistre les codes d’origine, les quantités, les correspondances et les motifs d’exclusion. **Importer uniquement les lignes validées** remplace votre set avec les seules pièces retenues. Sans ligne valide, le bouton reste désactivé. Les contrôles de disponibilité des couleurs et de géométrie avant construction restent actifs.

Pour essayer sans modifier votre inventaire, ouvrez [le fichier de contrôle](examples/import-3069.xml). La bibliothèque testée donne trois pièces retenues, dont deux tuiles 3069, et une ligne volontairement inconnue. Cliquez sur **Annuler**. Pour contrôler le contraste en mode sombre Windows, cliquez sur **Retirer la ligne** sans sélection. L’alerte doit afficher un texte sombre sur fond clair.

## Résultats et limites

Chaque réussite crée un dossier daté dans `sorties`. Il contient `modele.io`, `modele.ldr`, `notice.html`, `notice.pdf`, deux vues PNG par étape, `set.csv`, `utilisees.csv`, `restantes.csv`, `plan.json` et `controles.json`. Les ajouts en rose servent uniquement au repérage.

Avec **Envoyer**, le modèle IA choisit les pièces, positions et étapes. Avec **Architecte V3.0**, Python développe les opérations proposées avant votre validation. Astra vérifie le cumul par référence et couleur avant toute pose, puis appelle le serveur Studio en Python. Après chaque étape, il contrôle les collisions, les connexions, les couleurs et la nomenclature réelle. Les deux fichiers finaux sont contrôlés. Au-delà de 200 pièces ou de 40 étapes, le montage intermédiaire se fait en LDraw, puis Astra le convertit au format Studio. Les vues de la notice sont calculées progressivement. Les transparences y sont approximées et une pièce masquée peut rester invisible dans le détail. Avec **Envoyer**, si une étape échoue, l’IA peut corriger son plan dans la limite de 1 à 5 essais. En cas d’échec définitif, aucun nouveau modèle n’est publié. Le mode exemple utilise un plan local fixe et n’appelle aucun modèle.

Cette version accepte jusqu’à **1 200 pièces et 200 étapes**, avec rotations horizontales par quarts de tour. Les attaches simplement supposées, les géométries manquantes et les couleurs inconnues bloquent la validation. Le contrôle géométrique applique les tolérances du serveur amont. Il ne garantit ni la résistance mécanique, ni la stabilité, ni la fidélité artistique à votre demande. Les modifications faites ensuite dans Studio ne sont pas réimportées.

## Dépannage

| Problème | Action |
| --- | --- |
| Studio absent | Vérifiez le dossier par défaut `C:\Program Files\Studio 2.0`. Sinon, ouvrez « Modifier les variables d’environnement pour votre compte » dans Windows, créez `STUDIO_DIR` avec le dossier contenant Studio.exe puis relancez Astra. |
| Clé ou modèle manquant | Complétez la configuration ou revenez à Exemple local et Maison. |
| Erreur de fournisseur | Vérifiez le modèle, l’adresse, la clé et le quota. Pour une IA locale, vérifiez que le serveur fonctionne. |
| Set vide ou insuffisant | Ajoutez des pièces, vérifiez les codes de couleur ou demandez un objet plus petit. |
| Téléchargement interrompu | Relancez la recherche dans Assistance et mises à jour. Pour une installation depuis les sources, relancez Installer.cmd. |
| Caveman indisponible | La requête utilise le JSON complet. Relancez l’installation pour rétablir la compression. |

## Intégrations et essais depuis les sources

Le programme démarre par `python -m astra`. L’installation utilise un environnement Python 3.12 isolé et clone [BrickLink Studio MCP](https://github.com/kacper673/BrickLink-Studio-MCP/tree/3b3668b73c8dde949f3a0585c436a01657db07f2) (MIT, Kacper Raczka) sous `vendor`, sans modification. Elle installe [Caveman MCP](https://github.com/JuliusBrussee/caveman/tree/main/mcp) (Apache 2.0, Julius Brussee), binaire x64 bin-v5.1.0 contrôlé par empreinte. Les appels stdio encodent et redécodent le catalogue. Le format TOON est retenu uniquement si les données sont identiques et le texte plus court. La réduction réelle du nombre de jetons dépend du modèle.

Pour vérifier votre installation Windows, double-cliquez sur **Verifier.cmd**. Ce diagnostic lance les tests, génère la maison dans un nouveau dossier et demande son ouverture réelle dans Studio. Vérifiez visuellement les 19 pièces et les sept étapes.

Pour exécuter les tests depuis le dossier de l’application, utilisez `.venv\Scripts\python.exe -m unittest discover -v`. Les essais géométriques exigent la bibliothèque Studio. Les tests unitaires simulent le clic d’ouverture. Le diagnostic Windows effectue ensuite un lancement réel. Aucun test ne consomme de crédit IA.

La maison de la première version a été ouverte et vérifiée visuellement par l’utilisateur dans Studio 2.0 sous Windows. Le phare est un essai distinct. Pour reproduire le test de capacité, utilisez ces deux commandes dans une invite de commandes Windows ouverte dans le dossier des sources.

```bat
set ASTRA_TEST_LARGE=1
.venv\Scripts\python.exe -m unittest tests.test_large -v
```

Ces essais vérifient les deux modes de construction, les contrôles, les maquettes, les listes et les 400 PNG par mode dans des dossiers temporaires. Le test V2 réimporte les deux fichiers et compare les placements au plan approuvé. Pour conserver le résultat, lancez le phare depuis l’interface.

Projet indépendant. LEGO et BrickLink sont des marques de leurs propriétaires respectifs. Les données de Studio ne sont pas redistribuées.
