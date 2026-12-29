# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Documents « de liste » dessinés avec l'éditeur de modèles (Modele Acte).

Les PV, résultats, fiches d'examen, documents de concours, fiches de scolarité, reçus et
plannings sont des modèles de documents comme les actes : chacun est un « Modele Acte »
dont le TYPE est l'un de ceux de TYPES ci-dessous et dont le SUJET est la famille du document
(Examens et résultats, Concours, Scolarité, Finances, Planning). Un modèle par défaut de chaque
type est créé à l'installation ; il se modifie dans l'éditeur visuel (positions, textes, logo,
cadres, signature, cachet…) et on peut en créer d'autres (un seul « par défaut » par type).

Ces documents s'étendent sur plusieurs pages : l'élément « Tableau de données » s'écoule de page
en page (en-tête de colonnes répété) ; ce qui est dessiné au-dessus du tableau apparaît sur la
première page, ce qui est dessiné en dessous suit la fin du tableau (signatures…).

Chaque écran qui imprime fournit un CONTEXTE :
  variables Jinja propres au type (voir TYPES[type]["variables"]) ;
  tableaux : {source: {"colonnes": [{cle, titre, groupe?, align?}], "lignes": [{cle: valeur, ...}]}}
Le tableau d'un modèle choisit sa source, et peut masquer, renommer ou réordonner les colonnes.
"""

import json

import frappe
from frappe import _
from frappe.utils import escape_html, flt, today

SUJETS = ("Examens et résultats", "Concours", "Scolarité", "Finances", "Planning")

COMMUNES = [
	("etablissement.nom", "Nom de l'établissement"), ("etablissement.institut", "Institut / école"),
	("etablissement.adresse", "Adresse"), ("etablissement.telephone", "Téléphone"),
	("document.date", "Date d'édition"), ("document.lieu", "Lieu"), ("document.numero", "Référence du document"),
	("signataire.titre", "Titre du signataire"), ("signataire.nom", "Nom du signataire"),
	("date_du_jour", "Date du jour"),
]
CLASSE = [("classe.filiere", "Filière"), ("classe.code_filiere", "Code de la filière"), ("classe.niveau", "Niveau"),
		  ("classe.code", "Code de la classe"), ("classe.faculte", "Faculté"), ("annee", "Année académique"),
		  ("semestre", "Semestre")]


COLONNES_TEXTE = {"nom", "etudiant", "intitule", "cours", "rubrique", "valeur", "observation", "matiere", "Nom", "Prénom",
				  "enseignant", "titre", "emargement",
				  "contenu", "travaux", "faits", "decision", "motif", "membres", "surveillants", "rapport", "epreuve", "lieu",
				  "libelle", "matieres", "mesure", "chef", "groupe"}


def _cols(*paires, **options):
	"""Colonnes d'un tableau ; les colonnes de texte (noms, intitulés…) reçoivent la classe « nom » (alignées à gauche)."""
	return [{"cle": c, "titre": t, **({"classe": "nom"} if c in COLONNES_TEXTE else {}), **options.get(c, {})}
			for c, t in paires]


