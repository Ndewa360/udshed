# 3. Modifications à faire dans udshed avant `udshed_admin`

*Ordre de réalisation proposé. Rien ici ne change le comportement d'un site où tous les modules sont actifs.*

## Étape 1 — Rattacher les briques communes au socle ✅

Les éléments du point a du document 1 (périmètres du planning, types de séance, jours, créneaux,
bâtiments et salles, calendriers, moteur des modèles de documents, calcul des acquis) restent **où ils
sont** : aucun fichier n'est déplacé. Le registre des modules (étape 2) les rattache simplement au socle,
ce qui évite de casser des chemins Python, des imports et des tâches planifiées.

## Étape 2 — Un registre des modules ✅

Un fichier unique, `udshed/modules.py`, décrit chaque module : son code (`admission`, `planning`…),
son nom, ses prérequis, et ce qui lui appartient (DocTypes, pages, rapports, modules Python, entrées de
menu, tâches planifiées, règles de notification, pages web).

Une fonction `module_actif("finances")` répond à la question partout dans le code.

## Étape 3 — La licence ✅

### Contenu d'une clé

Un texte signé contient :

| Information | Exemple |
|---|---|
| client | Université X |
| domaines autorisés | `scolarite.univ-x.cm`, `univ-x.udshed.com` |
| modules | `admission, planning, finances` |
| échéance | 31/12/2027, ou illimitée |
| type | production ou développement |
| émise le, numéro | pour le suivi et le renouvellement |

### Vérification hors ligne

- **Signature Ed25519**, avec la bibliothèque `cryptography`, déjà installée avec Frappe.
- Udshed contient **deux clés publiques** :
  - celle de **production**, dont la clé secrète ne quitte jamais votre site ;
  - celle de **développement**, partageable avec l'équipe, dont les clés ne sont acceptées que sur
    `*.localhost` et `127.0.0.1`.
- La clé est saisie dans un écran « Licence » (Réglages Udshed), ou reçue automatiquement de
  `udshed_admin` quand le site est en ligne. Elle est enregistrée de façon chiffrée.
- Le résultat de la vérification est mis en cache : aucun coût à chaque page.

### En développement

- `bench --site udm.localhost udshed-licence-dev` installe une clé de développement avec tous les modules.
- `--modules admission,planning` reproduit un client qui n'a que ces modules.
- Les tests créent leur propre paire de clés temporaire.

### À l'échéance : grâce de 30 jours, puis lecture seule

| Période | Ce qui se passe |
|---|---|
| 30 jours avant l'échéance | bandeau d'information et rappels aux responsables |
| De l'échéance à J+30 | bandeau d'avertissement partout, rappels ; tout fonctionne encore |
| Après J+30 | **lecture seule** : tout reste consultable, aucune donnée d'Udshed ne peut être créée, modifiée ou supprimée ; bandeau partout |

En lecture seule, le contrôle se fait au plus bas niveau : toute écriture dans une table d'Udshed est
refusée, quel que soit le chemin (formulaire, écran, import, tâche planifiée). Seuls l'écran de licence
et la connexion restent possibles. Une nouvelle clé valide lève la lecture seule immédiatement.

## Étape 4 — Couper un module ✅

1. **Menus** : au chargement du desk, retirer les entrées des modules coupés des barres latérales,
   du dock, de l'accueil et des espaces étudiant et enseignant.
2. **Contrôle central des appels** : avant chaque requête, refuser :
   - les fonctions serveur d'un module coupé (`/api/method/udshed.…`) ;
   - les lectures et écritures de ses DocTypes (formulaires, listes, `/api/resource/…`) ;
   - ses pages web publiques.
   Un seul endroit à maintenir, au lieu d'un contrôle par fonction.
3. **Automatismes** : chaque tâche planifiée, chaque réaction à un enregistrement et chaque règle de
   notification consulte le registre. Les tâches et règles d'un module coupé sont ignorées.
4. **Réglages Udshed** : les sections d'un module coupé sont masquées.
5. **Appels facultatifs entre modules** (point e du document 1) : sans Finances, pas de frais ni de
   blocage pour impayés ; sans Stages, pas de fiche de stage ; etc.

### Réalisé

