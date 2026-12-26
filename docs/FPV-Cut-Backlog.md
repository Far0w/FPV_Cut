---
tags:
  - fpv-cut
  - roadmap
version_reference: "0.12.1"
cible: "1.0-beta.1"
date: 2026-12-26
---

# FPV Cut | Des rushs aux shorts verticaux

**Objectif proposé** — Avec 30 minutes brutes de DVR, obtenir 10 shorts distincts au format 9:16 que le pilote publierait sans retouche, en moins de 10 minutes de travail actif. Viser 15 si les vols sont riches en figures. Le nombre retenu dépend des rushs. Il peut être inférieur à dix.

**Première tâche** — Reproduire les essais A et B ci-dessous, puis enchaîner les inserts et les extensions dans une même file de relecture. Le pilote doit pouvoir refuser un plan avant de le retrouver dans plusieurs exports.

**Indicateur de succès sur les réseaux** — Déterminer quelles associations de cadrage, d’accroche et de durée retiennent le mieux le public. Garder les données de publication séparées des mesures de production.

## Point de départ

- [x] **0.6 à 0.8** — Copies de lecture, bornes In / Out, aide à la correction des trous en Classic.
- [x] **0.9 à 0.9.1** — Montage Adaptive, détection des arrêts, verrouillage des bornes et filtrage de la neige analogique.
- [x] **0.10** — Projets nommés, sauvegarde locale, progression par vol et durée de musique suggérée.
- [x] **0.11** — Tags de figures, détection de crashs et génération de 1 à 5 shorts.
- [x] **0.12 à 0.12.1** — Interface Telemetry, revue des crashs par vol, mise en page pleine largeur et import HDZero TS.
- [x] **Vérification technique** — 17 tests sur 17 réussis avec Python et FFmpeg dans un environnement Linux. Les tests TS utilisent un flux synthétique. La validation sur les DVR réels et sur les PC des pilotes reste à faire.

**Diagnostic proposé** — Alpha privée utilisable de bout en bout. Dans Shot sequence, Play cut permet déjà de regarder un plan isolé. Le besoin est de passer rapidement en revue tout ce que le logiciel a ajouté et de rejeter les passages indésirables. Un crash confirmé reste un moment ordinaire dans le montage long. Les shorts disposent déjà d’un filtre dédié.

## Calendrier et priorités

| Semaines | Version | Priorité | Résultat pour le pilote | Statut |
| --- | --- | --- | --- | --- |
| 1–2 | 0.13 | P0 | Revoir les plans ajoutés, exclure et recalculer | À faire |
| 3–4 | 0.14 | P0 | Retrouver les refus dans tous les montages et après réouverture | À faire |
| 5–6 | 0.15 | P0 | Exporter en 9:16 et comparer trois cadrages sur téléphone | À faire |
| 7–8 | 0.16 | P0 | Choisir une accroche et un rythme pour 5 à 60 secondes | À faire |
| 9–10 | 0.17 | P0 | Passer de 5 à 10–15 shorts avec présélection et dédoublonnage | À faire |
| 11–12 | 0.18 | P1 | Animer la composition et proposer des effets facultatifs | Reportable |
| 13–14 | 0.19 | P0 | Lancer une démo et exporter sur Windows sans ligne de commande | À faire |
| 15–16 | 1.0-beta.1 | P0 | Mesurer autonomie et production sur cinq sessions | À faire |
| Selon retours | 1.0-beta.2 | P0 | Faire confirmer les corrections par les pilotes concernés | À décider |
| Après validation | 1.0 stable | P0 | Distribuer une version vérifiée avec ses limites connues | À décider |

Le calendrier suppose deux semaines par jalon, sans date de démarrage imposée. Réestimer après la 0.13. Les tâches P0 sont nécessaires à l’essai sur le terrain. Les tâches P1 peuvent attendre si la qualité du tri ou l’export pose problème. Les expériences P2 viennent après la bêta.

## Règles de mesure