# ---------------------------------------------------------------------- #
#  Registre des types de documents
# ---------------------------------------------------------------------- #
TYPES = {
	"Procès-verbal de matière": dict(
		sujet="Examens et résultats", format="A4 paysage",
		variables=CLASSE + [("matiere.intitule", "Matière"), ("matiere.code", "Code de la matière"),
							("stats.inscrits", "Inscrits"), ("stats.admis", "Admis"), ("stats.echecs", "Échecs"),
							("stats.taux", "Taux de réussite")],
		tableaux={
			# Largeurs du PV d'origine (mm) ; modifiables dans l'éditeur.
			"notes": ("Notes des étudiants", _cols(
				("num", "N°"), ("matricule", "Matricule"), ("nom", "Nom et Prénoms"), ("cc", "CC"), ("cctp", "CCTP"),
				("examtp", "EXAMTP"), ("exam", "EXAM"), ("moy", "MOY"), ("grade", "GRD"), ("points", "PTS"),
				num={"largeur": 11}, matricule={"largeur": 22.5}, nom={"largeur": 90}, cc={"largeur": 14},
				cctp={"largeur": 14}, examtp={"largeur": 14}, exam={"largeur": 14}, moy={"largeur": 15.5},
				grade={"largeur": 13}, points={"largeur": 13.5})),
			"evaluations": ("Évaluations effectuées", _cols(("type", "Type"), ("code", "Code"), ("matiere", "Matière"),
															 ("date", "Date"))),
			"statistiques": ("Statistiques de la matière", _cols(("inscrits", "Inscrits"), ("admis", "Admis"),
																  ("echecs", "Echecs"), ("taux", "Taux de réussite"))),
		}),
	"Procès-verbal d'UE": dict(
		sujet="Examens et résultats", format="A4 paysage",
		variables=CLASSE + [("ue.code", "Code de l'UE"), ("ue.intitule", "Intitulé de l'UE"), ("ue.credits", "Crédits de l'UE"),
							("stats.inscrits", "Inscrits"), ("stats.admis", "Admis"), ("stats.echecs", "Échecs"),
							("stats.en_attente", "En attente"), ("stats.taux", "Taux de réussite"),
							("stats.seuil", "Seuil de validation")],
		tableaux={
			"notes": ("Notes par matière de l'UE (une colonne par matière : code, puis ses crédits)",
					  _cols(("num", "N°"), ("matricule", "Matricule"), ("nom", "Nom et Prénoms"), ("note_ue", "Note UE"),
							("grade", "Grade"), ("points", "Points"),
							num={"largeur": 10}, matricule={"largeur": 26}, nom={"largeur": 78},
							note_ue={"classe": "ue-note"}, grade={"largeur": 20}, points={"largeur": 20})),
			"matieres": ("Matières de l'UE", _cols(("code", "Code"), ("intitule", "Matière"), ("credits", "Crédits"),
												  ("poids", "Poids"), code={"largeur": 18}, credits={"largeur": 15},
												  poids={"largeur": 15})),
			"statistiques": ("Statistiques de l'UE", _cols(("inscrits", "Inscrits"), ("admis", "Admis"), ("echecs", "Echecs"),
															("en_attente", "En attente"), ("taux", "Taux de réussite"))),
		}),
	"Procès-verbal récapitulatif": dict(
		sujet="Examens et résultats", format="A3 paysage",
		variables=CLASSE + [("stats.total", "Étudiants"), ("stats.admis", "Admis"), ("stats.ajournes", "Ajournés"),
							("stats.taux", "Taux de réussite")],
		tableaux={
			# Plusieurs UE par étudiant : une colonne par UE (code vertical, crédits dessous), ajoutée à l'impression.
			"etudiants": ("Récapitulatif par étudiant (une colonne par UE : code vertical, crédits dessous)",
						  _cols(("num", "Num"), ("matricule", "Matricule"), ("nom", "Nom"), ("sem_ant_mpc", "MPC"),
								("sem_ant_tcc", "TCC"), ("tci", "TCI"), ("tcc", "TCC"), ("cycle_tci", "TCI"),
								("cycle_tcc", "TCC"), ("cycle_pct", "%val"), ("mps", "MPS"), ("mpc", "MPC"),
								("mention", "MENTION"),
								num={"largeur": 10, "vertical": 1}, matricule={"largeur": 24}, nom={"largeur": 96},
								sem_ant_mpc={"largeur": 14.5}, sem_ant_tcc={"largeur": 14.5}, tci={"largeur": 14.5},
								tcc={"largeur": 14.5}, cycle_tci={"largeur": 14.5}, cycle_tcc={"largeur": 14.5},
								cycle_pct={"largeur": 14.5}, mps={"largeur": 14.5, "vertical": 1},
								mpc={"largeur": 14.5, "vertical": 1}, mention={"largeur": 24, "vertical": 1})),
		}),
	"Résultats académiques": dict(
		sujet="Examens et résultats", format="A4 paysage",
		variables=CLASSE + [("session", "Session"), ("stats.total", "Étudiants"), ("stats.admis", "Admis"),
							("stats.echecs", "Échecs"), ("stats.moyenne", "Moyenne de la classe"), ("stats.taux", "Taux de réussite")],
		tableaux={
			"resultats": ("Résultats par étudiant et par cours",
						  _cols(("rang", "Rang"), ("matricule", "Matricule"), ("etudiant", "Étudiant"), ("cours", "Cours"),
								("cc", "Moy. CC"), ("examen", "Examen"), ("finale", "Moy. finale"), ("statut", "Statut"))),
		}),
	"Résultat individuel": dict(
		sujet="Examens et résultats", format="A4 paysage",
		variables=[("etudiant.matricule", "Matricule"), ("etudiant.nom_complet", "Nom complet"), ("etudiant.filiere", "Filière"),
				   ("etudiant.niveau", "Niveau"), ("etudiant.cycle", "Cycle"), ("annee", "Année académique"),
				   ("semestre", "Semestre"), ("bilan.total_credits", "Total crédits"), ("bilan.credits_obtenus", "Crédits obtenus"),
				   ("bilan.mps", "MPS"), ("bilan.mpc", "MPC"), ("bilan.decision", "Décision")],
		tableaux={
			"ues": ("Notes par cours", _cols(("code", "Code"), ("intitule", "Cours / UE"), ("credits", "Crédits"),
											 ("cc", "Moy. CC"), ("examen", "Examen"), ("rattrapage", "Rattrapage"),
											 ("retenue", "Note retenue"), ("finale", "Moy. finale"), ("grade", "Grade"),
											 ("statut", "Statut"))),
		}),
	"Fiche de report": dict(
		sujet="Examens et résultats", format="A4 portrait",
		variables=[("annee", "Année académique"), ("semestre", "Semestre"), ("note_bas", "Note de bas de tableau"), ("titre", "Titre"), ("matiere", "Matière"), ("session.type", "Type d'examen"),
							("session.statut", "Statut de la session")],
		tableaux={"lignes": ("Étudiants (codes d'anonymat)", _cols(("N°", "N°"), ("Code anonymat", "Code anonymat"),
																   ("Matricule", "Matricule"), ("Nom", "Nom"),
																   ("Prénom", "Prénom"), ("Note /20", "Note /20")))}),
	"Feuille de saisie des notes": dict(
		sujet="Examens et résultats", format="A4 portrait",
		variables=[("annee", "Année académique"), ("semestre", "Semestre"), ("note_bas", "Note de bas de tableau"), ("titre", "Titre"), ("matiere", "Matière"), ("session.type", "Type d'examen")],
		tableaux={"lignes": ("Lignes à remplir (colonnes selon l'évaluation)", [])}),
	"Notes de contrôle continu": dict(
		sujet="Examens et résultats", format="A4 portrait",
		variables=[("annee", "Année académique"), ("semestre", "Semestre"), ("note_bas", "Note de bas de tableau"), ("titre", "Titre"), ("matiere", "Matière")],
		tableaux={"lignes": ("Notes de CC", [])}),
	"Fiche d'anonymat": dict(
		sujet="Examens et résultats", format="A4 portrait",
		variables=[("annee", "Année académique"), ("semestre", "Semestre"), ("note_bas", "Note de bas de tableau"), ("titre", "Titre"), ("matiere", "Matière"), ("session.type", "Type d'examen"),
							("mention_confidentiel", "Mention de confidentialité")],
		tableaux={"lignes": ("Correspondance des codes", [])}),
	"PV de classement du concours": dict(
		sujet="Concours", format="A4 paysage",
		variables=[("concours.titre", "Concours"), ("concours.annee", "Année académique"), ("calcule_le", "Calculé le")],
		tableaux={"classement": ("Classement (une section par filière)",
								 _cols(("rang", "Rang"), ("numero_table", "N° de table"), ("nom", "Nom et prénom"),
									   ("choix", "Choix"), ("moyenne", "Moyenne /20"), ("decision", "Proposition"),
									   ("observation", "Observation")))}),
	"PV de délibération du concours": dict(
		sujet="Concours", format="A4 paysage",
		variables=[("concours.titre", "Concours"), ("concours.annee", "Année académique"),
				   ("date_deliberation", "Date de délibération"), ("concours.president_jury", "Président du jury"),
				   ("membres_jury", "Membres du jury"), ("concours.observations_jury", "Observations du jury")],
		tableaux={"classement": ("Résultats (une section par filière)",
								 _cols(("rang", "Rang"), ("numero_table", "N° de table"), ("nom", "Nom et prénom"),
									   ("choix", "Choix"), ("moyenne", "Moyenne /20"), ("decision", "Décision du jury"),
									   ("observation", "Observation")))}),
	"Liste d'émargement du concours": dict(
		sujet="Concours", format="A4 portrait",
		variables=[("concours.titre", "Concours"), ("concours.annee", "Année académique"), ("epreuves_periode", "Dates des épreuves")],
		tableaux={"emargement": ("Candidats par centre (une colonne par épreuve)",
								 _cols(("num", "N°"), ("numero_table", "N° de table"), ("nom", "Nom et prénom")))}),
	"Reçu de paiement": dict(
		sujet="Finances", format="A5 paysage",
		variables=[("etudiant.nom_complet", "Étudiant"), ("etudiant.matricule", "Matricule"), ("paiement.numero", "N° du reçu"),
				   ("paiement.date", "Date du paiement"), ("paiement.montant", "Montant"), ("paiement.montant_lettres", "Montant en lettres"),
				   ("paiement.mode", "Mode"), ("paiement.reference", "Référence"), ("echeance.libelle", "Échéance"),
				   ("echeance.annee", "Année académique"), ("echeance.reste", "Reste à payer"), ("enregistre_par", "Enregistré par")],
		tableaux={}),
	"Planning hebdomadaire": dict(
		sujet="Planning", format="A4 paysage",
		variables=[("planning.titre", "Classe ou enseignant"), ("planning.semaine", "Semaine"), ("annee", "Année académique"),
				   ("planning.infos", "Filière, niveau, enseignant"), ("planning.type", "Type de planning (Examen…)"),
				   ("planning.coordonnateur", "Coordonnateur du niveau")],
		tableaux={"planning": ("Créneaux de la semaine (une colonne par jour)", _cols(("creneau", "Créneau")))}),
	"Fiche de candidature": dict(
		sujet="Scolarité", format="A4 portrait",
		variables=[("candidat.numero", "N° de dossier"), ("candidat.nom_complet", "Nom complet"), ("candidat.sexe", "Sexe"),
				   ("candidat.date_naissance", "Date de naissance"), ("candidat.lieu_naissance", "Lieu de naissance"),
				   ("candidat.telephone", "Téléphone"), ("candidat.email", "E-mail"), ("candidat.nationalite", "Nationalité"),
				   ("candidat.filiere", "Filière demandée"), ("candidat.niveau", "Niveau demandé"),
				   ("candidat.campagne", "Campagne"), ("candidat.statut", "Statut"), ("candidat.date_depot", "Date de dépôt")],
		tableaux={"informations": ("Toutes les informations du dossier", _cols(("rubrique", "Rubrique"), ("valeur", "Valeur")))}),
	"Fiche de réinscription": dict(
		sujet="Scolarité", format="A4 portrait",
		variables=[("etudiant.nom_complet", "Étudiant"), ("etudiant.matricule", "Matricule"), ("annee", "Année académique"),
				   ("reinscription.numero", "N° de réinscription"), ("reinscription.filiere", "Filière"),
				   ("reinscription.niveau", "Niveau"), ("reinscription.semestre", "Semestre"),
				   ("reinscription.decision", "Décision de l'année précédente")],
		tableaux={"cours": ("Matières inscrites", _cols(("intitule", "Matière"), ("semestre", "Semestre"),
														 ("credits", "Crédits"), ("source", "Origine")))}),
	"Fiche d'inscription": dict(
		sujet="Scolarité", format="A4 portrait",
		variables=[("etudiant.nom_complet", "Étudiant"), ("etudiant.matricule", "Matricule"), ("annee", "Année académique"),
				   ("inscription.numero", "N° d'inscription"), ("inscription.filiere", "Filière"), ("inscription.classe", "Classe"),
				   ("inscription.date_naissance", "Date de naissance"), ("inscription.lieu_naissance", "Lieu de naissance"),
				   ("inscription.telephone", "Téléphone"), ("inscription.email", "E-mail")],
		tableaux={"informations": ("Toutes les informations de l'inscription", _cols(("rubrique", "Rubrique"),
																					("valeur", "Valeur")))}),
	# ------------------------------------------------------------------ lot cahier des charges UdM
	"Cahier de texte": dict(
		sujet="Planning", format="A4 paysage",
		variables=CLASSE + [("matiere.intitule", "Matière"), ("matiere.code", "Code de la matière"),
							("enseignants", "Enseignant(s)"), ("periode", "Période"), ("stats.seances", "Séances"),
							("stats.remplies", "Séances renseignées"), ("stats.visees", "Séances visées")],
		tableaux={"seances": ("Séances du cours", _cols(
			("num", "N°"), ("date", "Date"), ("horaire", "Horaire"), ("type", "Type"), ("contenu", "Contenu de la séance"),
			("travaux", "Travaux donnés"), ("enseignant", "Enseignant"), ("visa", "Visa")))}),
	"Feuille de présence (cours)": dict(
		sujet="Scolarité", format="A4 portrait",
		variables=CLASSE + [("matiere.intitule", "Matière"), ("matiere.code", "Code de la matière"),
							("seance.date", "Date"), ("seance.horaire", "Horaire"), ("seance.type", "Type de séance"),
							("seance.salle", "Salle"), ("seance.enseignant", "Enseignant"), ("stats.inscrits", "Inscrits")],
		tableaux={"etudiants": ("Étudiants inscrits", _cols(("num", "N°"), ("matricule", "Matricule"),
															("nom", "Nom et prénoms"), ("signature", "Signature")))}),
	"Feuille de présence (CC)": dict(
		sujet="Examens et résultats", format="A4 portrait",
		variables=CLASSE + [("matiere.intitule", "Matière"), ("matiere.code", "Code de la matière"),
							("seance.date", "Date"), ("seance.horaire", "Horaire"), ("seance.type", "Type d'évaluation"),
							("seance.salle", "Salle"), ("seance.enseignant", "Enseignant"), ("stats.inscrits", "Inscrits")],
		tableaux={"etudiants": ("Étudiants inscrits", _cols(
			("num", "N°"), ("matricule", "Matricule"), ("nom", "Nom et prénoms"), ("place", "N° de place"),
			("signature_entree", "Signature (sujet)"), ("signature_sortie", "Signature (copie)")))}),
	"Répartition des groupes de surveillance": dict(
		sujet="Examens et résultats", format="A4 paysage",
		variables=[("plan.libelle", "Plan"), ("plan.faculte", "Faculté"), ("plan.periode", "Période"),
				   ("plan.rythme", "Rythme de rotation"), ("plan.statut", "Statut"), ("annee", "Année académique")],
		tableaux={
			"groupes": ("Composition des groupes", _cols(("groupe", "Groupe"), ("chef", "Chef de groupe"),
														 ("membres", "Surveillants"), ("effectif", "Effectif"))),
			"repartition": ("Répartition par date (rotation)", _cols(
				("num", "N°"), ("date", "Date"), ("jour", "Jour"), ("creneau", "Créneau"), ("horaire", "Horaire"),
				("groupe", "Groupe"), ("membres", "Surveillants"))),
		}),
	"État des surveillances": dict(
		sujet="Examens et résultats", format="A4 paysage",
		variables=[("faculte", "Faculté"), ("periode", "Période"), ("stats.total", "Surveillances"),
				   ("stats.sans_rapport", "Sans rapport")],
		tableaux={"surveillances": ("Surveillances de la période", _cols(
			("num", "N°"), ("date", "Date"), ("horaire", "Horaire"), ("type", "Type"), ("epreuve", "Épreuve"),
			("lieu", "Lieu"), ("surveillants", "Surveillants"), ("rapport", "Rapport de surveillance")))}),
	"Ticket de paiement": dict(
		sujet="Finances", format="A5 paysage",
		variables=[("payeur.nom", "Payeur"), ("payeur.numero", "Matricule / n° de dossier"), ("payeur.type", "Type de payeur"),
				   ("payeur.telephone", "Téléphone"), ("ticket.code", "Code du ticket"), ("ticket.numero", "N° du ticket"),
				   ("ticket.raison", "Raison du paiement"), ("ticket.libelle", "Précision"), ("ticket.montant", "Montant"),
				   ("ticket.montant_lettres", "Montant en lettres"), ("ticket.moyen", "Moyen de paiement"),
				   ("ticket.etablissement_financier", "Banque / microfinance"),
				   ("ticket.instructions", "Instructions du moyen de paiement"), ("ticket.date_emission", "Date d'émission"),
				   ("ticket.date_limite", "Valable jusqu'au"), ("ticket.statut", "Statut"), ("annee", "Année académique")],
		tableaux={}),
	"Décision de moratoire": dict(
		sujet="Finances", format="A4 portrait",
		variables=[("etudiant.nom_complet", "Étudiant"), ("etudiant.matricule", "Matricule"), ("etudiant.filiere", "Filière"),
				   ("etudiant.niveau", "Niveau"), ("annee", "Année académique"), ("moratoire.numero", "N° de la demande"),
				   ("moratoire.date_demande", "Date de la demande"), ("moratoire.montant", "Montant demandé"),
				   ("moratoire.montant_lettres", "Montant en lettres"), ("moratoire.date_souhaitee", "Échéance souhaitée"),
				   ("moratoire.motif", "Motif"), ("moratoire.decision", "Décision (ACCORDÉ / REFUSÉ)"),
				   ("moratoire.date_moratoire", "Échéance du moratoire"), ("moratoire.montant_accorde", "Montant accordé"),
				   ("moratoire.date_decision", "Date de la décision"), ("moratoire.observations", "Observations"),
				   ("moratoire.decide_par", "Décidé par"), ("moratoire.decide_par_titre", "Titre du signataire"), ("moratoire.code", "Code de vérification")],
		tableaux={"echeances": ("Échéances concernées", _cols(
			("libelle", "Échéance"), ("montant", "Montant"), ("reste", "Reste dû"), ("date_initiale", "Échéance initiale"),
			("nouvelle_date", "Nouvelle échéance")))}),
	"État de paiement des vacations": dict(
		sujet="Finances", format="A4 paysage",
		variables=[("lot.libelle", "Lot de paiement"), ("lot.numero", "N° du lot"), ("lot.faculte", "Faculté"),
				   ("lot.semestre", "Semestre"), ("lot.annee", "Année académique"), ("lot.debut", "Début"),
				   ("lot.fin", "Séances jusqu'au"), ("totaux.etats", "Nombre d'enseignants"),
				   ("totaux.heures", "Heures payées"), ("totaux.brut", "Total brut"), ("totaux.retenue", "Total des retenues"),
				   ("totaux.net", "Total net à payer"), ("totaux.net_lettres", "Total net en lettres"),
				   ("totaux.verse", "Total versé"), ("totaux.reste", "Total restant à payer")],
		tableaux={"etats": ("États de vacation du lot", _cols(
			("num", "N°"), ("enseignant", "Enseignant"), ("titre", "Grade"), ("heures", "Heures"), ("brut", "Brut"),
			("retenue", "Retenue"), ("acompte", "Acompte"), ("net", "Net à payer"), ("verse", "Versé"),
			("reste", "Reste"), ("emargement", "Émargement"),
			num={"largeur": 10}, enseignant={"largeur": 62}, emargement={"largeur": 34}))}),
	"PV du conseil de discipline": dict(
		sujet="Scolarité", format="A4 portrait",
		variables=[("conseil.objet", "Objet"), ("conseil.date", "Date"), ("conseil.heure", "Heure"), ("conseil.lieu", "Lieu"),
				   ("conseil.faculte", "Faculté"), ("conseil.president", "Président du conseil"),
				   ("conseil.membres", "Membres"), ("conseil.rapport", "Rapport du conseil"), ("annee", "Année académique")],
		tableaux={"cas": ("Étudiants et décisions", _cols(
			("num", "N°"), ("matricule", "Matricule"), ("nom", "Nom"), ("faits", "Faits reprochés"),
			("decision", "Décision"), ("observation", "Observation")))}),
	"Dossier disciplinaire": dict(
		sujet="Scolarité", format="A4 portrait",
		variables=[("etudiant.nom_complet", "Étudiant"), ("etudiant.matricule", "Matricule"), ("etudiant.filiere", "Filière"),
				   ("etudiant.niveau", "Niveau"), ("stats.absences", "Absences (total)"), ("stats.sanctions", "Sanctions actives"),
				   ("stats.recompenses", "Récompenses")],
		tableaux={
			"absences": ("Absences par année et par niveau", _cols(
				("annee", "Année"), ("niveau", "Niveau"), ("absents", "Absences"), ("retards", "Retards"),
				("excuses", "Excusées"), ("matieres", "Matières concernées"))),
			"mesures": ("Sanctions et récompenses", _cols(
				("date", "Date"), ("annee", "Année"), ("nature", "Nature"), ("mesure", "Mesure"), ("motif", "Motif"),
				("montant", "Montant"), ("statut", "Statut"))),
		}),
}