| Élément | Où |
|---|---|
| Ce qui appartient à chaque module : DocTypes, fonctions, pages, pages web, règles de notification, réglages | `udshed/modules.py` |
| Menus : barres latérales, dock et accueil filtrés au chargement | `udshed/licence/acces.py` (`filtrer_boot`) |
| Contrôle central : fonctions, DocTypes, pages du desk, pages web | `udshed/licence/acces.py` (`avant_requete`) |
| Appels facultatifs : `@si_module("finances")`, etc. | `udshed/modules.py` (`si_module`) |
| Règles de notification et file « À faire » d'un module coupé ignorées | `notifications/__init__.py`, `notifications/attentes.py` |
| Réglages masqués, onglets de l'espace étudiant, tickets des enseignants | JS (`Udshed.module_actif`) |
| Accueil public sans campagne ni candidature quand l'Admission est coupée | `utils/campagne.py`, `fixtures/web_page.json` |
| Tests | `udshed/udshed/tests/test_modules_coupes.py` |

Ce que fait chaque garde quand son module est coupé :

| Module coupé | Effet |
|---|---|
| Finances | ni échéances créées à l'inscription, ni blocage pour impayés, ni retards, moratoires ou tickets ; pas d'onglet « Mes frais » ni de tickets dans l'espace enseignant |
| Planning | pas d'emploi du temps ni d'événements (les salles ne sont plus bloquées par un événement), pas de rappel de cahier de texte, pas d'envoi du planning, pas de pointage du dimanche ; pas d'onglets « Mon planning » ni « Événements » dans l'espace étudiant |
| Stages | pas de rappel de soutenance ; les fiches de stage disparaissent des documents de l'étudiant |
| Partenariats | l'affectation d'un vacataire n'est plus contrôlée par son dossier |
| Pilotage | pas de résumés hebdomadaires de la direction |
| Admission | pas de relance des admis ; accueil public sans candidature, pages `/candidature`, `/mon-dossier` et `/inscription-form` refusées |

Une fonction qui sert les deux côtés est rattachée au module voulu, fonction par fonction. Par exemple,
`api/inscription.py` contient à la fois la finalisation par l'admis (Admission) et la liste des
inscriptions (socle).

## Étape 5 — Indicateurs pour `udshed_admin` ✅

Une fonction publiée renvoie uniquement des **chiffres agrégés** : nombre d'étudiants, inscriptions de
l'année par statut, enseignants, comptes actifs et connectés sur 30 jours, modules actifs, version
d'Udshed, état de la licence, date de la dernière connexion. Aucune donnée nominative ne sort du site
client.

**Protection** : plutôt qu'un secret partagé (qu'il faudrait stocker chez chaque client), la demande est
**signée avec la clé secrète du propriétaire** (Ed25519, la même que pour les licences). Le site client
vérifie la signature avec la clé publique qu'il possède déjà. Une demande n'est valable que 5 minutes et
une seule fois (nonce). Une demande signée avec la clé de développement n'est acceptée que sur un site
local.

| Élément | Où |
|---|---|
| Fonction publiée `udshed.licence.indicateurs.lire` | `udshed/licence/indicateurs.py` |
| Interroger un site : `bench udshed-indicateurs --cle-secrete <pem> --url <site> [--site <hôte>]` | `udshed/commands/__init__.py` |
| Tests | `udshed/udshed/tests/test_indicateurs.py` |

## Étape 5 bis — Livraison des licences ✅

Le centre de licences (`udshed_admin`) livre les licences aux sites en ligne.

| Élément | Où |
|---|---|
| Envoi par le centre : `udshed.licence.livraison.recevoir` (public, limité en débit) | `udshed/licence/livraison.py` |
| Relève quotidienne auprès du centre (`actualiser`), bouton « Rechercher une mise à jour » | idem, tâche `daily` |
| Adresse du centre : champ « Centre de licences », bouton du même nom, ou `udshed-licence-installer … --centre <url>` | `Licence Udshed`, `commands/__init__.py` |
| Tests | `udshed/udshed/tests/test_livraison.py` |

Une clé reçue n'est installée que si elle est valable pour ce site **et plus récente** que la clé en
place : renvoyer une ancienne clé (moins de modules) ne fait rien. La relève fonctionne aussi en
lecture seule : c'est elle qui la lève quand le client a renouvelé.

