# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Paiement des vacations : barèmes, lots semestriels, états figés, circuit, versements, attestations."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from udshed.api import documents_enseignant as api
from udshed.udshed._fixture_factory import (
	autoriser_dimanche,
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
	suppress_commits,
)
from udshed.utils import bareme_vacations as bv
from udshed.utils import actes as moteur
from udshed.utils import attestations_enseignement as ae
from udshed.utils import paiement_vacations as pv
from udshed.utils import vacations


class TestPaiementVacations(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		autoriser_dimanche(cls)
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self._commits = suppress_commits()
		self._commits.__enter__()
		moteur.creer_modeles_defaut()
		jour = getdate(today())
		debut = jour.year - 1 if jour.month < 9 else jour.year
		self.annee = make_academic_year(str(debut), str(debut + 1))
		cal = make_calendar_planing()
		cal.append("heure_planification", {"libelle": "Matin", "heure_de_debut": "08:00:00", "heure_de_fin": "12:00:00"})
		cal.save(ignore_permissions=True)
		self.periode = cal.heure_planification[-1].name
		self.fac = make_faculty()
		self.fos = make_field_of_study(self.fac, cal, make_teacher())
		self.niveau = make_level(self.fos)
		self.fac2 = make_faculty()
		self.fos2 = make_field_of_study(self.fac2, cal, make_teacher())
		self.niveau2 = make_level(self.fos2)

		self.titre = frappe.get_meta("Financial Payment Grade Config").get_field("grade").options.split("\n")[0]
		reglages = frappe.get_single("Udshed Setting")
		reglages.set("configuration_des_paiements_par_grade", [{"grade": self.titre, "prix_heure": 5000}])
		reglages.base_paiement_vacations = vacations.BASE_FAIT
		reglages.taux_retenue_vacations = 10
		reglages.coef_vacation_cm = reglages.coef_vacation_td = reglages.coef_vacation_tp = 1
		reglages.autoriser_vacataire_sans_convention = 1
		reglages.verification_coordonnateur_vacations = 1
		reglages.save(ignore_permissions=True)
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")
		# Aucun tarif spécifique d'un autre test ou du site ne doit interférer.
		frappe.db.sql("UPDATE `tabFaculty` SET tarifs_vacation = %s", bv.GENERAL)
		frappe.db.sql("UPDATE `tabField of study` SET tarifs_vacation = %s", bv.DE_LA_FACULTE)

		self.vacataire = make_teacher()
		frappe.db.set_value("Teacher", self.vacataire.name, {"status": "Vacataire", "titre": self.titre})
		self.cours = self._cours(self.fos, self.niveau, "Cours Magistral (CM)")
		self.cours2 = self._cours(self.fos2, self.niveau2, "Cours Magistral (CM)")
		passe = add_days(today(), -3)
		# Faculté 1 : deux CM faits (2 × 4 h) et un CM non pointé ; faculté 2 : un CM fait.
		self.seances = [self._seance(self.cours, add_days(passe, -7 * i), statut)
						for i, statut in enumerate(("Fait", "Fait", "Non fait"))]
		self._seance(self.cours2, add_days(passe, -1), "Fait")

	def tearDown(self):
		frappe.set_user("Administrator")
		self._commits.__exit__(None, None, None)
		frappe.db.rollback()
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")

	# ------------------------------------------------------------------ outils
	def _cours(self, fos, niveau, type_):
		cours = make_teaching_unit(make_course(), self.annee, fos, niveau)
		frappe.db.set_value("Teaching Unit", cours.name, {"nombre_dheure_cm": 20})
		cours.reload()
		cours.append("table_enseignant", {"enseignant": self.vacataire.name, "type_de_cours": type_})
		cours.save(ignore_permissions=True)
		return cours

	def _seance(self, cours, jour, statut):
		return frappe.get_doc({"doctype": "Planning Item", "cours": cours.name, "type": "Cours Magistral (CM)",
							   "status": statut, "date": f"{jour} 08:00:00", "period": self.periode,
							   "academic_year": self.annee.name, "mode": "En présentiel"}).insert(ignore_permissions=True)

	def compte(self, teacher, role="Teacher"):
		user = make_user_with_role(role)
		frappe.db.set_value("Teacher", teacher.name if hasattr(teacher, "name") else teacher,
							{"email": user.name, "user": user.name})
		return user.name

	def lot(self, faculte=None):
		return frappe.get_doc({"doctype": "Lot Paiement Vacation", "academic_year": self.annee.name,
							   "semestre": "Semestre 1", "faculte": (faculte or self.fac).name,
							   "date_debut": add_days(today(), -200), "date_fin": today()}).insert(ignore_permissions=True)

	def etat_de(self, lot):
		return frappe.get_doc("Etat Vacation", {"lot": lot.name, "teacher": self.vacataire.name})

	def tarifs(self, doc, taux=(), prestations=(), specifier=True):
		"""Tarifs spécifiques d'une faculté ou d'une filière : taux = [(niveau, grade, type, prix)],
		prestations = [(niveau, prestation, montant)]."""
		doc = frappe.get_doc(doc.doctype, doc.name)
		doc.tarifs_vacation = bv.SPECIFIER if specifier else doc.meta.get_field("tarifs_vacation").default
		doc.set("taux_vacation", [dict(zip(("niveau", "grade", "type_seance", "prix_heure"), t)) for t in taux])
		doc.set("prestations_vacation", [dict(zip(("niveau", "prestation", "montant"), p)) for p in prestations])
		return doc.save(ignore_permissions=True)

	def taux_par_cours(self):
		return {lg["cours"]: lg["taux"] for lg in vacations.fiche(self.vacataire.name, self.annee.name).lignes}

	def acteurs(self):
		"""Coordonnateur de la classe, vice-doyen de la faculté, comptable, service des partenariats."""
		coord_teacher = frappe.db.get_value("Field of study Level", self.niveau.name, "coordonateur")
		coord = self.compte(coord_teacher, "Coordonateur")
		vd = make_user_with_role("Vice-Doyen").name
		frappe.db.set_value("Faculty", self.fac.name, "vice_doyen", vd)
		return frappe._dict(coord=coord, vd=vd, comptable=make_user_with_role("Comptable").name,
							service=make_user_with_role("Responsable des partenariats").name)

	def en_tant_que(self, user, fonction, *args, **kwargs):
		frappe.set_user(user)
		try:
			return fonction(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	# ------------------------------------------------------------------ barèmes
	def test_cascade_niveau_filiere_faculte_general(self):
		niveau = self.niveau.level
		self.tarifs(self.fac, taux=[(None, self.titre, "Tous", 6000)])
		taux = self.taux_par_cours()
		self.assertEqual(taux[self.cours.name], 6000)   # faculté 1 : tarif spécifié
		self.assertEqual(taux[self.cours2.name], 5000)  # faculté 2 : configuration générale
		# Filière en « configuration de la faculté » : ses lignes sont ignorées.
		self.tarifs(self.fos, taux=[(None, self.titre, "CM", 7000)], specifier=False)
		self.assertEqual(self.taux_par_cours()[self.cours.name], 6000)
		self.tarifs(self.fos, taux=[(None, self.titre, "CM", 7000)])
		self.assertEqual(self.taux_par_cours()[self.cours.name], 7000)
		self.tarifs(self.fos, taux=[(None, self.titre, "CM", 7000), (niveau, self.titre, "Tous", 7500)])
		f = vacations.fiche(self.vacataire.name, self.annee.name)
		self.assertEqual({lg["cours"]: lg["taux"] for lg in f.lignes}[self.cours.name], 7500)
		self.assertEqual(f.brut, 8 * 7500 + 4 * 5000)

	def test_grade_non_specifie_suit_l_etape_suivante(self):
		autre = next(g for g in bv._grades_options() if g != self.titre)
		self.tarifs(self.fac, taux=[(None, self.titre, "Tous", 6000)])
		self.tarifs(self.fos, taux=[(None, autre, "Tous", 9000)])  # autre grade : sans effet pour ce vacataire
		self.assertEqual(self.taux_par_cours()[self.cours.name], 6000)

	def test_coefficient_seulement_sur_une_ligne_tous(self):
		frappe.db.set_single_value("Udshed Setting", "coef_vacation_cm", 1.5)
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")
		self.tarifs(self.fac, taux=[(None, self.titre, "CM", 6000)])
		taux = self.taux_par_cours()
		self.assertEqual(taux[self.cours.name], 6000)        # ligne CM : appliquée telle quelle
		self.assertEqual(taux[self.cours2.name], 5000 * 1.5)  # configuration générale : coefficient du type

	def test_taux_negocie_de_la_convention(self):
		self.tarifs(self.fos, taux=[(None, self.titre, "Tous", 7000)])
		frappe.get_doc({"doctype": "Convention Vacation", "teacher": self.vacataire.name, "academic_year": self.annee.name,
						"statut": "Brouillon", "volume_horaire": 40, "taux_horaire": 9000, "taux_negocie": 1}).insert()
		f = vacations.fiche(self.vacataire.name, self.annee.name)
		self.assertEqual({lg["taux"] for lg in f.lignes}, {9000})

	def test_lignes_controlees(self):
		with self.assertRaises(frappe.ValidationError):
			self.tarifs(self.fac, taux=[(None, self.titre, "Tous", 6000), (None, self.titre, "Tous", 6500)])
		with self.assertRaises(frappe.ValidationError):
			self.tarifs(self.fos, taux=[("Niveau inconnu", self.titre, "Tous", 6000)])
		# Sur une faculté, la colonne niveau est ignorée.
		fac = self.tarifs(self.fac, taux=[("Licence 1", self.titre, "Tous", 6000)])
		self.assertFalse(fac.taux_vacation[0].niveau)

	# ------------------------------------------------------------------ lots et états
	def test_lot_fige_les_seances_de_la_faculte_sans_double_paiement(self):
		lot = self.lot()
		r = pv.generer(lot.name)
		self.assertEqual(len(r["crees"]), 1)
		etat = self.etat_de(lot)
		self.assertEqual(len(etat.lignes), 2)  # seulement les séances faites de la faculté 1
		self.assertEqual(etat.heures, 8)
		self.assertEqual(etat.brut, 40000)
		self.assertEqual(etat.retenue, 4000)
		self.assertEqual(etat.net_a_payer, 36000)
		# Un second lot de la même faculté ne reprend pas les séances déjà réglées…
		etat.db_set("statut", pv.VISA)
		lot2 = self.lot()
		r2 = pv.generer(lot2.name)
		self.assertEqual(r2["crees"], [])
		# … mais une séance pointée en retard y entre.
		frappe.db.set_value("Planning Item", self.seances[2].name, "status", "Fait")
		pv.generer(lot2.name)
		self.assertEqual([l.planning_item for l in self.etat_de(lot2).lignes], [str(self.seances[2].name)])

	def test_lot_d_une_autre_faculte(self):
		lot = self.lot(self.fac2)
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		self.assertEqual(etat.heures, 4)
		self.assertEqual(etat.faculte, self.fac2.name)

	def test_circuit_complet_et_versements(self):
		a = self.acteurs()
		lot = self.lot()
		self.en_tant_que(a.service, pv.generer, lot.name)
		etat = self.etat_de(lot)
		self.en_tant_que(a.service, pv.soumettre, etat.name)
		etat.reload()
		self.assertEqual(etat.statut, pv.VERIFICATION)
		self.assertEqual(etat.verifications[0].coordonnateur, a.coord)
		with self.assertRaises(frappe.PermissionError):  # le décanat ne valide pas avant la vérification
			self.en_tant_que(a.comptable, pv.confirmer_heures, etat.name)
		self.en_tant_que(a.coord, pv.confirmer_heures, etat.name)
		self.assertEqual(frappe.db.get_value("Etat Vacation", etat.name, "statut"), pv.DECANAT)
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(a.comptable, pv.valider, etat.name)
		self.en_tant_que(a.vd, pv.valider, etat.name)
		self.en_tant_que(a.comptable, pv.viser, etat.name)
		self.assertEqual(frappe.db.get_value("Etat Vacation", etat.name, "statut"), pv.BON)
		with self.assertRaises(frappe.ValidationError):  # au-delà du reste à payer
			self.en_tant_que(a.comptable, pv.verser, etat.name, 50000)
		self.en_tant_que(a.comptable, pv.verser, etat.name, 20000, reference="VIR-1")
		etat.reload()
		self.assertEqual((etat.statut, etat.verse, etat.reste), (pv.PARTIEL, 20000, 16000))
		self.en_tant_que(a.comptable, pv.verser, etat.name, 16000)
		etat.reload()
		self.assertEqual((etat.statut, etat.reste), (pv.PAYE, 0))
		self.assertEqual(frappe.db.get_value("Lot Paiement Vacation", lot.name, "total_verse"), 36000)
		self.assertGreaterEqual(len(etat.historique), 6)

	def test_rejet_ramene_au_brouillon_et_etat_non_modifiable_en_circuit(self):
		a = self.acteurs()
		frappe.db.set_single_value("Udshed Setting", "verification_coordonnateur_vacations", 0)
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		pv.soumettre(etat.name)
		etat.reload()
		self.assertEqual(etat.statut, pv.DECANAT)  # vérification désactivée
		etat.append("prestations", {"prestation": self._prestation("Correction de copies").name, "quantite": 10,
									"montant_unitaire": 500})
		with self.assertRaises(frappe.ValidationError):
			etat.save()
		with self.assertRaises(frappe.ValidationError):
			self.en_tant_que(a.vd, pv.rejeter, etat.name, "")
		self.en_tant_que(a.vd, pv.rejeter, etat.name, "Séance du 12 à vérifier")
		etat.reload()
		self.assertEqual(etat.statut, pv.BROUILLON)
		etat.append("prestations", {"prestation": self._prestation("Correction de copies").name, "quantite": 10,
									"montant_unitaire": 500})
		etat.save()
		self.assertEqual(etat.brut, 40000 + 5000)

	def test_depassement_de_la_convention_exige_une_derogation(self):
		a = self.acteurs()
		frappe.get_doc({"doctype": "Convention Vacation", "teacher": self.vacataire.name, "academic_year": self.annee.name,
						"statut": "Brouillon", "volume_horaire": 6, "taux_horaire": 5000}).insert()
		frappe.db.set_single_value("Udshed Setting", "verification_coordonnateur_vacations", 0)
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		self.assertTrue(etat.depassement)
		self.assertTrue(etat.sans_convention)
		pv.soumettre(etat.name)
		with self.assertRaises(frappe.ValidationError):
			self.en_tant_que(a.vd, pv.valider, etat.name)
		self.en_tant_que(a.vd, pv.valider, etat.name, "Heures complémentaires accordées")
		etat.reload()
		self.assertEqual(etat.statut, pv.VISA)
		self.assertEqual(etat.derogation_par, a.vd)

	def test_acompte_deduit_du_net(self):
		frappe.get_doc({"doctype": "Acompte Vacation", "teacher": self.vacataire.name, "academic_year": self.annee.name,
						"montant": 10000, "date_versement": today()}).insert()
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		self.assertEqual((etat.net, etat.acompte_deduit, etat.net_a_payer), (36000, 10000, 26000))
		# L'acompte n'est déduit qu'une fois : l'état de l'autre faculté ne le reprend pas.
		lot2 = self.lot(self.fac2)
		pv.generer(lot2.name)
		self.assertEqual(self.etat_de(lot2).acompte_deduit, 0)

	def test_reclamation_bloque_la_validation(self):
		a = self.acteurs()
		frappe.db.set_single_value("Udshed Setting", "verification_coordonnateur_vacations", 0)
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		pv.soumettre(etat.name)
		ens = self.compte(self.vacataire)
		with self.assertRaises(frappe.PermissionError):  # un autre enseignant
			self.en_tant_que(make_user_with_role("Teacher").name, pv.reclamer, etat.name, "x")
		self.en_tant_que(ens, pv.reclamer, etat.name, "Il manque la séance du lundi.")
		with self.assertRaises(frappe.ValidationError):
			self.en_tant_que(a.vd, pv.valider, etat.name)
		self.en_tant_que(a.service, pv.repondre_reclamation, etat.name, "Séance non pointée : elle ira au lot suivant.")
		self.en_tant_que(a.vd, pv.valider, etat.name)
		mes = self.en_tant_que(ens, pv.mes_etats, self.annee.name)["etats"]
		self.assertEqual(mes[0]["reclamation_statut"], "Traitée")

	def test_annulation_libere_les_seances(self):
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		pv.annuler(etat.name, "Erreur de faculté")
		lot2 = self.lot()
		pv.generer(lot2.name)
		self.assertEqual(self.etat_de(lot2).heures, 8)

	def _prestation(self, libelle):
		from udshed.utils.bareme_vacations import creer_prestations_defaut

		creer_prestations_defaut()
		return frappe.get_doc("Prestation Vacation", libelle)

	def test_prestations_reprises_et_montant_du_bareme(self):
		p = self._prestation("Surveillance d'examen")
		reglages = frappe.get_single("Udshed Setting")
		for r in reglages.prestations_vacation:
			if r.prestation == p.name:
				r.montant = 3000
		reglages.save(ignore_permissions=True)
		frappe.clear_document_cache("Udshed Setting", "Udshed Setting")
		self.assertEqual(bv.Bareme().prestation(p.name, bv.classe_de(self.fos.name)), (3000, "Configuration générale"))
		self.tarifs(self.fac, prestations=[(None, p.name, 4000)])
		frappe.get_doc({"doctype": "Surveillance Examen", "type_epreuve": "Examen", "intitule": "Algorithmique",
						"date": add_days(today(), -2), "statut": "Effectuée", "faculte": self.fac.name,
						"academic_year": self.annee.name,
						"surveillants": [{"teacher": self.vacataire.name, "present": 1}]}).insert(ignore_permissions=True)
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		self.assertEqual([(x.prestation, x.montant) for x in etat.prestations], [(p.name, 4000)])
		self.assertEqual(etat.brut, 40000 + 4000)
		pv.generer(lot.name)  # recalcul : la surveillance n'est pas reprise deux fois
		self.assertEqual(len(self.etat_de(lot).prestations), 1)

	# ------------------------------------------------------------------ documents et indicateurs
	def test_documents_de_l_etat_et_du_lot(self):
		a = self.acteurs()
		frappe.db.set_single_value("Udshed Setting", "verification_coordonnateur_vacations", 0)
		lot = self.lot()
		pv.generer(lot.name)
		etat = self.etat_de(lot)
		pv.soumettre(etat.name)
		self.en_tant_que(a.vd, pv.valider, etat.name)
		self.en_tant_que(a.comptable, pv.viser, etat.name)
		self.en_tant_que(a.comptable, pv.verser, etat.name, 36000)
		ens = self.compte(self.vacataire)
		ctx = moteur.contexte_enseignant(self.vacataire.name, frappe.get_doc(
			"Modele Acte", moteur.modele_par_defaut("Attestation de paiement des vacations")), None, {"etat": etat.name})
		self.assertEqual(ctx["paiement"].etat, etat.name)
		self.assertIn("36", ctx["paiement"].verse)
		self.en_tant_que(ens, api.telecharger, "Attestation de paiement des vacations", etat=etat.name)
		self.assertTrue(frappe.response["filecontent"].startswith(b"%PDF"))
		self.en_tant_que(ens, api.telecharger, "Fiche de règlement des vacations", etat=etat.name)
		self.assertEqual(frappe.db.count("Document Enseignant", {"etat_vacation": etat.name}), 2)
		with self.assertRaises(frappe.PermissionError):  # l'état d'un autre
			self.en_tant_que(make_user_with_role("Teacher").name, api.telecharger, "Fiche de règlement des vacations",
							 etat=etat.name)
		from udshed.utils import documents

		with patch.object(documents, "_vers_pdf", side_effect=lambda html: html.encode()):
			self.en_tant_que(a.comptable, pv.etat_de_paiement, lot.name)
		html = frappe.response["filecontent"].decode()
		self.assertIn("ÉTAT DE PAIEMENT DES VACATIONS", html)
		self.assertIn(etat.nom_enseignant, html)
		ind = pv.indicateurs(self.annee.name)
		self.assertEqual((ind["du"], ind["paye"], ind["reste"]), (36000, 36000, 0))
		lignes = {l["enseignant"]: l for l in api.tableau(self.annee.name)["lignes"]}
		self.assertEqual(lignes[self.vacataire.name]["verse"], 36000)

	# ------------------------------------------------------------------ attestation d'enseignement
	def test_attestation_demandee_transmise_et_signee_par_le_vice_doyen(self):
		a = self.acteurs()
		ens = self.compte(self.vacataire)
		r = self.en_tant_que(ens, ae.demander, "Semestre 1", self.annee.name, filiere=self.fos.name, motif="Promotion")
		demande = frappe.get_doc("Demande Attestation Enseignement", r["name"])
		self.assertEqual(demande.faculte, self.fac.name)
		with self.assertRaises(frappe.ValidationError):  # demande identique en cours
			self.en_tant_que(ens, ae.demander, "Semestre 1", self.annee.name, filiere=self.fos.name)
		with self.assertRaises(frappe.PermissionError):  # le vice-doyen ne signe qu'une demande transmise
			self.en_tant_que(ens, ae.transmettre, demande.name)
		self.en_tant_que(a.service, ae.transmettre, demande.name)
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(a.service, ae.signer, demande.name)
		self.en_tant_que(a.vd, ae.signer, demande.name)
		demande.reload()
		self.assertEqual((demande.statut, demande.signe_par), ("Signée", a.vd))
		ctx = moteur.contexte_enseignant(self.vacataire.name, ae.modele_signe(demande), None, ae.params_document(demande))
		self.assertIn("Vice-Doyen", ctx["signataire"].titre)
		# Attestation par filière : seuls les cours de la filière demandée.
		self.assertEqual({e["intitule"] for e in ctx["enseignements"]},
						 {frappe.db.get_value("Teaching Unit", self.cours.name, "intitule_cours") or self.cours.course})
		self.en_tant_que(ens, ae.telecharger, demande.name)
		self.assertTrue(frappe.response["filecontent"].startswith(b"%PDF"))
		with self.assertRaises(frappe.PermissionError):
			self.en_tant_que(make_user_with_role("Teacher").name, ae.telecharger, demande.name)

	def test_attestation_sans_enseignement_refusee_d_emblee(self):
		autre = make_teacher()
		ens = self.compte(autre)
		with self.assertRaises(frappe.ValidationError):
			self.en_tant_que(ens, ae.demander, "Année complète", self.annee.name)

	def test_refus_par_le_service(self):
		a = self.acteurs()
		ens = self.compte(self.vacataire)
		r = self.en_tant_que(ens, ae.demander, "Période", self.annee.name, date_debut=add_days(today(), -60),
							 date_fin=today())
		self.en_tant_que(a.service, ae.refuser, r["name"], "Période hors de vos interventions.")
		self.assertEqual(frappe.db.get_value("Demande Attestation Enseignement", r["name"], "statut"), "Refusée")
		self.assertEqual(self.en_tant_que(ens, ae.mes_demandes)[0]["statut"], "Refusée")