def est_document(type_acte):
	return type_acte in TYPES


def variables(type_acte):
	return COMMUNES + list((TYPES.get(type_acte) or {}).get("variables") or [])


def sources(type_acte):
	"""{source: {"libelle", "colonnes"}} pour l'éditeur (colonnes fixes ; d'autres s'ajoutent à l'impression)."""
	return {s: {"libelle": lib, "colonnes": cols} for s, (lib, cols) in ((TYPES.get(type_acte) or {}).get("tableaux") or {}).items()}


# ---------------------------------------------------------------------- #
#  Contexte commun et impression
# ---------------------------------------------------------------------- #
def contexte(modele, params=None, acte=None):
	"""Contexte d'un document de liste : celui fourni par l'écran (`params["contexte"]`), complété
	des variables communes ; à défaut (aperçu dans l'éditeur), des données d'exemple."""
	from udshed.utils.actes import date_longue
	from udshed.utils.etablissement import etablissement

	params = params or {}
	ctx = dict(params.get("contexte") or exemple(modele.type_acte))
	etab = etablissement()
	ctx.setdefault("etablissement", etab)
	numero = ctx.get("reference") or "{0}-{1}".format((modele.type_acte or "DOC")[:3].upper(), today().replace("-", ""))
	doc = frappe._dict({"numero": numero, "date": date_longue(today()), "lieu": (etab.adresse or "").split(",")[-1].strip(),
						"code": "", "lien_verification": frappe.utils.get_url(), "type": modele.type_acte})
	ctx.setdefault("document", doc)
	ctx.setdefault("acte", doc)
	ctx.setdefault("signataire", frappe._dict({"titre": modele.signataire_titre or "", "nom": modele.signataire_nom or ""}))
	ctx.setdefault("date_du_jour", date_longue(today()))
	ctx.setdefault("tableaux", {})
	return ctx


def modele_actif(type_acte):
	from udshed.utils.actes import modele_par_defaut

	nom = modele_par_defaut(type_acte)
	return frappe.get_doc("Modele Acte", nom) if nom else None