- Un short **publiable** s’ouvre sur téléphone, respecte les refus et les choix du pilote, reste lisible sous l’interface simulée et ne demande aucune retouche vidéo ou audio. Demander « Le publierais-tu tel quel ? » après visionnage.
- Un short **distinct** comporte un passage principal inédit dans le lot. Un nouvel habillage, une autre accroche, une musique différente ou un autre angle de recadrage du même passage sont des variantes. Une nouvelle tentative de la même figure peut compter si les images sont différentes.
- Un **lot** peut contenir plus de fichiers que de passages principaux. Conserver un identifiant par passage et par variante. Le pilote choisit au maximum une version retenue par groupe.
- Le **temps actif** va de la sélection du dossier à la validation des MP4. Inclure marquage, écoute, visionnage, attente surveillée, corrections et relances. Relever séparément le calcul sans intervention, la durée totale écoulée et les éventuelles minutes d’assistance. La publication sur les réseaux est hors mesure.
- **Taux de sélection** = passages distincts retenus ÷ passages distincts proposés. Si aucun passage n’est proposé, noter « sans objet » et zéro short retenu. Exemple fictif du PDF, 18 fichiers, 12 passages, 10 retenus, soit 83 %.
- **Budget de 9 min 30 à tester** — 2 min 30 de tri, 1 min pour la musique, 4 min 30 de revue et 1 min 30 de corrections et d’export. Le reliquat de 30 secondes laisse une marge sous le seuil de 10 minutes.
- **Durée de revue minimale** — Additionner les durées des vidéos visionnées. Dix vidéos de 15 s prennent 2 min 30 à vitesse normale. Quinze prennent 3 min 45. Dix vidéos de 60 s dépassent le budget dès qu’une autre action est nécessaire.

## Deux montages de référence

Créer un nouveau projet avec les médias de `shorts-demo` sans charger les marqueurs préremplis. Sélectionner Adaptive, `motion.mp4` et `timing.m4a`. Placer trois moments synchronisés à 3, 20 et 37 secondes, chacun noté 5/5, avec 2 secondes avant et après, sans verrouillage. Marquer les accents à 2, 8 et 14 secondes.

| Essai | Changement | Résultat observé avec le moteur 0.12.1 | Test à ajouter |
| --- | --- | --- | --- |
| A | Trois accents à 5/5 | 16 s, dont 4 inserts de 1,5 s, soit 6 s sur 16. | La file présente les quatre ajouts dans l’ordre du montage. |
| B | Baisser les trois accents à 2/5 | 16 s, zéro insert. Les deux premiers moments débordent de 2 s chacun. | La file montre les plages source de 5 à 7 s et de 22 à 24 s. |
| C | Reprendre A et ajouter le tag Crash au moment à 20 s | Les sept plans du montage long restent identiques. | En 0.14, exclusion des crashs activée, aucune image de 18 s inclus à 22 s exclu ne subsiste. |

Ces résultats viennent de la planification sur des images synthétiques. Ils ne mesurent ni le taux de mauvais plans ni la fréquence des crashs sur un vol réel. Si le moteur évolue, vérifier aussi les règles sur des séquences figées.

## 0.13.0 | Revoir les ajouts dans le montage long Adaptive

**Découpage** — Commencer par une file en lecture seule. Ajouter ensuite le refus et le recalcul pour la même session. Le moteur doit s’appuyer sur les intervalles du fichier source, car l’ordre des plans change au recalcul.

- [ ] **13.1 · Inventaire** — À partir de `order`, `segments` et des fenêtres In / Out, retourner chaque Auto cut et chaque portion Extended. Si les deux côtés dépassent, présenter les deux portions séparément. Afficher le nombre d’ajouts et leur durée totale hors contexte.
- [ ] **13.2 · Lecture** — Dans Edit, ajouter « Review auto cuts ». Enchaîner les plages dans l’ordre de sortie avec 0,5 s de contexte de chaque côté, limité aux bornes disponibles. Afficher le nom source, les temps source et la position dans le montage. Prévoir lecture, précédent et suivant au clavier.
- [ ] **13.3 · Décision** — Garder, exclure ou annuler. Exclure uniquement les images ajoutées. Ne pas exclure le contexte affiché. Une décision « garder » vaut pour un intervalle précis et ne verrouille pas le montage.
- [ ] **13.4 · Recalcul** — Retirer les plages refusées des candidats, y compris les extensions et les tentatives de secours. Invalider le cache du plan. Respecter les accents des figures conservées et les limites verrouillées. Signaler toute figure perdue et proposer une version plus courte si nécessaire.
- [ ] **13.5 · Contrôle** — Montrer les seuls ajouts nouveaux ou modifiés après recalcul. Signaler ceux qui restent à voir avant export. Permettre l’export direct si le pilote choisit d’ignorer la revue.
- [ ] **13.6 · Tests** — Couvrir A et B, une extension des deux côtés, zéro ajout, l’annulation et l’absence de remplacement. Comparer les sources, bornes, ordre et temps musicaux de la prévisualisation et de l’export.
- [ ] **Sortie** — Sur un projet réel avec OSD de fin de vol ou manipulation à la main, rejeter le passage, recalculer deux fois et rendre le MP4. Aucune image refusée ne revient.

