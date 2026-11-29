# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Modèles par défaut des documents de liste (voir utils/documents.py), créés à l'installation et à
la migration s'ils manquent. Ils se modifient ensuite librement dans l'éditeur de modèles."""

from udshed.utils.documents import TYPES

BLEU = "#1f3c88"
GRIS = "#475467"
LARGEURS = {"A4 portrait": 210, "A4 paysage": 297, "A3 paysage": 420, "A3 portrait": 297, "A5 paysage": 210}


def _t(x, y, w, h, contenu, taille=10, **k):
	return {"type": "texte", "x": x, "y": y, "w": w, "h": h, "contenu": contenu, "taille": taille, **k}


def _entete(L):
	return [
		{"type": "logo", "x": 10, "y": 8, "w": 22, "h": 22},
		_t(36, 9, L - 46, 8, "{{ etablissement.nom }}", 14, gras=True, couleur=BLEU),
		_t(36, 17, L - 46, 6, "{{ etablissement.institut }}", 9, couleur=GRIS),
		_t(36, 23, L - 46, 6, "{{ etablissement.adresse }} {{ etablissement.telephone }}", 8, couleur=GRIS),
		{"type": "cadre", "x": 10, "y": 32, "w": L - 20, "h": 0.6, "bordure": 0.3, "couleur": BLEU},
	]


def _titre(L, y, texte, taille=15):
	return _t(10, y, L - 20, 9, texte, taille, gras=True, align="center", couleur=BLEU)


def _tableau(L, y, source, h=60, taille=8, **k):
	return {"type": "tableau_donnees", "source": source, "x": 10, "y": y, "w": L - 20, "h": h, "taille": taille, **k}


def _signatures(L, y, libelles):
	if not libelles:
		return []
	w = (L - 20) / len(libelles)
	return [_t(10 + i * w, y, w, 22, lib, 9, gras=True, align="center") for i, lib in enumerate(libelles)]


PV_SIGN = ["VICE-DOYEN", "COORDONNATEUR", "RESPONSABLE ACADÉMIQUE", "CHEF D'UNITÉ"]
CLASSE_LIGNE = "Classe {{ classe.code }} — {{ classe.filiere }} {{ classe.niveau }} · Année académique {{ annee }} · {{ semestre }}"


def _elements(type_acte, L):
	if type_acte == "Procès-verbal de matière":
		return _entete(L) + [
			_titre(L, 35, "PROCÈS-VERBAL DE LA MATIÈRE : {{ matiere.intitule }} ({{ matiere.code }})", 14),
			_t(10, 45, L - 20, 6, CLASSE_LIGNE, 9, align="center"),
			_t(10, 51, L - 20, 6, "Inscrits : {{ stats.inscrits }} · Admis : {{ stats.admis }} · Échecs : {{ stats.echecs }} · "
								  "Taux de réussite : {{ stats.taux }}", 9, align="center", gras=True),
			_tableau(L, 59, "evaluations", 18, 7.5, w=140),
			_tableau(L, 80, "notes", 100, 8),
		] + _signatures(L, 184, PV_SIGN)
	if type_acte == "Procès-verbal d'UE":
		return _entete(L) + [
			_titre(L, 35, "PROCÈS-VERBAL DE L'UE : {{ ue.intitule }} ({{ ue.code }}) — {{ ue.credits }} crédits", 14),
			_t(10, 45, L - 20, 6, CLASSE_LIGNE, 9, align="center"),
			_t(10, 51, L - 20, 6, "Inscrits : {{ stats.inscrits }} · Admis : {{ stats.admis }} · Échecs : {{ stats.echecs }} · "
								  "En attente : {{ stats.en_attente }} · Taux de réussite : {{ stats.taux }}", 9, align="center", gras=True),
			_tableau(L, 59, "matieres", 18, 7.5, w=150),
			_tableau(L, 80, "notes", 100, 8, texte_apres="Moyenne de l'UE pondérée par les crédits des matières — seuil de "
														 "validation : {{ stats.seuil }} — la meilleure note entre session "
														 "normale et rattrapage est retenue.", taille_apres=7),
		] + _signatures(L, 184, PV_SIGN)
	if type_acte == "Procès-verbal récapitulatif":
		return _entete(L) + [
			_titre(L, 35, "PROCÈS-VERBAL RÉCAPITULATIF", 18),
			_t(10, 46, L - 20, 7, CLASSE_LIGNE, 11, align="center"),
			_t(10, 53, L - 20, 6, "Étudiants : {{ stats.total }} · Admis : {{ stats.admis }} · Ajournés : {{ stats.ajournes }} · "
								  "Taux de réussite : {{ stats.taux }}", 10, align="center", gras=True),
			_tableau(L, 62, "etudiants", 180, 7.5),
		] + _signatures(L, 246, ["Le Coordonnateur", "Le Responsable académique", "Le Chef d'établissement"])
	if type_acte == "Résultats académiques":
		return _entete(L) + [
			_titre(L, 35, "RÉSULTATS ACADÉMIQUES"),
			_t(10, 45, L - 20, 6, CLASSE_LIGNE + " · {{ session }}", 9, align="center"),
			_t(10, 51, L - 20, 6, "Étudiants : {{ stats.total }} · Admis : {{ stats.admis }} · Échecs : {{ stats.echecs }} · "
								  "Moyenne de la classe : {{ stats.moyenne }}/20 · Taux de réussite : {{ stats.taux }} %", 9,
			   align="center", gras=True),
			_tableau(L, 59, "resultats", 120, 7.5),
		] + _signatures(L, 183, ["Enseignant responsable", "Responsable pédagogique", "Cachet et date"])
	if type_acte == "Résultat individuel":
		return _entete(L) + [
			_titre(L, 35, "RÉSULTAT INDIVIDUEL"),
			_t(10, 46, L - 20, 12, "{{ etudiant.nom_complet }} — matricule {{ etudiant.matricule }}\n"
								   "{{ etudiant.filiere }} · {{ etudiant.niveau }} · {{ etudiant.cycle }} · {{ annee }} {{ semestre }}",
			   10, align="center"),
			_tableau(L, 62, "ues", 100, 8, texte_apres="Crédits : {{ bilan.credits_obtenus }}/{{ bilan.total_credits }} · "
													   "MPS : {{ bilan.mps }} · MPC : {{ bilan.mpc }} · Décision : {{ bilan.decision }}",
					 taille_apres=10),
		] + _signatures(L, 168, ["Le Responsable académique"])
	if type_acte in ("Fiche de report", "Feuille de saisie des notes", "Notes de contrôle continu", "Fiche d'anonymat"):
		haut = [_titre(L, 35, "{{ titre }}", 14),
				_t(10, 45, L - 20, 12, "Matière : {{ matiere }}\nAnnée académique {{ annee }} · {{ semestre }}"
									   "{% if session.type %} · {{ session.type }}{% endif %}", 9, align="center")]
		if type_acte == "Fiche d'anonymat":
			haut.append(_t(10, 57, L - 20, 6, "{{ mention_confidentiel }}", 9, align="center", gras=True, couleur="#b42318"))
		signes = (["L'enseignant (nom et signature)", "Le coordonnateur"] if type_acte != "Fiche d'anonymat"
				  else ["Le responsable de l'anonymat"])
		return _entete(L) + haut + [_tableau(L, 64, "lignes", 150, 9, hauteur_ligne=7 if type_acte != "Fiche d'anonymat" else 0,
											 texte_apres="{{ note_bas }}", taille_apres=8)] \
			+ _signatures(L, 218, signes)
	if type_acte in ("PV de classement du concours", "PV de délibération du concours"):
		final = type_acte == "PV de délibération du concours"
		haut = [_titre(L, 35, "PROCÈS-VERBAL DE DÉLIBÉRATION" if final else "PROCÈS-VERBAL DE CLASSEMENT PROVISOIRE", 14),
				_t(10, 45, L - 20, 6, "{{ concours.titre }} — Année académique {{ concours.annee }}", 10, align="center")]
		if final:
			haut.append(_t(10, 51, L - 20, 6, "Délibération du {{ date_deliberation }} — Président du jury : "
											  "{{ concours.president_jury }}", 9, align="center"))
		else:
			haut.append(_t(10, 51, L - 20, 6, "Document provisoire, soumis à la délibération du jury — classement calculé "
											  "le {{ calcule_le }}", 9, align="center", couleur="#b42318", gras=True))
		apres = ("Membres du jury : {{ membres_jury }}\n{{ concours.observations_jury }}" if final else "")
		return _entete(L) + haut + [_tableau(L, 59, "classement", 120, 8, texte_apres=apres, taille_apres=9)] \
			+ _signatures(L, 183, ["Le président du jury", "Les membres du jury", "Le secrétaire"])
	if type_acte == "Liste d'émargement du concours":
		return _entete(L) + [
			_titre(L, 35, "LISTE D'ÉMARGEMENT"),
			_t(10, 45, L - 20, 6, "{{ concours.titre }} — Année académique {{ concours.annee }} — épreuves {{ epreuves_periode }}",
			   9, align="center"),
			_tableau(L, 54, "emargement", 200, 9, hauteur_ligne=9,
					 texte_apres="Nombre de présents : ............   Absents : ............", taille_apres=9),
		] + _signatures(L, 258, ["Le surveillant (nom et signature)", "Le chef de centre (nom et signature)"])
	if type_acte == "Reçu de paiement":
		return [
			{"type": "logo", "x": 8, "y": 6, "w": 18, "h": 18},
			_t(30, 7, L - 40, 7, "{{ etablissement.nom }}", 12, gras=True, couleur=BLEU),
			_t(30, 14, L - 40, 6, "{{ etablissement.adresse }} {{ etablissement.telephone }}", 8, couleur=GRIS),
			{"type": "cadre", "x": 8, "y": 26, "w": L - 16, "h": 0.5, "bordure": 0.3, "couleur": BLEU},
			_titre(L, 29, "REÇU DE PAIEMENT N° {{ paiement.numero }}", 13),
			_t(14, 42, L - 28, 50,
			   "Reçu de : {{ etudiant.nom_complet }} (matricule {{ etudiant.matricule }})\n"
			   "La somme de : {{ paiement.montant }} ({{ paiement.montant_lettres }})\n"
			   "Au titre de : {{ echeance.libelle }} — année {{ echeance.annee }}\n"
			   "Mode : {{ paiement.mode }}{% if paiement.reference %} — réf. {{ paiement.reference }}{% endif %}\n"
			   "Reste à payer sur cette échéance : {{ echeance.reste }}", 10),
			_t(L - 100, 100, 90, 6, "Fait à {{ document.lieu }}, le {{ paiement.date }}", 9, align="center"),
			_t(L - 100, 107, 90, 6, "Pour le service financier : {{ enregistre_par }}", 9, align="center", gras=True),
			{"type": "cachet", "x": L - 80, "y": 115, "w": 28, "h": 28},
			{"type": "qr", "x": 10, "y": 116, "w": 24, "h": 24},
		]
	if type_acte == "Planning hebdomadaire":
		# Design du planning d'origine : en-tête, bandeau de titre encadré, légende des types de cours,
		# cartes colorées par type (style du modèle), « Pas de cours » dans les cases vides.
		return [
			_t(8, 6, L - 50, 7, "{{ etablissement.nom }}", 12, gras=True, couleur="#16306b"),
			_t(8, 13, L - 50, 6, "Année académique : {{ annee }} · {{ planning.infos }}", 8.5, couleur="#1f2937"),
			{"type": "logo", "x": L - 26, "y": 4, "w": 18, "h": 16},
			{"type": "cadre", "x": 8, "y": 21, "w": L - 16, "h": 0.5, "bordure": 0.35, "couleur": "#1e3a8a"},
			{"type": "cadre", "x": 8, "y": 24, "w": L - 16, "h": 8, "bordure": 0.25, "couleur": "#94a3b8", "fond": "#f1f5f9"},
			{"type": "cadre", "x": 8, "y": 24, "w": 1.5, "h": 8, "bordure": 0, "couleur": "#1e3a8a", "fond": "#1e3a8a"},
			_t(8, 25.5, L - 16, 6, "EMPLOI DU TEMPS — Semaine {{ planning.semaine }}"
								   "{% if planning.type == 'Examen' %} — Examen{% endif %}", 10, gras=True, align="center",
			   couleur="#0f172a"),
			_tableau(L, 35, "planning", 140, 8.5, w=L - 16, x=8, texte_vide="Pas de cours",
					 texte_apres="{% if planning.coordonnateur %}Coordonnateur du niveau : {{ planning.coordonnateur }}{% endif %}",
					 taille_apres=9),
		]
	if type_acte == "Fiche de candidature":
		return _entete(L) + [
			_titre(L, 35, "FICHE DE CANDIDATURE"),
			_t(10, 45, L - 20, 6, "Dossier N° {{ candidat.numero }} — {{ candidat.campagne }} — déposé le {{ candidat.date_depot }}",
			   9, align="center"),
			{"type": "photo", "x": L - 40, "y": 54, "w": 28, "h": 35},
			_t(10, 54, L - 60, 36,
			   "{{ candidat.nom_complet }} ({{ candidat.sexe }})\nNé(e) le {{ candidat.date_naissance }} à {{ candidat.lieu_naissance }}"
			   " — {{ candidat.nationalite }}\nTéléphone : {{ candidat.telephone }} — E-mail : {{ candidat.email }}\n"
			   "Formation demandée : {{ candidat.filiere }} — {{ candidat.niveau }}\nStatut du dossier : {{ candidat.statut }}", 10),
			_tableau(L, 94, "informations", 140, 8.5),
		] + _signatures(L, 240, ["Signature du candidat", "Visa de la scolarité"])
	if type_acte == "Fiche de réinscription":
		return _entete(L) + [
			_titre(L, 35, "FICHE DE RÉINSCRIPTION {{ annee }}"),
			_t(10, 46, L - 20, 18, "{{ etudiant.nom_complet }} — matricule {{ etudiant.matricule }}\n"
								   "Réinscription N° {{ reinscription.numero }} : {{ reinscription.filiere }} — {{ reinscription.niveau }}"
								   " ({{ reinscription.semestre }})\nDécision de l'année précédente : {{ reinscription.decision }}",
			   10, align="center"),
			{"type": "photo", "x": L - 38, "y": 36, "w": 26, "h": 32},
			_tableau(L, 72, "cours", 140, 9),
		] + _signatures(L, 220, ["Signature de l'étudiant", "Visa de la scolarité"])
	if type_acte == "Fiche d'inscription":
		return _entete(L) + [
			_titre(L, 35, "FICHE D'INSCRIPTION {{ annee }}"),
			{"type": "photo", "x": L - 38, "y": 44, "w": 26, "h": 32},
			_t(10, 46, L - 60, 30,
			   "{{ etudiant.nom_complet }} — matricule {{ etudiant.matricule }}\nInscription N° {{ inscription.numero }} : "
			   "{{ inscription.filiere }} — {{ inscription.classe }}\nNé(e) le {{ inscription.date_naissance }} à "
			   "{{ inscription.lieu_naissance }}\nTéléphone : {{ inscription.telephone }} — E-mail : {{ inscription.email }}", 10),
			_tableau(L, 82, "informations", 140, 8.5),
		] + _signatures(L, 236, ["Signature de l'étudiant", "Le service de la scolarité"])
	return _entete(L) + [_titre(L, 35, type_acte.upper())]


def modeles():
	"""Modèles par défaut, au format de utils/actes.creer_modeles_defaut."""
	from udshed.utils.documents_themes import css

	res = []
	for type_acte, d in TYPES.items():
		L = LARGEURS.get(d["format"], 210)
		res.append({"titre": type_acte, "type_acte": type_acte, "sujet": d["sujet"], "format": d["format"],
					"libre_service": 0, "condition": "Aucune", "mode_signature": "Manuscrite",
					"css": css(type_acte), "elements": _elements(type_acte, L)})
	return res
