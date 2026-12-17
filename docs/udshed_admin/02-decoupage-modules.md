# 2. Proposition de découpage en modules

*À valider avant tout développement. Les chiffres viennent de la cartographie du document 1.*

## Vue d'ensemble

```
                    ┌──────────────────────────── Socle académique (toujours actif) ────────────────────────────┐
                    │ Établissement · référentiel · grille · étudiants · enseignants · inscriptions et          │
                    │ réinscriptions · notes et délibérations · actes et diplômes · documents · notifications   │
                    └────────────────────────────────────────────────────────────────────────────────────────────┘
                        ▲            ▲              ▲             ▲              ▲                 ▲
                   Admission     Planning       Finances       Stages      Partenariats ─▶     Pilotage ─▶
                  et concours   et salles      étudiantes   et soutenances  (Planning)       (Planning)
```

Six modules optionnels, chacun vendable seul au-dessus du socle, sauf deux qui demandent le Planning.

## Le socle académique (toujours actif)

| Domaine | Contenu |
|---|---|
| Établissement | réglages, années académiques, facultés, filières, niveaux, gouvernance (doyens, DAA, agents de scolarité) |
| Référentiel | catalogue des cours, enseignants, créneaux horaires, bâtiments et salles |
| Grille d'enseignement | UE, matières, cours communs et liaisons, import et export |
| Vie de l'étudiant | fiche étudiant, inscriptions, réinscriptions, acquis antérieurs, progression |
| Évaluation | sessions d'examen, saisie des notes, anonymat et copies, résultats, PV, relevés, délibérations, corrections, équivalences, surveillance des examens, babillard |
| Actes et suivi | modèles de documents, actes académiques, jurys de diplomation, diplômes, requêtes, discipline |
| Plateforme | comptes et droits, périmètres, notifications, accueil, calendrier académique, espaces étudiant et enseignant, site vitrine, licence |

**Pourquoi ce socle est large :** aucun établissement ne peut utiliser Udshed sans ses classes, ses
étudiants et leurs notes, et le document 1 montre que notes et scolarité sont inséparables.

## Les modules optionnels

| Module | Contenu | Prérequis | API publiées |
|---|---|---|---|
| **Admission et concours** | campagnes, candidatures en ligne, pièces, avis des enseignants, concours (épreuves, notes, délibération, liste d'attente), finalisation par l'admis | — | 46 |
| **Planning et salles** | emploi du temps, saisie rapide, duplication, matériel pédagogique, événements, appel et cahier de texte, envoi du planning | — | 44 |
| **Finances étudiantes** | barème des frais, échéances, paiements, tickets, moratoires (Recteur) | — | 15 |
| **Stages et soutenances** | périodes de stage, entreprises, conventions, stages et mémoires, soutenances, fiches de stage | — | 5 |
| **Partenariats enseignants** | vacataires, conventions de vacation, fiches de règlement et de progression, attestations, dossiers enseignants | Planning | 21 |
| **Pilotage** | Insight académique et financier, tableau de bord de l'établissement, « Ma faculté », rapports PDF | Planning (+ Finances pour l'Insight financier) | 6 |

### Ce que devient chaque module quand il est coupé

| Module coupé | Ce qui disparaît | Ce qui continue |
|---|---|---|
| Admission | candidature en ligne, concours, `/candidature`, `/mon-dossier` | inscriptions directes et imports d'étudiants (socle) |
| Planning | emploi du temps, événements, appel, cahier de texte | grille, examens (avec leurs dates et salles), notes |
| Finances | frais, tickets, moratoires, blocage des actes pour impayés | tout le reste ; les actes ne sont plus jamais bloqués pour impayés |
| Stages | stages, soutenances, conventions, fiches de stage | les cours de type « Stage » de la grille restent planifiables |
| Partenariats | vacations, conventions, documents des vacataires | fiches enseignants et grille |
| Pilotage | Insight, tableaux de bord | toutes les données qu'il lisait |

## Offres possibles (suggestion commerciale)

| Offre | Modules | Pour qui |
|---|---|---|
| Essentiel | Socle | petit établissement : scolarité et notes |
| Standard | Socle + Admission + Planning | établissement qui recrute et organise ses cours |
| Complet | tous les modules | université |

Chaque module reste vendable à part : les offres ne sont que des regroupements.

## Points à trancher

1. **Le socle vous convient-il aussi large ?** L'alternative serait d'isoler « Actes et diplomation » et
   « Discipline » dans des modules optionnels ; c'est faisable, mais le gain commercial paraît faible.
2. **Surveillance des examens** : laissée dans le socle avec l'évaluation. Elle pourrait devenir un
   petit module à part.
3. **Événements** : rangés dans le Planning, dont ils occupent l'emploi du temps. Faut-il pouvoir les
   vendre sans le Planning ?
4. **Noms commerciaux** des modules et des offres.
