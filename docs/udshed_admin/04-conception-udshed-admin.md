# 4. Conception de l'application `udshed_admin`

*Proposition. Les questions ouvertes sont en fin de document.*

## Rôle

`udshed_admin` est une application Frappe **séparée**, installée sur **un seul site** : celui du
propriétaire d'Udshed. Elle n'est jamais installée chez un client. Elle sert à :

1. tenir la liste des clients et de leurs sites ;
2. émettre, renouveler et révoquer leurs licences (modules, échéance, domaines) ;
3. livrer les licences aux sites en ligne, et fournir la clé à saisir aux sites hors ligne ;
4. relever les indicateurs agrégés des sites en ligne ;
5. présenter Udshed au public : page d'accueil, contact, demande de démonstration.

Elle s'appuie sur ce qu'Udshed contient déjà : `udshed.licence.signature` pour fabriquer les clés,
`udshed.licence.indicateurs` pour interroger un site. `udshed_admin` dépend donc d'`udshed`
(`required_apps`), sans l'installer sur son site : seul le code Python est utilisé.

## Données

| DocType | Contenu |
|---|---|
| **Client Udshed** | établissement, pays, contacts, statut (prospect, actif, suspendu, résilié), notes |
| **Site Client** | client, URL, domaines, hébergement (chez nous / chez le client), en ligne ou hors ligne, version d'Udshed relevée, dernier contact |
| **Licence Émise** | client, site(s), domaines, modules, échéance (ou illimitée), type, numéro, date d'émission, clé signée, statut (active, remplacée, révoquée) |
| **Relevé d'Indicateurs** | site, date, chiffres (étudiants, inscriptions, enseignants, comptes, dernière connexion, modules, licence) |
| **Demande de Démo** | formulaire public : établissement, contact, effectif, modules souhaités ; devient un prospect |

Une licence n'est jamais modifiée : un renouvellement ou un changement de modules **émet une nouvelle
licence** et marque l'ancienne « remplacée ». L'historique reste complet.

## Livraison des licences

- **Site en ligne** : chaque nuit, le site client demande à `udshed_admin` la licence courante de son
  numéro (`udshed_admin.api.licence_courante`). Une clé n'est pas un secret : elle est signée et liée à
  des domaines, elle ne sert à rien ailleurs. Udshed l'installe si elle est plus récente. Un bouton
  « Envoyer maintenant » dans `udshed_admin` fait l'inverse (envoi direct au site).
- **Site hors ligne** : l'écran de la licence affiche la clé à copier ; l'établissement la colle dans
  son écran « Licence Udshed » ou avec `bench udshed-licence-installer`.

Côté Udshed, cela ajoute une petite tâche quotidienne et un réglage « adresse du centre de licences ».

## Indicateurs

Une tâche quotidienne de `udshed_admin` interroge chaque site en ligne avec une demande signée
(étape 5 du document 3) et enregistre un relevé. Un tableau de bord montre par client : effectifs,
activité, échéance, sites muets depuis plus de 7 jours.

## Rôles

| Rôle | Droits |
|---|---|
| Administrateur Udshed | tout, dont l'émission et la révocation des licences |
| Commercial Udshed | clients, demandes de démo, lecture des licences et des indicateurs |

## Décisions (18 décembre 2026)

1. **Clé secrète de production sur le serveur d'`udshed_admin`** : un fichier `.pem` hors de la base et
   hors de tout dépôt, dont le chemin est donné dans `site_config.json`
   (`udshed_cle_secrete_production`). Émission et renouvellement en un clic. Le serveur d'administration
   doit donc être protégé en conséquence (accès restreint, sauvegardes chiffrées).
2. **Création des sites hébergés : procédure seulement.** `udshed_admin` génère les commandes à lancer
   (`bench new-site`, `install-app udshed`, installation de la licence). L'automatisation viendra plus
   tard.
3. **Page publique plus tard.** Premier lot : clients, sites, licences, livraison, indicateurs.
4. **Nouvelle application, dépôt git à part** : `apps/udshed_admin`, avec un site local
   `admin.localhost` pour le développement.

## Ordre de réalisation

1. Créer l'application et le site `admin.localhost`. ✅
2. DocTypes Client Udshed, Site Client, Licence Client ; émission signée. ✅
3. Livraison : `licence_courante` côté admin, tâche quotidienne et réglage côté Udshed, bouton
   « Envoyer au site ». ✅
4. Relevé des indicateurs et « Tableau du centre » (alertes : sans licence, échéance sous 60 jours,
   aucun relevé depuis 7 jours). ✅
5. Procédure de création d'un site hébergé. ✅
6. Site public : présentation, offres, sécurité, FAQ, démo, contact, pages légales. ✅ (19 décembre)

## Réalisé (18 décembre 2026)

