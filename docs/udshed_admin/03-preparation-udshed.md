# 3. Modifications à faire dans udshed avant `udshed_admin`

*Ordre de réalisation proposé. Rien ici ne change le comportement d'un site où tous les modules sont actifs.*

## Étape 1 — Ranger les briques communes dans le socle

Déplacer les éléments du point a du document 1 : périmètres, classes et cours liés, types de séance,
jours, créneaux et salles, moteur des modèles de documents, calcul des acquis. Les anciens chemins Python
restent valables (simple renvoi) pour ne rien casser.

## Étape 2 — Un registre des modules

Un fichier unique, `udshed/modules.py`, décrit chaque module : son code (`admission`, `planning`…),
son nom, ses prérequis, et ce qui lui appartient (DocTypes, pages, rapports, modules Python, entrées de
menu, tâches planifiées, règles de notification, pages web).

Une fonction `module_actif("finances")` répond à la question partout dans le code.

## Étape 3 — La licence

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

### À l'expiration : blocage

Le desk affiche une page « Licence expirée », avec le moyen de saisir une nouvelle clé. Les comptes
« System Manager » gardent l'accès à cette page. Les pages publiques (candidatures, babillard,
vérification d'un acte) affichent un message d'indisponibilité.

## Étape 4 — Couper un module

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

## Étape 5 — Indicateurs pour `udshed_admin`

Une fonction publiée, protégée par une signature partagée avec le site du propriétaire, renvoie
uniquement des **chiffres agrégés** : nombre d'étudiants inscrits, d'enseignants, de comptes actifs,
modules utilisés, version d'Udshed, échéance de la licence, date de la dernière connexion.
Aucune donnée nominative ne sort du site client.

## Étape 6 — Tests

1. **Test d'architecture** : la cartographie du document 1, rejouée à chaque fois.
2. **La suite complète avec chaque module coupé**, l'un après l'autre.
3. **Tests de licence** : clé valide, falsifiée, expirée, mauvais domaine, clé de développement sur un
   vrai domaine, module absent de la clé.
4. **Essai dans un navigateur** avec un site de démonstration limité à deux modules.

## Ce qui ne change pas

- Les données d'un client ne sont jamais supprimées en coupant un module.
- Un site avec tous les modules actifs se comporte exactement comme aujourd'hui.
- Les droits par rôle et par périmètre restent ceux d'aujourd'hui ; la licence s'ajoute par-dessus.

## Limite à connaître

Chez un client qui s'héberge lui-même, le code Python est lisible sur son serveur : quelqu'un de
déterminé pourrait modifier la vérification. La signature empêche de **fabriquer** une clé, pas de
**retirer** le contrôle du code. Les protections possibles sont la compilation du code de licence
(Cython) et le contrat de licence. Elles ne sont pas prévues dans ces étapes.

## Décisions à prendre avant de coder

1. Valider le découpage (document 2).
2. **Délai de grâce** à l'expiration (par exemple 15 jours d'avertissement avant le blocage), ou blocage immédiat ?
3. **Blocage total**, ou **lecture seule** (consultation possible, plus aucune saisie) ?
4. Faut-il compiler le code de licence (point « Limite à connaître ») ?