**Points de code** — `interface.html` construit les lignes de Shot sequence et propose déjà Play cut. `adaptive.py` produit les intervalles. Dans `app.py`, inclure les exclusions dans la clé du plan. Prévisualisation et export doivent utiliser les mêmes décisions.

## 0.14.0 | Garder les décisions d’une session à l’autre

- [ ] **14.1 · Exclusions manuelles** — Depuis Mark footage, tracer et retirer une zone interdite, même avant le montage. Proposer des motifs facultatifs, par exemple OSD, portage du drone, crash ou autre. Conserver les fenêtres des figures.
- [ ] **14.2 · Projet** — Enregistrer dans le JSON les plages par fichier relatif et les paramètres des filtres. Accepter les anciens projets sans exclusions et préserver leurs réglages. Invalider les décisions si la source est remplacée. Vérifier les noms identiques dans des sous-dossiers différents.
- [ ] **14.3 · Crashs** — Proposer un réglage explicite pour le montage long. Pour les nouveaux projets, exclure par défaut les crashs confirmés. Garder les suggestions en attente sans effet. Réutiliser le principe du masque des shorts. Une exclusion manuelle reste prioritaire si le pilote réactive les crashs.
- [ ] **14.4 · Modes** — Appliquer les exclusions aux plans synchronisés, libres, ajoutés ou prolongés et aux shorts. En Classic, afficher un conflit quand une plage interdite empêche de tenir les bornes. Ne jamais modifier les originaux.
- [ ] **14.5 · Compatibilité** — Couvrir C, les intervalles qui se chevauchent, la réouverture, le changement de mode, la sauvegarde et les anciens projets. Conserver le test du comportement historique quand le filtre de crashs est désactivé.
- [ ] **14.6 · Essai guidé** — Observer deux pilotes, l’un en analogique et l’autre en HDZero. Leur faire identifier une image indésirable, l’exclure, sauvegarder et rouvrir. Relever les consignes qu’il a fallu donner.
- [ ] **Sortie** — Aucune image interdite après réouverture et export d’un montage long et d’un short. Les anciens projets restent lisibles. Transformer les deux difficultés les plus fréquentes en tâches pour la 0.19.

**Points de code** — `project_files.py` valide les données du projet. `shorts.py` possède déjà des masques de crash. Mutualiser la règle d’exclusion avec `adaptive.py` et `planner.py` pour limiter les écarts entre modes.

## 0.15.0 | Composer en 9:16

- [ ] **15.1 · Sortie** — Ajouter un mode Social à Build shorts avec sortie MP4 1080 × 1920, sans étirement. Conserver la résolution historique pour les anciens projets et pour le montage long.
- [ ] **15.2 · Triptyque** — Empiler trois bandes de 1080 × 640. Au centre, figure à vitesse normale. En haut et en bas, chercher des lignes droites, sans variation brutale de lumière, neige, OSD gênant, portage ou crash. Assombrir et désaturer les bandes secondaires. Proposer ×0,5 à partir de 60 i/s pour une sortie à 30 i/s. À faible cadence, garder la vitesse normale ou choisir un fond flouté.
- [ ] **15.3 · Focus** — Prévoir 480 / 960 / 480 px. Permettre le choix entre des plans secondaires calmes et un fond flou. Si les plans secondaires distraient ou sont indisponibles, garder la figure au centre sur fond discret.
- [ ] **15.4 · Plein écran** — Autoriser le repositionnement horizontal par moment et un repère manuel sur le sujet. Signaler si une partie critique sort du cadre. Afficher l’image originale à côté du résultat.
- [ ] **15.5 · Aperçu téléphone** — Simuler les zones de boutons et de légendes pour TikTok, Reels et Shorts. Masques ajustables et désactivables, jamais incrustés dans le fichier. Sauvegarder le cadrage par moment.
- [ ] **15.6 · Compatibilité** — Faire passer les trois bandes par les mêmes filtres d’exclusion. Tester 4:3, 16:9, TS, MOV, rotation et résolution mixte. Confirmer l’alignement musical à une image près.
- [ ] **Sortie** — Exporter un MOV et un TS avec les trois profils. Contrôler les six MP4 sur téléphone. Aucun étirement ni passage interdit. Le sujet reste visible pendant la figure.

