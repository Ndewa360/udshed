# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Lot « année académique et stages » : droits du DAA, e-mails immédiats, frais par année,
séances TPE et périodes de stage au planning, responsable des stages, fiches de stage."""

import frappe
from unittest.mock import patch

from frappe.tests import IntegrationTestCase

from udshed.udshed.tests.outils_modules import exige_module

from udshed.notifications import CLE_RESUME, emettre, synchroniser_catalogue
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
	unique_code,
)
from udshed.api import planning_calendar
from udshed.utils import frais, perimetre, stages
from udshed.utils.planning_conflits import TYPE_TPE, conflits
from udshed.utils.types_seance import STAGE


def journal(code, **filtres):
	return frappe.get_all("Journal Notification", filters={"regle": code, **filtres}, fields=["canal", "statut"])


class TestAnneeEtStages(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()
		synchroniser_catalogue()
		cls.annee = make_academic_year("2026", "2027")
		cls.cal = make_calendar_planing()
		cls.cal.append("heure_planification", {"libelle": "Matin", "heure_de_debut": "08:00:00",
											   "heure_de_fin": "12:00:00"})
		cls.cal.save(ignore_permissions=True)
		cls.matin = cls.cal.heure_planification[-1].name
		cls.faculte = make_faculty()
		cls.filiere = make_field_of_study(cls.faculte, cls.cal, make_teacher())
		cls.niveau = make_level(cls.filiere, level="Licence 3", order=3)
		cls.autre_niveau = make_level(cls.filiere, level="Licence 2", order=2)
		cls.student = make_student(cls.filiere, cls.niveau)
		cls.user_etudiant = make_user_with_role("Student")
		frappe.db.set_value("Student", cls.student.name, "utilisateur", cls.user_etudiant.name)
		cls.resp = make_user_with_role("Responsable des stages")
		frappe.db.set_value("Field of study Level", cls.niveau.name, "responsable_stage", cls.resp.name)
		cls.planning = make_user_with_role("Planning Manager")
		cls.daa = make_user_with_role("Directeur des Affaires Académiques")
		cls.agent = make_user_with_role("Agent de scolarité")

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def setUp(self):
		patcher = patch("frappe.sendmail")
		self.sendmail = patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Udshed Setting", "planning_gere_stages", 0)

	# ------------------------------------------------------------------ DAA
	def test_daa_lecture_seule_periodes_et_calendrier(self):
		frappe.set_user(self.daa.name)
		for dt in ("Periode Saisie Notes", "Jalon Academique"):
			self.assertTrue(frappe.has_permission(dt, "read"), dt)
			self.assertFalse(frappe.has_permission(dt, "create"), dt)
			self.assertFalse(frappe.has_permission(dt, "write"), dt)

	# ------------------------------------------------------------------ e-mails
	def test_email_immediat_par_defaut_resume_au_choix(self):
		cle = unique_code("K")
		emettre("requete_soumise", [self.agent.name], "Requête A", cle=cle)
		self.assertEqual({j.canal: j.statut for j in journal("requete_soumise", cle=cle)}["E-mail"], "Envoyé")
		self.assertTrue(self.sendmail.call_args.kwargs.get("now"))  # pendant la requête, pas en file d'attente
		frappe.defaults.set_user_default(CLE_RESUME, 1, user=self.agent.name)
		cle = unique_code("K")
		emettre("requete_soumise", [self.agent.name], "Requête B", cle=cle)
		self.assertEqual({j.canal: j.statut for j in journal("requete_soumise", cle=cle)}["E-mail"], "En attente du résumé")
		frappe.defaults.set_user_default(CLE_RESUME, 0, user=self.agent.name)

	def test_envoi_differe_par_la_file(self):
		emettre("requete_reponse", [self.user_etudiant.name], "Import", cle=unique_code("K"), differe=True)
		self.assertFalse(self.sendmail.call_args.kwargs.get("now"))
		self.assertTrue(self.sendmail.call_args.kwargs.get("delayed"))

	# ------------------------------------------------------------------ frais
	def test_frais_et_paiements_par_annee(self):
		autre = make_academic_year("2025", "2026")
		for a, montant in ((self.annee.name, 100000), (autre.name, 50000)):
			frappe.get_doc({"doctype": "Echeance Etudiant", "student": self.student.name, "academic_year": a,
							"libelle": f"Frais {a}", "montant": montant, "date_echeance": "2027-01-15"}).insert(
				ignore_permissions=True)
		e = frappe.get_value("Echeance Etudiant", {"student": self.student.name, "academic_year": self.annee.name}, "name")
		p = frappe.get_doc({"doctype": "Paiement Etudiant", "student": self.student.name, "echeance": e,
							"montant": 20000, "date_paiement": "2026-11-10", "mode": "Espèces"}).insert(
			ignore_permissions=True)
		self.assertEqual(p.academic_year, self.annee.name)  # reprise de l'échéance
		s = frais.situation(self.student.name, self.annee.name)
		self.assertEqual({x.academic_year for x in s["echeances"]}, {self.annee.name})
		self.assertEqual([x.name for x in s["paiements"]], [p.name])
		self.assertEqual(set(s["annees"]), {self.annee.name, autre.name})
		self.assertEqual(len(frais.situation(self.student.name)["echeances"]), 2)

	# ------------------------------------------------------------------ planning
	def _cours(self, prof=None):
		tu = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		if prof:
			tu.append("table_enseignant", {"enseignant": prof.name, "type_de_cours": "Cours Magistral (CM)"})
			tu.save(ignore_permissions=True)
		return tu

	def _seance(self, tu, jour, type_="Cours Magistral (CM)", **kw):
		return frappe.get_doc({"doctype": "Planning Item", "cours": tu.name, "type": type_, "date": jour,
							   "period": self.matin, "academic_year": self.annee.name, "mode": "En présentiel",
							   **kw}).insert(ignore_permissions=True)

	def test_tpe_sans_conflit_enseignant(self):
		prof = make_teacher()
		cours = self._cours(prof)
		autre_classe = make_teaching_unit(make_course(), self.annee, self.filiere, self.autre_niveau)
		autre_classe.append("table_enseignant", {"enseignant": prof.name, "type_de_cours": "Cours Magistral (CM)"})
		autre_classe.save(ignore_permissions=True)
		self._seance(autre_classe, "2026-11-16")
		# Le même enseignant ailleurs : un cours est refusé, un TPE de la classe est accepté.
		self.assertIn("enseignant", {c["type"] for c in conflits(cours.name, "2026-11-16", self.matin)})
		self.assertEqual(conflits(cours.name, "2026-11-16", self.matin, type_seance=TYPE_TPE), [])
		self._seance(cours, "2026-11-16", TYPE_TPE)

	def test_periode_de_stage_bloque_les_cours_de_la_classe(self):
		frappe.get_doc({"doctype": "Periode Stage", "academic_year": self.annee.name, "filiere": self.filiere.name,
						"niveau": self.niveau.name, "date_debut": "2027-03-01", "date_fin": "2027-04-30"}).insert(
			ignore_permissions=True)
		cours = self._cours(make_teacher())
		with self.assertRaises(frappe.ValidationError):
			self._seance(cours, "2027-03-10")
		self._seance(cours, "2027-03-10", pendant_stage=1)  # visite ou regroupement autorisé
		self._seance(cours, "2027-05-03")  # après le stage

	def test_cours_stage_programmable_sans_enseignant(self):
		stage = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau, est_un_stage=1)
		# Sans enseignant, mais marqué « Est un stage » : création acceptée, type imposé.
		cree = planning_calendar.create_planning(
			self.annee.name, stage.name, "Cours Magistral (CM)", "2026-12-07", self.matin,
			filiere=self.filiere.name, niveau=self.niveau.name,
		)
		self.assertEqual(cree["data"]["type"], STAGE)
		# La modification via la page reste possible et conserve le type Stage.
		modifie = planning_calendar.update_planning(
			cree["data"]["name"], self.annee.name, stage.name, "Cours Magistral (CM)", "2026-12-07",
			self.matin, filiere=self.filiere.name, niveau=self.niveau.name,
		)
		self.assertEqual(modifie["data"]["type"], STAGE)

	def test_cours_normal_sans_enseignant_toujours_refuse(self):
		cours = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau)
		with self.assertRaises(frappe.ValidationError):
			planning_calendar.create_planning(
				self.annee.name, cours.name, "Cours Magistral (CM)", "2026-11-17", self.matin,
				filiere=self.filiere.name, niveau=self.niveau.name,
			)

	def test_type_stage_reserve_aux_cours_marques_stage(self):
		cours = self._cours(make_teacher())  # a un enseignant et n'est pas un stage
		with self.assertRaises(frappe.ValidationError):
			planning_calendar.create_planning(
				self.annee.name, cours.name, STAGE, "2026-11-18", self.matin,
				filiere=self.filiere.name, niveau=self.niveau.name,
			)

	def test_seance_stage_autorisee_pendant_periode_de_stage(self):
		frappe.get_doc({"doctype": "Periode Stage", "academic_year": self.annee.name, "filiere": self.filiere.name,
						"niveau": self.niveau.name, "date_debut": "2027-03-01", "date_fin": "2027-04-30"}).insert(
			ignore_permissions=True)
		stage = make_teaching_unit(make_course(), self.annee, self.filiere, self.niveau, est_un_stage=1)
		# Le stage se déroule pendant la période de stage : aucune case à cocher.
		self._seance(stage, "2027-03-11", type_=STAGE)
		# Un cours normal reste bloqué pendant cette période.
		cours = self._cours(make_teacher())
		with self.assertRaises(frappe.ValidationError):
			self._seance(cours, "2027-03-12")

	# ------------------------------------------------------------------ responsable des stages
	def test_perimetre_du_responsable_des_stages(self):
		self.assertEqual(perimetre.filieres(self.resp.name), [self.filiere.name])
		self.assertTrue(stages.gere_la_classe(self.filiere.name, self.niveau.name, self.resp.name))
		self.assertFalse(stages.gere_la_classe(self.filiere.name, self.autre_niveau.name, self.resp.name))

	def test_planning_manager_selon_reglage(self):
		from udshed.perimetre_hooks import exclu_des_stages

		ent = frappe.get_doc({"doctype": "Entreprise Partenaire", "nom_entreprise": unique_code("ENT")}).insert(
			ignore_permissions=True)
		self.assertTrue(exclu_des_stages(self.planning.name))
		frappe.set_user(self.planning.name)
		self.assertFalse(frappe.has_permission("Entreprise Partenaire", "read", doc=ent))
		self.assertEqual(frappe.get_list("Entreprise Partenaire", filters={"name": ent.name}), [])
		frappe.set_user("Administrator")
		frappe.db.set_single_value("Udshed Setting", "planning_gere_stages", 1)
		self.assertFalse(exclu_des_stages(self.planning.name))
		frappe.set_user(self.planning.name)
		self.assertTrue(frappe.has_permission("Entreprise Partenaire", "write", doc=ent))

	def test_convention_valide_et_stage_complete(self):
		ent = frappe.get_doc({"doctype": "Entreprise Partenaire", "nom_entreprise": unique_code("ENT")}).insert(
			ignore_permissions=True)
		conv = frappe.get_doc({"doctype": "Convention Stage", "entreprise": ent.name, "statut": "Signée",
							   "date_debut": "2025-09-01", "date_fin": "2028-08-31"}).insert(ignore_permissions=True)
		frappe.get_doc({"doctype": "Periode Stage", "academic_year": self.annee.name, "filiere": self.filiere.name,
						"niveau": self.niveau.name, "date_debut": "2027-06-01", "date_fin": "2027-07-31"}).insert(
			ignore_permissions=True)
		self.assertEqual(stages.convention_valide(ent.name, "2027-06-01"), conv.name)
		self.assertIsNone(stages.convention_valide(ent.name, "2029-01-01"))
		st = frappe.get_doc({"doctype": "Stage Etudiant", "student": self.student.name, "academic_year": self.annee.name,
							 "type_travail": "Stage", "sujet": "Audit réseau", "statut": "En cours",
							 "entreprise_partenaire": ent.name}).insert(ignore_permissions=True)
		self.assertEqual((st.niveau, str(st.date_debut), st.convention_stage, st.entreprise),
						 (str(self.niveau.name), "2027-06-01", conv.name, ent.name))

	@exige_module("stages")
	def test_fiche_demandee_puis_declaree_prete(self):
		from udshed.api import actes, stages as api_stages
		from udshed.utils.actes import creer_modeles_defaut

		creer_modeles_defaut()
		frappe.db.set_single_value("Udshed Setting", "current_year", self.annee.name)
		ent = frappe.get_doc({"doctype": "Entreprise Partenaire", "nom_entreprise": unique_code("ENT")}).insert(
			ignore_permissions=True)
		frappe.get_doc({"doctype": "Stage Etudiant", "student": self.student.name, "academic_year": self.annee.name,
						"type_travail": "Stage", "sujet": "Stage", "statut": "En cours",
						"entreprise_partenaire": ent.name}).insert(ignore_permissions=True)
		with patch("udshed.api.actes._mon_etudiant", return_value=frappe._dict(name=self.student.name)), \
				patch("udshed.utils.frais.exiger_aucun_blocage"):
			frappe.set_user(self.user_etudiant.name)
			res = actes.obtenir("Fiche de mise en stage", par_demande=1)
		frappe.set_user("Administrator")
		self.assertEqual(res["statut"], "Demandé")  # libre-service, mais demandée au service
		with patch.object(stages, "etudiants_classe", return_value=[self.student.name]):
			frappe.set_user(self.resp.name)
			r = api_stages.declarer_pretes(self.annee.name, self.filiere.name, self.niveau.name, "Fiche de mise en stage")
		frappe.set_user("Administrator")
		self.assertEqual((r["pretes"], r["prevenus"]), (1, 1))
		self.assertEqual(frappe.db.get_value("Acte Academique", res["name"], "statut"), "Prêt à retirer")
		self.assertTrue(frappe.db.exists("Journal Notification", {"regle": "acte_decision", "reference_name": res["name"],
																  "utilisateur": self.user_etudiant.name}))

	def test_autre_responsable_refuse(self):
		from udshed.api import stages as api_stages

		frappe.set_user(self.resp.name)
		with self.assertRaises(frappe.PermissionError):
			api_stages.tableau(self.annee.name, self.filiere.name, self.autre_niveau.name)

	# ------------------------------------------------------------------ année de session
	def test_annee_de_session_par_defaut_des_ecrans(self):
		from udshed.api.reference import annee_courante

		with patch("udshed.utils.session_academique.annee_choisie", return_value=self.annee.name):
			self.assertEqual(annee_courante(), self.annee.name)

	def test_changer_d_annee_ne_vaut_que_pour_sa_session(self):
		from udshed.utils import session_academique as sa

		autre = make_academic_year("2030", "2031", is_current=False)
		globale = sa.annee_courante_reglages()
		sid_initial = frappe.session.sid
		try:
			frappe.session.sid = "session-de-a"
			sa.choisir_annee(autre.name)
			frappe.session.sid = "session-de-b"  # un autre utilisateur, ou un autre navigateur
			self.assertEqual(sa.annee_session(), globale)
			frappe.session.sid = "session-de-a"
			self.assertEqual(sa.annee_session(), autre.name)
			self.assertEqual(sa.annee_courante_reglages(), globale)  # réglage de l'établissement inchangé
			sa.effacer_session()  # déconnexion
			self.assertEqual(sa.annee_session(), globale)
		finally:
			frappe.session.sid = sid_initial

	def test_menu_du_profil_toujours_present(self):
		from udshed.utils import session_academique as sa

		action = "Udshed.Session.changer()"
		frappe.db.delete("Navbar Item", {"parent": "Navbar Settings", "action": action})
		sa.assurer_menu()
		self.assertTrue(frappe.db.exists("Navbar Item", {"parent": "Navbar Settings", "action": action}))
		sa.assurer_menu()  # pas de doublon
		self.assertEqual(frappe.db.count("Navbar Item", {"parent": "Navbar Settings", "action": action}), 1)

	def test_planificateur_garde_l_annee_de_sa_session(self):
		from udshed.api import planning_permission

		teacher = make_teacher()
		frappe.db.set_value("Teacher", teacher.name, "user", self.planning.name)
		frappe.db.set_value("Field of study Level", self.niveau.name, "coordonateur", teacher.name)
		nouvelle = make_academic_year("2031", "2032", is_current=False)
		with patch("udshed.utils.session_academique.annee_choisie", return_value=nouvelle.name):
			self.assertIn(nouvelle.name, planning_permission.get_scope(self.planning.name)["academic_years"])