## Étape 5 ter — Révocation d'une licence ✅ (19 décembre 2026)

Un site dont la licence est révoquée doit fonctionner avec une nouvelle licence valide : il suit le
**même calendrier que sans clé**.

| Élément | Où |
|---|---|
| Avis de révocation « UDSHEDREV1.<contenu>.<signature> » : `numeros` (la licence et celles qu'elle remplaçait), `revoquee_le`, type ; signé par la même clé que les licences | `verification.lire_revocation` (compilé), `signature.signer_revocation` |
| Registre des avis sur le site (champ caché `revocations` de `Licence Udshed`), re-vérifiés à chaque calcul de l'état | `udshed/licence/__init__.py` (`enregistrer_revocation`, `revocations`) |
| Réception : envoi du centre `udshed.licence.livraison.recevoir_revocation` (public, limité en débit, l'avis est signé), relève de nuit (`actualiser`), ou saisie à la main dans « Saisir une clé » (site hors ligne) | `udshed/licence/livraison.py`, `api.installer` |
| Tests | `udshed/udshed/tests/test_revocation.py` |

Effets sur le site :

- cause `revoquee` ; message « La licence d'Udshed de ce site a été révoquée le … par le centre de
  licences : une nouvelle licence valide est nécessaire », dans le bandeau du desk, les pages publiques
  et l'écran « Licence Udshed » (avec la liste des licences révoquées) ;
- 30 jours de grâce à partir du jour où le site **apprend** la révocation (tous les modules restent
  actifs, comme sans clé), puis lecture seule ; les administrateurs système sont prévenus aussitôt
  (« Licence Udshed révoquée : délai de grâce en cours »), puis aux jalons habituels ;
- la clé révoquée ne peut plus être installée, même après l'avoir retirée : la grâce ne repart pas ;
- une nouvelle licence (émise par le centre après la révocation) rétablit tout immédiatement ; la
  relève de nuit la livre au site qui a encore la clé révoquée ;
- un avis non signé par Udshed, ou signé par la clé de développement sur un site qui n'est pas local,
  est refusé ; une ligne ajoutée à la main dans la base ne révoque rien.

Les champs techniques de « Licence Udshed » (clé, première absence, révocations, centre) ne changent
plus jamais par l'enregistrement du formulaire : ils sont relus dans la base (auparavant, `is_new()`
restant vrai pour un DocType unique, la protection ne jouait pas).

**Limite** : un site hors ligne n'apprend la révocation que si l'avis y est saisi ; sinon sa clé reste
valable jusqu'à son échéance. Pour ces sites, émettre des licences courtes et les renouveler.

## Étape 6 — Tests

1. **Test d'architecture** : la cartographie du document 1, rejouée à chaque fois. *En partie fait* :
   le registre est vérifié (chaque DocType, fonction, page, règle et réglage existe).
2. **La suite complète avec chaque module coupé**, l'un après l'autre. ✅
   - `UDSHED_MODULES_COUPES=finances bench --site test.localhost run-tests --app udshed` coupe un ou
     plusieurs modules (séparés par des virgules) pour toute la suite. La variable n'agit qu'en test
     et ne peut que retirer des modules (`udshed.modules.modules_coupes_en_test`).
   - Les tests qui éprouvent un module portent `@exige_module("finances")`
     (`udshed/udshed/tests/outils_modules.py`) : ils sont sautés quand ce module, ou l'un de ses
     prérequis, est coupé. Tous les autres doivent passer.
   - Les tests de la licence et des modules coupés simulent eux-mêmes leurs coupures et ignorent la
     variable.
   - Premier passage : aucun test du socle n'a échoué. Seuls des tests propres au module coupé ont
     échoué (Finances 5, Admission 2, Planning 9 + Partenariats 2 par prérequis, Stages 2), et ils sont
     désormais marqués.
   - Résultat (18/12/2026, 663 tests) : tout passe avec le socle seul (20 sautés), avec chaque module
     coupé tour à tour, et sans rien couper.
3. **Tests de licence** : clé valide, falsifiée, expirée, mauvais domaine, clé de développement sur un
   vrai domaine, module absent de la clé. ✅
4. **Essai dans un navigateur** avec un site de démonstration limité à deux modules. ✅ (Admission et
   Planning : accueil, dock, page et liste refusées, réglages masqués, accueil public.)

## Ce qui ne change pas

- Les données d'un client ne sont jamais supprimées en coupant un module.
- Un site avec tous les modules actifs se comporte exactement comme aujourd'hui.
- Les droits par rôle et par périmètre restent ceux d'aujourd'hui ; la licence s'ajoute par-dessus.

## Limite à connaître

Chez un client qui s'héberge lui-même, le code Python est lisible sur son serveur : quelqu'un de
déterminé pourrait modifier la vérification. La signature empêche de **fabriquer** une clé, pas de
**retirer** le contrôle du code. La compilation du code de licence (Cython) le rend nettement plus
difficile à modifier ; le contrat de licence couvre le reste.

## Décisions (17 décembre 2026)

1. **Découpage** : validé tel que proposé au document 2.
2. **Échéance** : rappels pendant les 30 jours qui précèdent l'échéance, puis **30 jours de grâce**
   avec avertissements, puis passage en **lecture seule**.
3. **Lecture seule** (et non blocage total) : tout reste consultable, plus aucune saisie dans Udshed ;
   un bandeau et des notifications le signalent **partout** (desk, espaces étudiant et enseignant, pages
   publiques, e-mails aux responsables). Les System Managers peuvent toujours saisir une nouvelle clé.
4. **Compilation** du code de licence : oui, au moment de livrer une version aux clients ; en
   développement, le code reste en Python lisible.
5. **Pas de déplacement de fichiers** : les briques communes sont rattachées au socle par le registre.

## Réalisé (étapes 1 à 3)

| Élément | Où |
|---|---|
| Registre des modules, `module_actif()`, prérequis | `udshed/modules.py` |
| Vérification Ed25519 hors ligne (à compiler) | `udshed/licence/verification.py` |
| Fabrication des clés (propriétaire, équipe) | `udshed/licence/signature.py` |
| État, calendrier de l'échéance, cache, installation | `udshed/licence/__init__.py` |
| Lecture seule au niveau SQL (`before_request`, `before_job`) | `udshed/licence/garde.py` |
| Rappels J-30, J-7, J0, J+15, J+30 ; tâches planifiées suspendues en lecture seule | `udshed/licence/taches.py` |
| Bandeau (desk et pages publiques), écran « Licence Udshed » | `public/js/udshed/licence.js`, DocType `Licence Udshed` |
| Commandes bench | `udshed/commands/__init__.py` |
| Compilation pour les livraisons | `scripts/compiler_licence.sh` |
| Tests | `udshed/udshed/tests/test_licence.py` |

### Clés

- **Développement** : la clé secrète est dans `~/.config/udshed/cle_developpement.pem`, hors du dépôt.
  Elle se transmet à l'équipe par un canal privé. La variable `UDSHED_CLE_DEV` permet d'indiquer un
  autre chemin.
- **Production** : le propriétaire la génère seul, sur sa machine :
  `bench udshed-licence-generer-cles --type production --dossier <dossier privé>`.
  Il colle ensuite la clé publique affichée dans `CLES_PUBLIQUES` (`udshed/licence/verification.py`).
  Tant qu'elle manque, aucune licence de production n'est acceptée.

### Commandes

```
bench --site udm.localhost udshed-licence-dev [--modules admission,planning] [--jours 365]
bench --site <site> udshed-licence-etat
bench --site <site> udshed-licence-installer "UDSHED1.…"
bench udshed-licence-generer-cles --type production --dossier <dossier privé>
bench udshed-licence-signer --cle-secrete <pem> --client "…" --domaines a.cm,*.b.cm \
      --modules tous --echeance 2027-12-31 [--sans-filigrane]
scripts/compiler_licence.sh <copie de livraison> [python du serveur client]
```

### À savoir

- Un site sans clé entre en grâce le jour de la migration qui installe la licence. Il passe en
  **lecture seule 30 jours plus tard**. Il faut installer une clé avant ce délai, y compris une clé de
  développement sur les sites locaux.
- Une licence peut retirer la marque Udshed des documents (`--sans-filigrane`). La marque revient en
  lecture seule.
- Le module compilé dépend de la version de Python du serveur client (par exemple 3.14, x86_64).