| Profil | Hauteur du centre | Largeur 16:9 visible | Largeur 4:3 visible |
| --- | --- | --- | --- |
| Triptyque | 640 px | 94,9 % | 100 % |
| Focus | 960 px | 63,3 % | 84,4 % |
| Plein écran | 1 920 px | 31,6 % | 42,2 % |

Ces chiffres supposent un remplissage sans étirement. Largeur visible = minimum de 100 % et du rapport entre le ratio de la bande et celui de la source. Pour une vidéo 4:3 en Triptyque, environ 21 % de la hauteur disparaît.

## 0.16.0 | Donner une structure à chaque short

- [ ] **16.1 · Durée** — Étendre la plage de 20–60 à 5–60 secondes dans l’interface, le projet et le moteur. Autoriser une seule figure pour les vidéos très courtes. Tester les deux bornes, les pistes courtes et les accents rares.
- [ ] **16.2 · Accroche** — Ajouter un attribut facultatif et indépendant de la note technique. Choix automatique, manuel ou désactivé. Essayer obstacle étroit, passage très proche, figure déjà engagée, aperçu d’un échec, révélation, mystère ou question à l’écran.
- [ ] **16.3 · Récit** — Exploiter les tags, les verrouillages et les accents. Proposer les structures compatibles avec les rushs. Pour les échecs et crashs, exiger un choix explicite. Une exclusion manuelle reste prioritaire.
- [ ] **16.4 · Musique** — Préparer une plage de musique réutilisable avec ses accents. Permettre de valider ou de corriger les accents suggérés et de couper son et texte pour contrôler la lisibilité de l’ouverture.
- [ ] **Sortie** — Tester trois durées et trois structures. Après une première seconde sans son, demander à un spectateur extérieur au FPV ce qu’il s’attend à voir. Consigner ce qu’il comprend, puis vérifier que la suite tient cette promesse.

| Structure | Durée indicative | Condition de montage |
| --- | --- | --- |
| Impact immédiat | 5–9 s | Une figure lisible et son issue |
| Boucle | 6–12 s | Raccord de mouvement en fin de séquence |
| Chute inattendue | 8–15 s | Crash autorisé, placé à la fin |
| Difficulté croissante | 12–20 s | Du plus lisible au plus spectaculaire |
| Échecs puis réussite | 12–25 s | Plusieurs tentatives du même obstacle, puis réussite |
| Vol continu | 15–30 s | Trajectoires compatibles et transitions discrètes |

## 0.17.0 | Obtenir plus de cinq shorts sans répéter la même figure

- [ ] **17.1 · Présélection P0** — Pendant l’analyse locale, extraire des fenêtres candidates autour de mouvements marqués et de changements de direction. Écarter les arrêts, pertes de signal et zones refusées. Ne pas confondre intensité du mouvement et qualité. Proposer des miniatures en mouvement, validation au clavier, correction des bornes et ajout manuel.
- [ ] **17.2 · Comparaison P0** — Sur trois sessions annotées manuellement, comparer moments retenus, figures manquées et temps de tri. Contrôler les faux positifs dus aux vibrations, à l’OSD et au portage. Ajouter une détection spécifique si ces motifs dominent.
- [ ] **17.3 · Taille du lot P0** — Retirer le plafond de cinq dans tous les niveaux de validation. Proposer un mode automatique et des cibles 5, 10, 15 ou personnalisées. Afficher le nombre réalisable et la durée cumulée de relecture. Traiter les rendus en file avec progression, interruption et reprise.
- [ ] **17.4 · Diversité P0** — Attribuer une seule fois chaque passage principal. Regrouper les marqueurs en double qui recouvrent la même action dans un fichier. Signaler les plans secondaires trop répétés. Ne jamais combler un manque en dupliquant une figure.
- [ ] **17.5 · Variantes P0** — Permettre une à cinq versions par groupe sans gonfler le nombre de shorts distincts. Montrer d’abord une seule proposition par groupe. Comparer les variantes à la demande, choisir une gagnante et exporter seulement la sélection.
- [ ] **17.6 · Boucle P1** — Comparer la première et la dernière image selon la direction, l’horizon, la vitesse, les couleurs et la position dans la mesure. Écouter la jonction sur trois lectures. Abandonner la boucle si aucun raccord convaincant ne respecte les limites.
- [ ] **17.7 · Chronométrage P0** — Mesurer le temps de validation des figures et des accents, de revue et de correction. Permettre de noter les attentes machine et les interruptions. Garder le suivi local et facultatif.
- [ ] **Sortie** — Sur une session riche de 30 minutes, générer au moins dix propositions distinctes. Sur une session avec sept passages admissibles, demander quinze shorts et obtenir sept groupes au plus avec une explication. Relire le lot et mesurer combien sont publiables.