def imprimer(type_acte, ctx, nom_fichier, ancien=None):
	"""PDF du document à partir de son modèle (éditeur visuel). Sans modèle actif pour ce type,
	`ancien()` (rendu d'origine, HTML) est utilisé. Répond directement en téléchargement."""
	from weasyprint import HTML

	from udshed.utils import actes as moteur

	modele = modele_actif(type_acte)
	if modele:
		contenu = _vers_pdf(moteur.html(modele, None, None, signer=True, params={"contexte": ctx}))
	elif ancien:
		from udshed.utils.licence import avec_filigrane

		contenu = HTML(string=avec_filigrane(ancien()), base_url=frappe.utils.get_url()).write_pdf()
	else:
		frappe.throw(_("Aucun modèle actif pour « {0} » (Configuration › Modèles de documents).").format(type_acte))
	frappe.response["filename"] = nom_fichier
	frappe.response["filecontent"] = contenu
	frappe.response["type"] = "download"
	frappe.response["content_type"] = "application/pdf"
	return contenu


def pdf(type_acte, ctx):
	"""PDF (octets) d'un document de liste, ou None sans modèle actif."""
	from udshed.utils import actes as moteur

	modele = modele_actif(type_acte)
	return _vers_pdf(moteur.html(modele, None, None, signer=True, params={"contexte": ctx})) if modele else None


def _vers_pdf(html):
	"""HTML → PDF (point unique, remplaçable dans les tests pour lire le HTML produit)."""
	from udshed.utils.actes import pdf_depuis_html
	from udshed.utils.licence import avec_filigrane

	return pdf_depuis_html(avec_filigrane(html))


# ---------------------------------------------------------------------- #
#  Tableau de données
# ---------------------------------------------------------------------- #
def _texte(v):
	if v is None:
		return ""
	if isinstance(v, dict):  # valeur riche (export Word, recherche) : son texte
		if "cartes" in v:
			def details(c):
				d = c.get("details")
				return "\n".join(x for x in d if x) if isinstance(d, list) else d

			return "\n".join(" — ".join(x for x in [c.get("etiquette"), c.get("titre")] if x) + (f"\n{details(c)}" if details(c) else "")
							 for c in v["cartes"] or [])
		if "badge" in v:
			return _texte(v["badge"])
		if "lignes" in v:
			return "\n".join(_texte(x) for x in v["lignes"] if x not in (None, ""))
		return _texte(v.get("texte"))
	if isinstance(v, float):
		return f"{v:.2f}"
	return str(v)


def colonnes_effectives(table, el):
	"""Colonnes du tableau après les réglages de l'élément : ordre, intitulés, colonnes masquées.
	Les colonnes ajoutées à l'impression (une par UE, par matière, par épreuve…) gardent leur place."""
	colonnes = list(table.get("colonnes") or [])
	reglages = el.get("colonnes") or []
	if not reglages:
		return colonnes
	par_cle = {c["cle"]: c for c in colonnes}
	choisies, vues = [], set()
	for r in reglages:
		c = par_cle.get(r.get("cle"))
		if not c:
			continue
		vues.add(c["cle"])
		if r.get("masquer"):
			continue
		col = {**c, "titre": r.get("titre") or c["titre"]}
		# Réglages de mise en page de l'éditeur : largeur (mm) et en-tête vertical.
		if flt(r.get("largeur")):
			col["largeur"] = flt(r["largeur"])
		if r.get("vertical") is not None and r.get("vertical") != "":
			col["vertical"] = 1 if str(r["vertical"]) in ("1", "true", "True") else 0
		choisies.append(col)
	# Colonnes absentes des réglages (calculées à l'impression) : insérées à leur position d'origine.
	resultat = []
	for c in colonnes:
		if c["cle"] in vues:
			continue
		resultat.append(c)
	# Fusion : on reconstruit dans l'ordre réglé, en glissant les dynamiques après leur voisin d'origine.
	ordre = [c["cle"] for c in colonnes]
	final = list(choisies)
	for c in resultat:
		i = ordre.index(c["cle"])
		precedent = next((ordre[j] for j in range(i - 1, -1, -1) if any(f["cle"] == ordre[j] for f in final)), None)
		pos = next((k + 1 for k, f in enumerate(final) if f["cle"] == precedent), 0) if precedent else 0
		final.insert(pos, c)
	return final


def _carte_html(c):
	"""Carte d'une séance (planning) : étiquette colorée selon le type, titre, détails, avancement."""
	e = escape_html
	tete = f"<span class='event-kind'>{e(c.get('etiquette') or '')}</span>"
	if c.get("mode"):
		tete += f"<span class='event-mode'>{e(c['mode'])}</span>"
	html = f"<div class='event {e(c.get('classe') or '')}'><div class='event-head'>{tete}</div>"
	html += f"<div class='event-title'>{e(c.get('titre') or '')}</div>"
	if c.get("sous_titre"):
		html += f"<div class='event-meta type_cours'>{e(c['sous_titre'])}</div>"
	details = c.get("details")
	for ligne in (details if isinstance(details, list) else [details]):
		if ligne:
			html += f"<div class='event-meta'>{e(ligne)}</div>"
	prog = c.get("progression") or {}
	if prog.get("libelle"):
		html += avancement_html(prog)
	return html + "</div>"


def avancement_html(prog):
	"""Avancement d'une séance, sans barre : « 26 / 24 h » en pastille (verte à la séance de fin, rouge en
	dépassement) et, à droite, le badge « Séance de fin » ou « Dépassement +2h »."""
	import re

	e = escape_html
	etat = e(prog.get("etat") or "")
	libelle = str(prog.get("libelle") or "")
	m = re.match(r"^\s*([^/]+?)\s*(?:h\s*)?/\s*([^/]+?)\s*h?\s*$", libelle)
	if m:
		heures = (f"<b>{e(m.group(1))}</b><span class='av-sep'>/</span>"
				  f"{e(m.group(2))}<span class='av-unite'>h</span>")
	else:
		heures = e(libelle)
	badge = f"<span class='av-badge'>{e(prog['badge'])}</span>" if prog.get("badge") else ""
	return f"<div class='seance-avancement {etat}'>{badge}<span class='av-heures'>{heures}</span></div>"


def cellule_html(v):
	"""Contenu d'une cellule : texte, ou valeur riche fournie par l'écran :
	{"cartes": [...]} (séances), {"badge": texte, "classe": ...} (statut), {"lignes": [...]} (texte sur plusieurs lignes)."""
	if isinstance(v, dict):
		if "cartes" in v:
			return "".join(_carte_html(c) for c in v["cartes"] or [])
		if "badge" in v:
			return f"<span class='badge {escape_html(v.get('classe') or '')}'>{escape_html(_texte(v['badge']))}</span>"
		if "lignes" in v:
			return "".join(f"<div>{escape_html(_texte(x))}</div>" for x in v["lignes"] if x not in (None, ""))
		return escape_html(_texte(v.get("texte")))
	return escape_html(_texte(v))


def _vide(v):
	if isinstance(v, dict):
		return not (v.get("cartes") or v.get("badge") or v.get("lignes") or v.get("texte"))
	return v in (None, "")