| Élément | Où (`apps/udshed_admin/udshed_admin/`) |
|---|---|
| Clients, sites (domaines normalisés, procédure d'installation) | DocTypes `Client Udshed`, `Site Client` |
| Licences : signée à l'enregistrement, précédente « Remplacée », Renouveler, Envoyer au site, Révoquer, Copier la clé | DocType `Licence Client` |
| Clés secrètes (production : `udshed_cle_secrete_production` ; développement : clé de l'équipe) | `cles.py` |
| Relève par les sites : `udshed_admin.api.licence_courante` (public, limité en débit) | `api.py` |
| Relevés d'indicateurs : tâche quotidienne, bouton « Relever les indicateurs » | `releves.py`, DocType `Releve Indicateurs` |
| Barre latérale « Centre Udshed », dock, tuile de l'écran des applications | `udshed_admin/sidebar`, `dock`, `hooks.py` |
| Rôles « Administrateur Udshed » (tout) et « Commercial Udshed » (lecture des licences) | permissions des DocTypes |
| Tests | `tests/test_centre.py` |

Essai de bout en bout en HTTP réel (`admin.localhost` → `test.localhost`, clé de développement) :
envoi et installation, relève d'une licence plus récente par le client, relève répétée sans effet,
relevé des indicateurs, demande falsifiée refusée (403, erreur notée sur le site), révocation (avis
signé envoyé au site, renvoyé à la relève). Écrans vérifiés dans un navigateur avec un compte qui n'a que
le rôle « Administrateur Udshed ».

**Révocation** (mise à jour du 19 décembre 2026) : seule une licence active se révoque. Le centre signe
alors un avis de révocation qui couvre la licence et celles qu'elle remplaçait (champs « Révoquée le » et
« Avis de révocation » de `Licence Client`) :

- site **en ligne** : l'avis part aussitôt (`udshed.licence.livraison.recevoir_revocation`) ; s'il est
  injoignable, il l'apprend à sa relève de nuit (`licence_courante` renvoie `revoquee` avec l'avis) ;
  bouton « Renvoyer l'avis au site » ;
- site **hors ligne** : « Copier l'avis de révocation », à saisir sur le site dans « Saisir une clé » ;
- le site passe en délai de grâce de 30 jours puis en lecture seule, comme sans clé
  (`03-preparation-udshed.md`, étape 5 ter) ;
- une nouvelle licence émise ensuite pour le même site est livrée à la relève, même au site qui a encore
  la clé révoquée (`licence_courante` regarde d'abord la licence active du site) ;
- une licence révoquée avant cette mise à jour reçoit son avis à la première demande (signé à ce
  moment-là si la clé secrète est disponible).

Un site hors ligne qui ne reçoit pas l'avis garde sa clé jusqu'à l'échéance : pour ces sites, émettre
des licences courtes (un an) et les renouveler.

## Site public (19 décembre 2026)

Servi par `udshed_admin` à la racine du site d'administration (`home_page = "index"`) ; le site vitrine
d'Udshed a été retiré de l'application cliente.

**Décisions** : adresse de réception des formulaires réglable (écran « Site public »,
`contact@ndewa-360.com` par défaut) ; mentions légales à remplir, rien n'est inventé et une ligne vide
n'est pas affichée ; adresse canonique et plan du site suivent `host_name` (domaine non encore choisi) ;
tarifs « sur devis, par modules », aucun prix affiché.

| Élément | Où (`apps/udshed_admin/udshed_admin/`) |
|---|---|
| Pages : `/`, `/fonctionnalites`, `/offres`, `/securite`, `/faq`, `/demo`, `/contact`, `/mentions-legales`, `/politique-de-confidentialite`, `/conditions-utilisation` | `www/` |
| Gabarit commun (meta, Open Graph, JSON-LD Organization/WebSite/BreadcrumbList), macros (formulaire, figures, icônes) | `templates/site_public/` |
| Feuille de style (préfixe `sp-`, police Inter, adaptée au mobile) | `public/css/site_public.css` |
| Visuels (aperçus composés avec des données fictives), image Open Graph, logos, favicon | `public/images/site/` |
| Plan du site (`/sitemap.xml`, seules les pages publiques) et `robots.txt` (bloque `/desk`, `/app`, `/api/`…) | `www/sitemap.py`, `www/robots.py` |
| Formulaires : enregistrés (« Demande Contact ») puis envoyés à l'adresse de réception, accusé de réception, champ piège, 5 envois/h/IP | `site_public.py` |
| Réglages (coordonnées, réseaux, mentions légales, vérification Google/Bing) | DocType unique `Site Public` |
| Demandes reçues : répondre, créer le prospect, marquer ; tuile « Demandes à traiter » | DocType `Demande Contact`, tableau du centre |
| Langue `fr`, inscription publique fermée | `install.py`, correctif `reglages_site_public` |
| Tests | `tests/test_site_public.py` |

**Avant la mise en ligne** : configurer un compte e-mail sortant sur le site d'administration (sans
lui, les demandes sont enregistrées mais `erreur_envoi` est renseigné) ; remplir les informations
légales ; fixer `host_name` sur le domaine choisi ; ajouter le code Search Console ; relire les textes
commerciaux et juridiques.