**Points de code** — Vérifier ensemble les réglages de Build shorts, la validation de projet, la sélection dans `shorts.py`, les aperçus et les noms de fichiers exportés. L’export du lot doit pouvoir reprendre sans écraser un rendu validé.

## 0.18.0 | Effets facultatifs

- [ ] **18.1 · Cadre dynamique** — Changer de disposition sur un accent. Exemple de 12 s, plein écran de 0 à 2 s, Triptyque de 2 à 5 s, Focus de 5 à 7 s, plein écran de 7 à 10 s puis Focus de 10 à 12 s. Marquer la figure à 6 s.
- [ ] **18.2 · Écho** — Décaler les bandes haute et basse de ±0,5 s autour du plan central sur une à deux secondes. Limiter l’effet aux plages autorisées.
- [ ] **18.3 · Trois tentatives** — Aligner le franchissement du même obstacle sur les trois bandes. Mettre la réussite au centre et garder les crashs sur consentement du pilote.
- [ ] **18.4 · Vitesse et replay** — Tester approche accélérée, passage ralenti et reprise normale. Préserver la synchro du marqueur. Proposer une relecture recadrée d’un passage fort quand la cadence source le permet.
- [ ] **Sortie** — Chaque effet est désactivable sans décaler la figure ni révéler une image refusée. Si les effets ralentissent le tri ou la bêta, les déplacer après la 0.19.

## 0.19.0 | Lancer FPV Cut sans accompagnement

- [ ] **19.1 · Distribution** — Préparer un dossier Windows portable, avec lanceur et dépendances nécessaires, et vérifier les conditions de redistribution des composants retenus. Garder le lancement Python actuel disponible.
- [ ] **19.2 · Première ouverture** — Proposer la démo existante et un parcours guidé en anglais jusqu’au premier MP4. Montrer où retrouver le fichier et comment rouvrir le projet. Intégrer les difficultés relevées en 14.6.
- [ ] **19.3 · Erreurs utiles** — Tester un TS illisible, une source déplacée, un dossier sans droit d’écriture et un espace temporaire insuffisant. Expliquer comment reprendre le projet sans perdre le marquage.
- [ ] **19.4 · Diagnostic local** — Ajouter une copie volontaire des infos utiles, version, OS, navigateur, codec, durée, étape et erreur. Masquer noms, chemins et identifiants locaux. Laisser le pilote relire avant partage. Aucun envoi automatique.
- [ ] **19.5 · Vérification** — Sur deux PC Windows sans Python ni FFmpeg préinstallés, essayer le lancement, la démo, la sauvegarde et un export réel. Inclure un chemin avec espaces et accents. Contrôler la pleine largeur et les boutons sur petit écran.
- [ ] **Sortie** — Les deux PC ouvrent la démo et rendent un MP4 sans commande manuelle. Les tests existants et les nouveaux tests passent. Fournir une note de version et la procédure de retour à la version précédente.

## 1.0-beta.1 | Autonomie et qualité de production

**Préparation** — Vérifier les jalons P0, préparer un paquet identifié, les limites connues et un canal de retour. Choisir si possible cinq pilotes différents de ceux des essais guidés.

### Mission à donner aux pilotes

> Lance la démo, puis crée un projet avec 30 minutes de DVR brut et une musique que tu peux utiliser. Exporte ton premier short vertical. Refuse un passage, enregistre et rouvre le projet. Produis ensuite le lot qui te paraît intéressant. Sur ton téléphone, indique les vidéos que tu publierais sans retouche et pourquoi tu écartes les autres. Tes fichiers peuvent rester sur ton ordinateur.