def tableau_html(el, ctx):
	"""HTML d'un « Tableau de données » : légende, en-têtes (groupés si besoin), lignes de section,
	cellules riches (cartes, pastilles), texte des cases vides, classe CSS par colonne. Le style vient du
	champ « Style du document (CSS) » du modèle (classes : donnees, section, echec, event, badge, legend…)."""
	table = (ctx.get("tableaux") or {}).get(el.get("source")) or {}
	colonnes = colonnes_effectives(table, el)
	lignes = table.get("lignes") or []
	taille = flt(el.get("taille")) or 8
	if not colonnes:
		return f"<div style='font-size:{taille}pt;color:#667085'>{escape_html(_('Tableau sans colonne'))}</div>"
	legende = ""
	if table.get("legende") and el.get("afficher_legende", 1):
		legende = "<div class='legend'>" + "".join(
			f"<div class='box {escape_html(x.get('classe') or '')}'>{escape_html(x.get('libelle') or '')}</div>"
			for x in table["legende"]) + "</div>"
	texte_vide = el.get("texte_vide") if el.get("texte_vide") is not None else table.get("cellule_vide")

	def libelle(texte, vertical):
		# En-tête vertical (codes d'UE du PV récapitulatif…) : texte tourné de 90°, la case garde sa largeur.
		return f"<div class='vt-box'><span class='vt'>{escape_html(texte)}</span></div>" if vertical else escape_html(texte)

	def th(c, extra=""):
		classes = " ".join(x for x in [c.get("classe") or "", "vertical" if c.get("vertical") else ""] if x)
		classe = f" class='{escape_html(classes)}'" if classes else ""
		return f"<th{classe}{extra}>{libelle(c['titre'], c.get('vertical'))}</th>"

	if any(c.get("groupe") for c in colonnes):
		ligne1, ligne2, i = [], [], 0
		while i < len(colonnes):
			c = colonnes[i]
			if c.get("groupe"):
				j = i
				while j < len(colonnes) and colonnes[j].get("groupe") == c["groupe"]:
					ligne2.append(th(colonnes[j]))
					j += 1
				vertical = any(colonnes[k].get("groupe_vertical") for k in range(i, j))
				classe = " class='groupe vertical'" if vertical else " class='groupe'"
				ligne1.append(f"<th colspan='{j - i}'{classe}>{libelle(c['groupe'], vertical)}</th>")
				i = j
			else:
				ligne1.append(th(c, " rowspan='2'"))
				i += 1
		entete = f"<tr class='entete-1'>{''.join(ligne1)}</tr><tr class='entete-2'>{''.join(ligne2)}</tr>"
	else:
		entete = "<tr class='entete-1'>" + "".join(th(c) for c in colonnes) + "</tr>"
	# Ligne de titre dans le tableau (ex. « Évaluations effectuées : »), réglable dans l'éditeur.
	titre_tableau = el.get("titre_tableau") if el.get("titre_tableau") is not None else table.get("titre")
	if titre_tableau:
		entete = f"<tr class='titre-tableau'><th colspan='{len(colonnes)}'>{escape_html(titre_tableau)}</th></tr>" + entete
	# Largeurs (mm) : colonnes réglées dans l'éditeur ou fixées par le document ; les autres se partagent le reste.
	colgroup = ""
	if any(flt(c.get("largeur")) for c in colonnes):
		colgroup = "<colgroup>" + "".join(
			f"<col style='width:{flt(c['largeur']):g}mm'>" if flt(c.get("largeur")) else "<col>" for c in colonnes) + "</colgroup>"
	corps = []
	for lg in lignes:
		if lg.get("_section"):
			corps.append(f"<tr class='section'><td colspan='{len(colonnes)}'>{escape_html(lg.get('_section'))}</td></tr>")
			continue
		marques = lg.get("_marques") or {}
		cellules = []
		for c in colonnes:
			v = lg.get(c["cle"])
			classes = [c.get("classe") or "", c.get("align") or ("n" if isinstance(v, (int, float)) else "")]
			if marques.get(c["cle"]):
				classes.append(marques[c["cle"]])
			if _vide(v) and texte_vide and not c.get("sans_vide"):
				classes.append("empty-cell")
				contenu = f"<div class='empty'>{escape_html(texte_vide)}</div>"
			else:
				contenu = cellule_html(v)
			cellules.append(f"<td class='{' '.join(x for x in classes if x)}'>{contenu}</td>")
		classes_ligne = " ".join(x for x in ["gras" if lg.get("_gras") else "", lg.get("_classe") or ""] if x)
		classe = f" class='{escape_html(classes_ligne)}'" if classes_ligne else ""
		corps.append(f"<tr{classe}>{''.join(cellules)}</tr>")
	if not corps:
		corps.append(f"<tr><td colspan='{len(colonnes)}'>{escape_html(table.get('vide') or _('Aucune ligne.'))}</td></tr>")
	hauteur = flt(el.get("hauteur_ligne"))
	style_ligne = f"<style>table.donnees td {{ height: {hauteur}mm; }}</style>" if hauteur else ""
	classes = " ".join(x for x in ["donnees", "largeurs" if colgroup else "", table.get("classe") or "",
								   el.get("classe_css") or ""] if x)
	return (f"{style_ligne}{legende}<table class='{escape_html(classes)}' "
			f"style='font-size:{taille}pt'>{colgroup}<thead>{entete}</thead><tbody>{''.join(corps)}</tbody></table>")


# ---------------------------------------------------------------------- #
#  Données d'exemple (aperçu dans l'éditeur)
# ---------------------------------------------------------------------- #
def exemple(type_acte):
	etudiants = [("26A0001", "MBARGA Claire"), ("26A0002", "NGONO Paul"), ("26A0003", "ETOA Brice"), ("26A0004", "FOTSO Aline")]
	classe = frappe._dict(filiere="Informatique", code_filiere="INF", niveau="Licence 1", code="INF1",
						  faculte="Faculté des Sciences")
	base = {"classe": classe, "annee": "2026-2027", "semestre": "Semestre 1", "tableaux": {}}
	t = base["tableaux"]
	if type_acte == "Procès-verbal de matière":
		base.update(matiere=frappe._dict(intitule="Algorithmique", code="INF111"),
					stats=frappe._dict(inscrits=4, admis=3, echecs=1, taux="75,00 %"))
		t["notes"] = {"colonnes": TYPES[type_acte]["tableaux"]["notes"][1],
					  "lignes": [{"num": i + 1, "matricule": m, "nom": n, "cc": 12.5, "cctp": "", "examtp": "", "exam": 11,
								  "moy": 58.5, "grade": "C", "points": 2.0} for i, (m, n) in enumerate(etudiants)]}
		t["evaluations"] = {"colonnes": TYPES[type_acte]["tableaux"]["evaluations"][1],
							"lignes": [{"type": "CC", "code": "", "matiere": "INF111", "date": "15-11-2026"},
									   {"type": "EXAM", "code": "", "matiere": "INF111", "date": "20-01-2027"}]}
		t["statistiques"] = {"colonnes": TYPES[type_acte]["tableaux"]["statistiques"][1],
							 "lignes": [{"inscrits": 4, "admis": 3, "echecs": 1, "taux": "75,00 %"}]}
	elif type_acte == "Procès-verbal d'UE":
		base.update(ue=frappe._dict(code="UE11", intitule="Programmation", credits=6),
					stats=frappe._dict(inscrits=4, admis=3, echecs=1, en_attente=0, taux="75 %", seuil="50 %"))
		matieres = [{"teaching_unit": "m1", "code": "INF111", "credits": 3}, {"teaching_unit": "m2", "code": "INF112", "credits": 3}]
		t["notes"] = pv_ue_tableau(matieres, [
			{"matricule": m, "nom": n, "note_ue_pct": 58.75 if i != 3 else 42.5, "grade": "C+" if i != 3 else "D",
			 "point": 2.3 if i != 3 else 1.0,
			 "notes": {"m1": {"note_pct": 55.0, "valide": 1}, "m2": {"note_pct": 62.5 if i != 3 else 30.0, "valide": i != 3,
																	"est_rattrapage": i == 3}}}
			for i, (m, n) in enumerate(etudiants)])
		t["matieres"] = {"colonnes": TYPES[type_acte]["tableaux"]["matieres"][1],
						 "lignes": [{"code": "INF111", "intitule": "Algorithmique", "credits": 3, "poids": "50,0 %"},
									{"code": "INF112", "intitule": "Langage C", "credits": 3, "poids": "50,0 %"}]}
		t["statistiques"] = {"colonnes": TYPES[type_acte]["tableaux"]["statistiques"][1],
							 "lignes": [{"inscrits": 4, "admis": 3, "echecs": 1, "en_attente": 0, "taux": "75,00 %"}]}
	elif type_acte == "Procès-verbal récapitulatif":
		base.update(stats=frappe._dict(total=4, admis=3, ajournes=1, taux="75 %"))
		ues = [{"code": f"INF11{i}", "credits": 6 if i < 3 else 4, "name": f"u{i}"} for i in range(1, 7)]
		t["etudiants"] = pv_recap_tableau(ues, [
			frappe._dict(matricule=m, nom=n.split()[0], prenom=n.split()[1], sem_ant_mpc=None, sem_ant_tcc=None,
						 resultats={u["name"]: {"grade": "D" if (k + j) % 4 == 0 else "B", "valide": (k + j) % 4 != 0}
									for j, u in enumerate(ues)},
						 total_credits=30, credits_obtenus=24, cycle_tci=30, cycle_tcc=24, cycle_pct=80,
						 mps=2.4, mpc=2.4, mention_short="AB") for k, (m, n) in enumerate(etudiants)], semestre="Semestre 1")
	elif type_acte == "Résultats académiques":
		base.update(session="Session normale", stats=frappe._dict(total=4, admis=3, echecs=1, moyenne="11,25", taux="75"))
		t["resultats"] = {"colonnes": TYPES[type_acte]["tableaux"]["resultats"][1],
						  "lignes": [{"rang": i + 1, "matricule": m, "etudiant": n, "cours": "INF111 — Algorithmique",
									  "cc": 12.0, "examen": 11.0, "finale": 11.4,
									  "statut": badge_statut("Validé" if i < 3 else "Non Validé")} for i, (m, n) in enumerate(etudiants)]}
	elif type_acte == "Résultat individuel":
		base.update(etudiant=frappe._dict(matricule="26A0001", nom_complet="MBARGA Claire", filiere="Informatique",
										  niveau="Licence 1", cycle="Licence"),
					bilan=frappe._dict(total_credits=30, credits_obtenus=24, mps="62,50 %", mpc="", decision="Admis"))
		t["ues"] = {"colonnes": TYPES[type_acte]["tableaux"]["ues"][1],
					"lignes": [{"code": "INF111", "intitule": "Algorithmique", "credits": 3, "cc": 12.0, "examen": 11.0,
								"rattrapage": "—", "retenue": 11.0, "finale": 11.4, "grade": "C", "statut": badge_statut("Validé")}]}
	elif type_acte in ("Fiche de report", "Feuille de saisie des notes", "Notes de contrôle continu", "Fiche d'anonymat"):
		base.update(titre=type_acte, matiere="INF111 — Algorithmique", mention_confidentiel="CONFIDENTIEL",
					session=frappe._dict(type="Examen de session normal", statut="Brouillon"))
		cols = TYPES[type_acte]["tableaux"]["lignes"][1] or _cols(("N°", "N°"), ("Code anonymat", "Code anonymat"),
																	 ("Note /20", "Note /20"))
		t["lignes"] = {"colonnes": cols, "lignes": [{"N°": i + 1, "Code anonymat": f"AN000{i + 1}", "Matricule": m,
														 "Nom": n.split()[0], "Prénom": n.split()[-1], "Note /20": ""}
														for i, (m, n) in enumerate(etudiants)]}
	elif type_acte in ("PV de classement du concours", "PV de délibération du concours"):
		base.update(concours=frappe._dict(titre="Concours d'entrée 2026", annee="2026-2027", president_jury="Pr Ndzana",
										  observations_jury=""), calcule_le="20/07/2026", date_deliberation="22/07/2026",
					membres_jury="Dr Fotso, Dr Etoa")
		cols = TYPES[type_acte]["tableaux"]["classement"][1]
		t["classement"] = {"colonnes": cols[:4] + [{"cle": "e1", "titre": "Mathématiques (coef. 2)", "groupe": "Épreuves"}] + cols[4:],
						   "lignes": [{"_section": "Informatique — Licence 1 · 2 places"}] + [
							   {"rang": i + 1, "numero_table": f"T{i + 1:03d}", "nom": n, "choix": 1, "e1": 14.0,
								"moyenne": 14.0 - i, "decision": "Admis" if i < 2 else "Liste d'attente", "observation": ""}
							   for i, (_m, n) in enumerate(etudiants)]}
	elif type_acte == "Liste d'émargement du concours":
		base.update(concours=frappe._dict(titre="Concours d'entrée 2026", annee="2026-2027"), epreuves_periode="du 15/07/2026 au 16/07/2026")
		cols = TYPES[type_acte]["tableaux"]["emargement"][1]
		t["emargement"] = {"colonnes": cols + [{"cle": "e1", "titre": "Mathématiques", "groupe": "Signatures"},
											   {"cle": "e2", "titre": "Culture générale", "groupe": "Signatures"}],
						   "lignes": [{"_section": "Centre : Dschang — 4 candidat(s)"}] + [
							   {"num": i + 1, "numero_table": f"T{i + 1:03d}", "nom": n, "e1": "", "e2": ""}
							   for i, (_m, n) in enumerate(etudiants)]}
	elif type_acte == "Reçu de paiement":
		base.update(etudiant=frappe._dict(nom_complet="MBARGA Claire", matricule="26A0001"),
					paiement=frappe._dict(numero="PAI-2026-00001", date="10 novembre 2026", montant="50 000 FCFA",
										  montant_lettres="cinquante mille francs CFA", mode="Mobile Money", reference="MM123456"),
					echeance=frappe._dict(libelle="Première tranche", annee="2026-2027", reste="25 000 FCFA"),
					enregistre_par="Service financier")
	elif type_acte == "Planning hebdomadaire":
		base.update(planning=frappe._dict(titre="Informatique — Licence 1", semaine="du 16 au 21 novembre 2026",
										  type="", annee="2026-2027", infos="Filière : Informatique · Niveau : Licence 1",
										  coordonnateur="Dr Fotso"))

		def s(type_, css, titre, salle, prof, prog=None):
			return {"type": type_, "css": css, "subject": titre, "mode": "En présentiel", "batiment": "Bloc A" if salle else "",
					"salle": salle, "teachers": [prof] if prof else [], "progress_label": prog, "progress_pct": 60 if prog else 0}
		creneaux = [{"name": "p1", "libelle": "Matin", "debut": "08:00", "fin": "12:00"},
					{"name": "p2", "libelle": "Soir", "debut": "13:00", "fin": "16:00"}]
		grille = {0: {"p1": [s("Cours Magistral (CM)", "cm", "Algorithmique", "A1", "Dr Fotso", "12h / 20h")]},
				  1: {"p2": [s("Travaux Dirigés (TD)", "td", "Analyse", "B2", "Dr Etoa")]},
				  2: {"p1": [s("Travaux Pratique (TP)", "tp", "Langage C", "Labo 1", "Dr Ngono")]},
				  3: {"p1": [s("Controlle Continue (CC)", "cc", "Algorithmique", "A1", "Dr Fotso")]},
				  4: {"p2": [s("Travail Personnel (TPE)", "tpe", "Projet tutoré", "", "")]}}
		t["planning"] = planning_tableau(creneaux, grille, "GMT +1")
	elif type_acte == "Fiche de candidature":
		base.update(candidat=frappe._dict(numero="CAND-2026-0001", nom_complet="MBARGA Claire", sexe="Féminin",
										  date_naissance="12 avril 2008", lieu_naissance="Yaoundé", telephone="+237 6 99 00 00 01",
										  email="claire@example.com", nationalite="Cameroun", filiere="Informatique",
										  niveau="Licence 1", campagne="Admission 2026", statut="Dossier déposé",
										  date_depot="2 juillet 2026"))
		t["informations"] = {"colonnes": TYPES[type_acte]["tableaux"]["informations"][1],
							 "lignes": [{"_section": "Études antérieures"}, {"rubrique": "Diplôme", "valeur": "Baccalauréat C"}]}
	elif type_acte == "Fiche de réinscription":
		base.update(etudiant=frappe._dict(nom_complet="MBARGA Claire", matricule="26A0001"),
					reinscription=frappe._dict(numero="RER-0001", filiere="Informatique", niveau="Licence 2",
											   semestre="Les deux", decision="Admis"))
		t["cours"] = {"colonnes": TYPES[type_acte]["tableaux"]["cours"][1],
					  "lignes": [{"intitule": "Bases de données", "semestre": "Semestre 1", "credits": 4, "source": "Niveau"},
								 {"intitule": "Algorithmique", "semestre": "Semestre 1", "credits": 3, "source": "Dette"}]}
	elif type_acte == "Fiche d'inscription":
		base.update(etudiant=frappe._dict(nom_complet="MBARGA Claire", matricule="26A0001"),
					inscription=frappe._dict(numero="INS-0001", filiere="Informatique", classe="Licence 1",
											 date_naissance="12 avril 2008", lieu_naissance="Yaoundé",
											 telephone="+237 6 99 00 00 01", email="claire@example.com"))
		t["informations"] = {"colonnes": TYPES[type_acte]["tableaux"]["informations"][1],
							 "lignes": [{"_section": "Parents"}, {"rubrique": "Père", "valeur": "M. Mbarga"}]}
	else:
		_exemple_udm(type_acte, base, etudiants)
	return base


