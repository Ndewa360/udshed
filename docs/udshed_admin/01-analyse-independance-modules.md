# 1. Un module désactivé peut-il empêcher un module activé de fonctionner ?

*Analyse du code d'udshed (branche `feat/udshed-admin-licence`, à partir de `develop` au 17 décembre 2026).*

## Réponse courte

**Oui, aujourd'hui il le pourrait ; non, après les préparatifs décrits au document 3.**
Le code n'a jamais été pensé par modules : des fonctions centrales appellent tous les domaines, et certaines
briques communes sont rangées dans un domaine particulier. Rien d'insurmontable : une fois ces points
corrigés, chaque module optionnel ne dépend plus que du socle et des prérequis qu'il déclare, et cela se
vérifie par des tests automatiques.

## Principe retenu : désactiver n'est pas désinstaller

Tout le code et toutes les tables sont installés chez chaque client. Un module désactivé :

- disparaît des menus, des pages d'accueil et des espaces étudiant et enseignant ;
- refuse ses appels au serveur (écrans, API, pages web publiques) ;
- ne déclenche plus ses automatismes (tâches planifiées, réactions aux enregistrements, notifications) ;
- garde ses données intactes : réactivé, il retrouve tout.

Conséquence importante : **les liens entre données ne cassent jamais**. Qu'une séance d'examen pointe vers
une salle ou qu'un paiement pointe vers une mesure disciplinaire ne pose aucun problème, puisque les
tables existent toujours. Le risque vient uniquement du **code qui s'exécute** : un écran ou un
automatisme d'un module actif qui appellerait le code d'un module coupé.

## Méthode

Une cartographie automatique du code a relevé, pour chaque élément, à quel domaine il appartient et ce
qu'il utilise :

| Mesuré | Nombre |
|---|---|
| Modules Python | 450 |
| DocTypes (dont tables enfants) | 124 |
| Pages du desk | 29 |
| Fichiers JavaScript | 79 |
| Menus (barres latérales) | 13 |
| Fonctions serveur publiées | 348 (dont 18 accessibles sans connexion) |
| Règles de notification | 65 |

Quatre sortes de liens ont été comptées entre domaines : les imports Python, les références écrites en
toutes lettres (hooks, tâches), les appels des écrans vers le serveur, et les liens entre DocTypes.

## Ce que révèle la cartographie

### a. Des briques communes rangées dans un domaine

Ces éléments sont classés « planning », « scolarité » ou « notes », mais servent à tout le monde :

| Élément | Rôle réel | Utilisé par |
|---|---|---|
| `api.planning_permission` | périmètre de chaque utilisateur (classes, filières, années) | grille, notes, réinscription, Insight, partenariats, droits |
| `utils.planning_conflits` (`classes_du_cours`, `cours_lies`) | classes d'un cours, cours liés | grille, saisie des notes, colonnes de CC, espace étudiant |
| `utils.types_seance`, `utils.jours_planning` | vocabulaire des séances, jours de la semaine | réglages, documents, notifications, Insight |
| `Calendar Planing`, `Planning Period`, `Building`, `Room` | créneaux horaires et salles | niveaux des filières, sessions d'examen, surveillances, soutenances, événements |
| `utils.actes` (partie moteur) | moteur des modèles de documents | **tous** les documents imprimés |
| `utils.acquis` | calcul LMD des acquis | réinscription, délibérations, diplomation, relevés |

**Correction :** les déplacer dans le socle. Il s'agit de réorganiser le code, pas de changer son comportement.

### b. Notes et scolarité sont inséparables

La réinscription calcule la progression à partir des résultats (`api.reregistration` →
`api.resultat_academique`, `utils.deliberation`). En sens inverse, les délibérations et les corrections de
notes modifient progressions et réinscriptions. Il y a 23 liens entre les deux domaines.

**Conclusion :** les séparer obligerait à inventer une scolarité sans notes (progression saisie à la main),
ce qui n'a pas de sens pour un établissement. **Notes et scolarité restent ensemble dans le socle
académique.**

### c. Les automatismes centraux appellent tous les domaines

`notifications.taches` (13 tâches planifiées), `notifications.attentes` (la file « À faire »),
`notifications.evenements` et les réactions déclarées dans `hooks.py` appellent directement les fonctions
des finances, des stages, du planning, des concours, de la direction…
Exemples : `utils.frais.apres_inscription` à chaque inscription, `utils.dossier_enseignant` à chaque
modification d'un cours, `utils.materiel` à chaque séance.

**Correction :** chaque automatisme vérifie que son module est actif avant d'agir. Un module coupé ne
produit ni tâche, ni rappel, ni notification, et ne bloque aucun enregistrement.

### d. Les écrans qui rassemblent plusieurs domaines

- **Espace étudiant** : grille, planning, notes, documents, frais, moratoires, tickets, requêtes,
  discipline, événements, stages.
- **Espace enseignant** : documents de vacation, tickets, surveillances, sollicitations.
- **Accueil** et **Réglages Udshed** : tuiles et sections de tous les domaines.

**Correction :** chaque onglet, tuile ou section n'est affiché que si son module est actif.

### e. Des dépendances légitimes entre modules optionnels

| Module | Utilise | Raison | Traitement |
|---|---|---|---|
| Partenariats | Planning | vacation = heures **faites** × tarif ; les heures viennent des séances | prérequis déclaré |
| Pilotage | Planning (et Finances pour l'Insight financier) | statistiques de séances, de paiements | prérequis déclaré, onglet financier selon Finances |
| Admission | Finances | frais de dossier, ticket du candidat | facultatif : sans Finances, pas de ticket |
| Socle | Finances, Stages, Partenariats | frais à l'inscription, blocage des actes pour impayés, fiches de stage, documents de vacation | facultatif : chaque appel vérifie le module |
| Planning | Stages | une période de stage bloque les cours | facultatif : sans Stages, aucune période n'existe |

### f. Ce qui se bloque mal aujourd'hui dans Frappe

Frappe n'affiche une entrée de menu que d'après les **rôles** de l'utilisateur : il ne consulte pas nos
contrôles de permission. Couper un module demande donc d'agir à trois endroits :

1. **au chargement du desk**, retirer des menus, du dock et de l'accueil les entrées des modules coupés ;
2. **à chaque appel au serveur**, un contrôle central refuse les fonctions et les DocTypes d'un module coupé ;
3. **dans chaque automatisme**, la vérification décrite au point c.

## Comment le prouver, durablement

1. **Un test d'architecture** reprend cette cartographie à chaque exécution de la suite de tests :
   il échoue si le socle importe un module optionnel, ou si un module en utilise un autre sans l'avoir
   déclaré comme prérequis.
2. **La suite de tests est rejouée avec chaque module coupé**, l'un après l'autre : les tests du socle
   et des modules restants doivent tous passer.
3. **Des tests de licence** couvrent la clé falsifiée, expirée, d'un autre domaine, et la clé de
   développement utilisée sur un vrai domaine.

Tant que ces tests passent, un module coupé ne peut pas casser un module actif.