### Grille de suivi

Démarrer le chronomètre sur le projet personnel après la démo. Si une aide est nécessaire, noter l’étape, puis laisser le pilote finir. Compter une seule fois le premier short s’il figure aussi dans le lot. Le temps de la démo et la vérification imposée de la sauvegarde sont mesurés à part. Conserver toutes les sessions, même les moins exploitables.

| Pilote | Source prévue | 1er export seul | Temps actif | Calcul seul | Fichiers | Groupes | Retenus | Refus respecté | Frein principal |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 | Analogique intérieur | — | — | — | — | — | — | — | — |
| P2 | Analogique extérieur | — | — | — | — | — | — | — | — |
| P3 | HDZero TS courts | — | — | — | — | — | — | — | — |
| P4 | HDZero TS long | — | — | — | — | — | — | — | — |
| P5 | MOV et TS | — | — | — | — | — | — | — | — |

- [ ] **Autonomie** — Au moins quatre pilotes sur cinq exportent seuls leur premier short personnel.
- [ ] **Production** — Au moins trois sessions sur cinq donnent chacune dix shorts distincts publiables en moins de dix minutes actives. Si le seuil échoue, distinguer manque de contenu, détection incomplète et revue trop lente.
- [ ] **Qualité** — Aucun incident critique ouvert. Bloquer l’élargissement en cas de perte de projet, source altérée, refus réintroduit ou export durablement impossible. Pour chaque incident, noter version, configuration, étape, action, résultat attendu et résultat observé sans joindre les chemins privés.
- [ ] **Bêta 2** — Faire rejouer chaque problème après correction par le pilote concerné. Refaire le test de volume si nécessaire. Donner ensuite la priorité aux difficultés citées par au moins deux pilotes.
- [ ] **1.0 stable** — Vérifier les trois critères précédents, les anciens projets, les MP4 sur téléphone et la procédure de retour en arrière. Cinq essais orientent les choix et ne suffisent pas à généraliser à tous les pilotes.

## Après publication | Déterminer ce qui retient le public

Comparer plusieurs vidéos de durée et de sujet proches sur une même plateforme au même âge de publication, par exemple sept jours. Faire varier un seul paramètre à la fois. Commencer par Triptyque contre Focus, puis accroche immédiate contre approche progressive. Si les plateformes ne donnent pas la même mesure, garder les résultats séparés. Une comparaison de publications reste indicative.

| Groupe | Réseau | Durée | Cadrage | Accroche | Vues à J+7 | Rétention initiale | Part moyenne vue | Complétion | Partages / 1 000 vues | Abonnés / 1 000 vues |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A | — | — | Triptyque | — | — | — | — | — | — | — |
| B | — | — | Focus | — | — | — | — | — | — | — |

Noter la définition exacte de la rétention et les relectures si elles sont disponibles. Pour un taux par mille, multiplier le nombre d’actions par 1 000 et diviser par les vues. Laisser vide si le dénominateur est nul. Revoir l’ouverture si le public passe immédiatement, puis le rythme si la rétention baisse au milieu.

## P2 | Expériences après la bêta

- [ ] **Match Cut** — Raccorder deux vols différents à la même phase d’un roll.
- [ ] **Smart Crop** — Ajouter des points clés manuels, puis suivre un obstacle si le recadrage reste une cause fréquente de rejet.
- [ ] **Styles** — Tester Classified, sous forme d’archives de fiction, puis Telemetry, Analog Underground, Clean Cinematic, Industrial et Dreamstate. Comparer lisibilité et cohérence sur plusieurs publications.
- [ ] **Statistiques locales** — Relier les résultats saisis aux choix de montage. Préserver les données indisponibles et éviter toute promesse de vues.
- [ ] **Compatibilité** — Étudier une sortie à 50 ou 60 i/s et simplifier macOS ou Linux si la demande le justifie.

## À chaque release

- [ ] Rejouer les tests depuis le dossier de l’application avec `python -m unittest -v`, puis les scénarios réels concernés.
- [ ] Mettre à jour `VERSION` dans `app.py`, le changelog dans `interface.html` et le README. Tester l’archive extraite dans un nouveau dossier.
- [ ] Consigner le temps passé, les problèmes restants et la décision de diffusion. Replanifier le prochain jalon.