def _exemple_udm(type_acte, base, etudiants):
	"""Données d'exemple des documents du lot « cahier des charges UdM » (aperçu dans l'éditeur)."""
	t = base["tableaux"]
	cols = lambda source: TYPES[type_acte]["tableaux"][source][1]  # noqa: E731
	matiere = frappe._dict(intitule="Algorithmique", code="INF111")
	seance = frappe._dict(date="16 novembre 2026", horaire="Matin 08:00 - 12:00", type="Cours Magistral (CM)",
						  salle="Bloc A — A1", enseignant="Dr Fotso")
	if type_acte == "Cahier de texte":
		base.update(matiere=matiere, enseignants="Dr Fotso", periode="du 2 au 27 novembre 2026",
					stats=frappe._dict(seances=3, remplies=2, visees=1))
		t["seances"] = {"colonnes": cols("seances"), "lignes": [
			{"num": 1, "date": "02/11/2026", "horaire": "08:00 - 12:00", "type": "CM", "contenu": "Introduction : notion d'algorithme, pseudo-code.",
			 "travaux": "Exercices 1 à 5", "enseignant": "Dr Fotso", "visa": "Visé"},
			{"num": 2, "date": "09/11/2026", "horaire": "08:00 - 12:00", "type": "CM", "contenu": "Structures conditionnelles et boucles.",
			 "travaux": "TP 1", "enseignant": "Dr Fotso", "visa": ""},
			{"num": 3, "date": "16/11/2026", "horaire": "08:00 - 12:00", "type": "TD", "contenu": "", "travaux": "", "enseignant": "Dr Fotso",
			 "visa": ""}]}
	elif type_acte in ("Feuille de présence (cours)", "Feuille de présence (CC)"):
		if type_acte.endswith("(CC)"):
			seance.type = "Contrôle continu"
		base.update(matiere=matiere, seance=seance, stats=frappe._dict(inscrits=len(etudiants)))
		t["etudiants"] = {"colonnes": cols("etudiants"),
						  "lignes": [{"num": i + 1, "matricule": m, "nom": n} for i, (m, n) in enumerate(etudiants)]}
	elif type_acte == "Répartition des groupes de surveillance":
		base.update(plan=frappe._dict(libelle="Examens du semestre 1", faculte="Faculté des Sciences",
									  periode="du 11 au 16 janvier 2027", rythme="Créneau (demi-journée)", statut="Publié"))
		t["groupes"] = {"colonnes": cols("groupes"), "lignes": [
			{"groupe": "Groupe A", "chef": "Dr Fotso", "membres": "Dr Ngono, Dr Etoa", "effectif": 3},
			{"groupe": "Groupe B", "chef": "Pr Abena", "membres": "Dr Mvondo, Dr Atangana", "effectif": 3}]}
		t["repartition"] = {"colonnes": cols("repartition"), "lignes": [
			{"num": i + 1, "date": f"{11 + i // 2}/01/2027", "jour": ["Lundi", "Mardi", "Mercredi"][i // 2],
			 "creneau": "Matin" if i % 2 == 0 else "Après-midi", "horaire": "08:00 - 12:00" if i % 2 == 0 else "13:00 - 17:00",
			 "groupe": "Groupe A" if i % 2 == 0 else "Groupe B",
			 "membres": "Dr Fotso, Dr Ngono, Dr Etoa" if i % 2 == 0 else "Pr Abena, Dr Mvondo, Dr Atangana"}
			for i in range(6)]}
	elif type_acte == "État des surveillances":
		base.update(faculte="Faculté des Sciences", periode="du 11 au 16 janvier 2027",
					stats=frappe._dict(total=2, sans_rapport=1))
		t["surveillances"] = {"colonnes": cols("surveillances"), "lignes": [
			{"num": 1, "date": "11/01/2027", "horaire": "08:00 - 10:00", "type": "Examen", "epreuve": "Algorithmique",
			 "lieu": "Bloc A — Amphi 1", "surveillants": "Dr Fotso (chef), Dr Ngono",
			 "rapport": "Présents : 42. Copies : 42. Aucun incident."},
			{"num": 2, "date": "11/01/2027", "horaire": "13:00 - 15:00", "type": "Contrôle continu", "epreuve": "Analyse",
			 "lieu": "Bloc B — B2", "surveillants": "Pr Abena (chef), Dr Mvondo", "rapport": "Rapport non rédigé"}]}
	elif type_acte == "État de paiement des vacations":
		base.update(lot=frappe._dict(numero="LOT-2026-2027-0001", libelle="Semestre 1 2026-2027 — Faculté des Sciences",
									 faculte="Faculté des Sciences", semestre="Semestre 1", annee="2026-2027",
									 debut="1 septembre 2026", fin="28 février 2027"),
					totaux=frappe._dict(etats=2, heures="56", brut="364 000 FCFA", retenue="18 200 FCFA",
										net="345 800 FCFA", net_lettres="trois cent quarante-cinq mille huit cents francs CFA",
										verse="0 FCFA", reste="345 800 FCFA"))
		t["etats"] = {"colonnes": TYPES[type_acte]["tableaux"]["etats"][1], "lignes": [
			{"num": 1, "enseignant": "Dr EXEMPLE Alain", "titre": "Docteur", "heures": "32", "brut": "208 000 FCFA",
			 "retenue": "10 400 FCFA", "acompte": "0 FCFA", "net": "197 600 FCFA", "verse": "0 FCFA",
			 "reste": "197 600 FCFA", "emargement": ""},
			{"num": 2, "enseignant": "M. MODELE Bruno", "titre": "Assistant", "heures": "24", "brut": "156 000 FCFA",
			 "retenue": "7 800 FCFA", "acompte": "0 FCFA", "net": "148 200 FCFA", "verse": "0 FCFA",
			 "reste": "148 200 FCFA", "emargement": ""}]}
	elif type_acte == "Ticket de paiement":
		base.update(payeur=frappe._dict(nom="MBARGA Claire", numero="26A0001", type="Étudiant", telephone="+237 6 99 00 00 01"),
					ticket=frappe._dict(code="7F3K9QX2", numero="TKT-2026-00001", raison="Frais de scolarité",
										libelle="Deuxième tranche", montant="150 000 FCFA",
										montant_lettres="cent cinquante mille francs CFA", moyen="Orange Money",
										etablissement_financier="", instructions="Payez au numéro marchand 123456 en indiquant le code du ticket.",
										date_emission="16 novembre 2026", date_limite="23 novembre 2026", statut="Émis"))
	elif type_acte == "Décision de moratoire":
		base.update(etudiant=frappe._dict(nom_complet="MBARGA Claire", matricule="26A0001", filiere="Informatique",
										  niveau="Licence 1"),
					moratoire=frappe._dict(numero="MOR-2026-00001", date_demande="2 novembre 2026", montant="150 000 FCFA",
										   montant_lettres="cent cinquante mille francs CFA", date_souhaitee="15 janvier 2027",
										   motif="Retard du versement de la bourse.", decision="ACCORDÉ",
										   date_moratoire="15 janvier 2027", montant_accorde="150 000 FCFA",
										   date_decision="5 novembre 2026", observations="Moratoire accordé à titre exceptionnel.",
										   decide_par="Pr ABENA Jean", decide_par_titre="Le Vice-Recteur",
										   code="A1B2C3D4E5"))
		t["echeances"] = {"colonnes": cols("echeances"), "lignes": [
			{"libelle": "Deuxième tranche", "montant": "150 000 FCFA", "reste": "150 000 FCFA", "date_initiale": "30/11/2026",
			 "nouvelle_date": "15/01/2027"}]}
	elif type_acte == "PV du conseil de discipline":
		base.update(conseil=frappe._dict(objet="Fraude à l'examen d'algorithmique", date="20 janvier 2027", heure="10:00",
										 lieu="Salle du conseil", faculte="Faculté des Sciences", president="Le Doyen",
										 membres="Pr Abena (vice-doyen), Dr Fotso (coordonnateur), M. Ndzi (délégué)",
										 rapport="Le conseil a entendu les étudiants et l'enseignant surveillant."))
		t["cas"] = {"colonnes": cols("cas"), "lignes": [
			{"num": 1, "matricule": "26A0002", "nom": "NGONO Paul", "faits": "Usage d'un téléphone pendant l'épreuve.",
			 "decision": "Blâme", "observation": "Note de l'épreuve annulée."},
			{"num": 2, "matricule": "26A0003", "nom": "ETOA Brice", "faits": "Échange de copies.",
			 "decision": "Exclusion temporaire (7 jours)", "observation": ""}]}
	elif type_acte == "Dossier disciplinaire":
		base.update(etudiant=frappe._dict(nom_complet="NGONO Paul", matricule="26A0002", filiere="Informatique",
										  niveau="Licence 1"),
					stats=frappe._dict(absences=7, sanctions=1, recompenses=1))
		t["absences"] = {"colonnes": cols("absences"), "lignes": [
			{"annee": "2026-2027", "niveau": "Licence 1", "absents": 7, "retards": 2, "excuses": 1,
			 "matieres": "Algorithmique (4), Analyse (3)"}]}
		t["mesures"] = {"colonnes": cols("mesures"), "lignes": [
			{"date": "20/01/2027", "annee": "2026-2027", "nature": "Sanction", "mesure": "Blâme",
			 "motif": "Usage d'un téléphone pendant l'épreuve.", "montant": "", "statut": "Active"},
			{"date": "30/06/2027", "annee": "2026-2027", "nature": "Récompense", "mesure": "Prime d'assiduité",
			 "motif": "Aucune absence au second semestre.", "montant": "25 000 FCFA", "statut": "Active"}]}


# ---------------------------------------------------------------------- #
#  Constructeurs de tableaux partagés
# ---------------------------------------------------------------------- #
def fmt(v, decimales=2):
	if v is None or v == "":
		return ""
	try:
		return f"{float(v):.{decimales}f}"
	except (TypeError, ValueError):
		return str(v)


def pv_recap_tableau(ues, etudiants, semestre=None):
	"""Tableau du PV récapitulatif, structure du PV d'origine : plusieurs UE par étudiant, chaque UE en
	colonne (code vertical en en-tête, crédits dessous), groupes verticaux « SEM N-1 », « Semestre n » et
	« Cycle », puis MPS, MPC et mention ; une UE non validée est marquée (classe « echec »)."""
	base = {c["cle"]: c for c in TYPES["Procès-verbal récapitulatif"]["tableaux"]["etudiants"][1]}
	numero = (str(semestre or "").split() or [""])[-1]
	libelle_semestre = f"Semestre {numero}".strip() if numero else "Semestre"

	def col(cle, groupe=None):
		c = dict(base[cle])
		if groupe:
			c.update(groupe=groupe, groupe_vertical=1)
		if cle in ("tci", "tcc", "mps", "mpc"):  # en gras sur le PV d'origine
			c["classe"] = " ".join(x for x in [c.get("classe"), "gras"] if x)
		if cle == "cycle_pct":
			c["classe"] = "pct"
		return c

	colonnes = [col("num"), col("matricule"), col("nom"), col("sem_ant_mpc", "SEM N-1"), col("sem_ant_tcc", "SEM N-1")]
	colonnes += [{"cle": f"ue:{u['name']}", "titre": f"{flt(u['credits']):g}", "groupe": u["code"], "groupe_vertical": 1,
				  "classe": "ue"} for u in ues]
	colonnes += [col("tci", libelle_semestre), col("tcc", libelle_semestre), col("cycle_tci", "Cycle"),
				 col("cycle_tcc", "Cycle"), col("cycle_pct", "Cycle"), col("mps"), col("mpc"), col("mention")]
	lignes = []
	for i, et in enumerate(etudiants, start=1):
		lg = {"num": i, "matricule": et.get("matricule"), "nom": " ".join(x for x in [(et.get("nom") or "").upper(), et.get("prenom")] if x),
			  "sem_ant_mpc": fmt(et.get("sem_ant_mpc")), "sem_ant_tcc": et.get("sem_ant_tcc") if et.get("sem_ant_tcc") is not None else "",
			  "tci": et.get("total_credits"), "tcc": et.get("credits_obtenus"), "cycle_tci": et.get("cycle_tci"),
			  "cycle_tcc": et.get("cycle_tcc"), "cycle_pct": f"{flt(et.get('cycle_pct')):.0f}%", "mps": fmt(et.get("mps")),
			  "mpc": fmt(et.get("mpc")), "mention": et.get("mention_short") or "", "_marques": {}}
		for u in ues:
			r = (et.get("resultats") or {}).get(u["name"]) or {}
			lg[f"ue:{u['name']}"] = r.get("grade") or ""
			if r.get("grade") and not r.get("valide"):
				lg["_marques"][f"ue:{u['name']}"] = "echec"
		lignes.append(lg)
	return {"colonnes": colonnes, "lignes": lignes, "vide": "Aucun étudiant inscrit pour cette classe.", "classe": "pv-recap"}


def pv_ue_tableau(matieres, etudiants):
	"""Tableau du PV d'UE, structure du PV d'origine : une colonne par matière de l'UE (code en en-tête,
	crédits dessous « 3 Cr »), puis note de l'UE, grade et points. Note non validée : classe « echec » ;
	note de rattrapage : « R »."""
	base = TYPES["Procès-verbal d'UE"]["tableaux"]["notes"][1]
	colonnes = base[:3] + [{"cle": "m:" + m["teaching_unit"], "groupe": m.get("code") or m["teaching_unit"],
							"titre": "{0:g} Cr".format(flt(m.get("credits"))), "classe": "matiere"} for m in matieres] + base[3:]
	lignes = []
	for i, et in enumerate(etudiants, start=1):
		lg = {"num": i, "matricule": et.get("matricule"),
			  "nom": "{0} {1}".format((et.get("nom") or "").upper(), et.get("prenom") or "").strip(),
			  "note_ue": fmt(et.get("note_ue_pct")), "grade": et.get("grade") or "", "points": fmt(et.get("point")),
			  "_marques": {}}
		for m in matieres:
			n = (et.get("notes") or {}).get(m["teaching_unit"]) or {}
			if n.get("note_pct") is None:
				continue
			cle = "m:" + m["teaching_unit"]
			lg[cle] = fmt(n["note_pct"]) + (" R" if n.get("est_rattrapage") else "")
			marques = [x for x in ("echec" if not n.get("valide") else "", "rattrapage" if n.get("est_rattrapage") else "") if x]
			if marques:
				lg["_marques"][cle] = " ".join(marques)
		lignes.append(lg)
	return {"colonnes": colonnes, "lignes": lignes, "vide": "Aucun étudiant inscrit dans cette UE.", "classe": "pv-ue"}


LEGENDE_PLANNING = [{"classe": "cm", "libelle": "CM"}, {"classe": "tp", "libelle": "TP"}, {"classe": "td", "libelle": "TD"},
					{"classe": "cc", "libelle": "CC"}, {"classe": "exam", "libelle": "Examen"},
					{"classe": "tpe", "libelle": "TPE"}, {"classe": "stage", "libelle": "Stage"},
					{"classe": "evenement", "libelle": "Événement"}]


def carte_seance(item, vue_enseignant=False):
	"""Carte d'une séance du planning (même contenu que le planning d'origine). Bâtiment et salle chacun sur
	sa ligne, et seulement s'ils sont renseignés."""
	mode = item.get("mode")
	details = [x for x in (item.get("horaire"), item.get("lieu"), item.get("intervenants")) if x]  # événement
	if mode == "En ligne":
		details.append("En ligne")
	else:
		if item.get("batiment"):
			details.append("Bâtiment : {0}".format(item["batiment"]))
		if item.get("salle"):
			details.append("Salle : {0}".format(item["salle"]))
	if vue_enseignant:
		classes = item.get("classes") or []
		suite = ", ".join(classes) if classes else " ".join(x for x in [item.get("filiere"), item.get("niveau_label")] if x)
	else:
		suite = " · ".join(item.get("teachers") or [])
	if suite:
		details.append(suite)
	if item.get("materiels"):
		details.append("Matériel : {0}".format(item["materiels"]))
	carte = {"classe": item.get("css") or "cm", "etiquette": item.get("type") or "",
			 "mode": mode if mode and mode != "En présentiel" else "", "titre": item.get("subject") or "",
			 "sous_titre": item.get("course_label") if item.get("course_label") and item.get("course_label") != item.get("subject") else "",
			 "details": details}
	if item.get("progress_label"):
		depasse = item.get("progress_state") == "depassement"
		carte["progression"] = {
			"pct": item.get("progress_pct") or 0, "libelle": item.get("progress_label"),
			"etat": "over" if depasse else ("done" if item.get("progress_is_last") else ""),
			"badge": ("Dépassement +{0}h".format(item.get("progress_extra_label")) if depasse
					  else ("Séance de fin" if item.get("progress_is_last") else "")),
		}
	return carte


def legende_evenement(types):
	"""Légende de la couleur des événements : le type affiché s'il est seul (« Conférence »), sinon « Événement »."""
	return _(types[0]) if len(types or []) == 1 else _("Événement")


def planning_tableau(creneaux, grille, fuseau="", vue_enseignant=False, types_evenement=None):
	"""Tableau du planning : une ligne par créneau ({name, libelle, debut, fin}), une colonne par jour ;
	`grille` : {jour (0 = lundi): {nom du créneau: [séances]}}. Cases vides : « Pas de cours » (modifiable),
	hachurées comme le calendrier ; une case qui ne contient que du TPE est hachurée de sa couleur (classe tpe-cell)."""
	from udshed.utils.jours_planning import libelles

	jours = libelles()
	lignes = []
	for cr in creneaux:
		ligne = {"creneau": {"lignes": [cr.get("libelle"), "{0} - {1}".format(cr.get("debut") or "", cr.get("fin") or ""), fuseau]},
				 "_marques": {}}
		for i, jour in enumerate(jours):
			seances = (grille.get(i) or {}).get(cr.get("name")) or []
			if seances:
				cartes = [carte_seance(s, vue_enseignant) for s in seances]
				ligne[jour] = {"cartes": cartes}
				if all(c["classe"] == "tpe" for c in cartes):
					ligne["_marques"][jour] = "tpe-cell"
		lignes.append(ligne)
	colonnes = [{"cle": "creneau", "titre": "", "classe": "time", "sans_vide": 1}] + [
		{"cle": j, "titre": j, "classe": "cell"} for j in jours]
	legende = [{**l, "libelle": legende_evenement(types_evenement)} if l["classe"] == "evenement" else l
			   for l in LEGENDE_PLANNING]
	return {"colonnes": colonnes, "lignes": lignes, "legende": legende, "cellule_vide": "Pas de cours",
			"vide": "Aucun créneau."}


def badge_statut(statut):
	"""Pastille de statut (Validé / Non validé / En attente) des documents de résultats."""
	classe = "valide" if statut == "Validé" else ("echec" if statut in ("Non Validé", "Non validé", "Ajourné") else "attente")
	return {"badge": statut or "—", "classe": classe}


def libelle_classe(filiere, niveau_label):
	fos = frappe.db.get_value("Field of study", filiere, ["name_of_field", "field_of_study_code", "faculte"], as_dict=True) or {}
	return frappe._dict(
		filiere=fos.get("name_of_field") or filiere or "", code_filiere=fos.get("field_of_study_code") or filiere or "",
		niveau=niveau_label or "", code="{0}{1}".format(fos.get("field_of_study_code") or "", "".join(ch for ch in (niveau_label or "") if ch.isdigit())),
		faculte=(frappe.db.get_value("Faculty", fos.get("faculte"), "faculty_name") if fos.get("faculte") else "") or "")


TYPES_IGNORES = {"Section Break", "Column Break", "Tab Break", "HTML", "Table", "Table MultiSelect", "Attach",
				 "Attach Image", "Button", "Image", "Fold", "Heading", "Password", "Signature", "Code", "Text Editor", "JSON"}


def informations(doc, exclure=()):
	"""Tableau « rubrique / valeur » de tous les champs renseignés d'un document, par section du formulaire."""
	from udshed.utils.actes import date_longue

	lignes, section, section_vide = [], None, True
	for f in doc.meta.fields:
		if f.fieldtype in ("Section Break", "Tab Break"):
			section = f.label or section
			section_vide = True
			continue
		if f.fieldtype in TYPES_IGNORES or f.fieldname in exclure or f.hidden:
			continue
		v = doc.get(f.fieldname)
		if v in (None, "", 0) and f.fieldtype != "Check":
			continue
		if f.fieldtype == "Check":
			if not v:
				continue
			v = "Oui"
		elif f.fieldtype == "Date":
			v = date_longue(v)
		if section and section_vide:
			lignes.append({"_section": section})
			section_vide = False
		lignes.append({"rubrique": f.label or f.fieldname, "valeur": str(v)})
	return {"colonnes": [{"cle": "rubrique", "titre": "Rubrique"}, {"cle": "valeur", "titre": "Valeur"}], "lignes": lignes}


def ancien(fichier, donnees):
	"""Rendu d'origine (gabarit HTML de public/print_templates), utilisé seulement sans modèle actif."""
	def rendre():
		with open(frappe.get_app_path("udshed", "public", "print_templates", fichier), encoding="utf-8") as f:
			return frappe.render_template(f.read(), donnees)
	return rendre


def json_safe(ctx):
	return json.loads(json.dumps(ctx, default=str))
