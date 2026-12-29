# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt
"""Matrice des droits par rôle (udshed/utils/acces.py).

Classe L1 de la filière : matière m1 (enseignant A), matière m2 (enseignant B), un coordonnateur désigné. Une note par
matière pour le même étudiant.
"""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import espace_enseignant, examen_anonymat, requetes, saisie_notes
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_session_examen,
	make_session_examen_note,
	make_student,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
)
from udshed.utils import acces


class TestDroitsRoles(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls._sans_limite = patch("frappe.core.doctype.user.user.throttle_user_creation")
		cls._sans_limite.start()

	@classmethod
	def tearDownClass(cls):
		cls._sans_limite.stop()
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self.annee = make_academic_year("2026", "2027")
		frappe.db.set_single_value("Udshed Setting", "current_year", self.annee.name)
		self.faculte = make_faculty()
		self.fos = make_field_of_study(self.faculte)
		self.l1 = make_level(self.fos, "Licence 1", 1)
		self.coord = frappe.get_doc("Teacher", self.l1.coordonateur)
		self.a, self.b = make_teacher(), make_teacher()
		self.m1 = self._matiere(self.a)
		self.m2 = self._matiere(self.b)
		self.student = make_student(self.fos, self.l1)
		self.session = make_session_examen(self.annee, make_calendar_planing(), self.fos, self.l1)
		self.n1 = make_session_examen_note(self.session, self.student, self.m1, note_examen=9, statut="Saisi")
		self.n2 = make_session_examen_note(self.session, self.student, self.m2, note_examen=8, statut="Saisi")

	def tearDown(self):
		frappe.set_user("Administrator")

	def _matiere(self, teacher):
		tu = make_teaching_unit(make_course(), self.annee, self.fos, self.l1)
		tu.append("table_enseignant", {"enseignant": teacher.name, "type_de_cours": "Cours Magistral (CM)"})
		tu.save(ignore_permissions=True)
		return tu

	def _en(self, teacher_ou_user):
		user = teacher_ou_user if isinstance(teacher_ou_user, str) else frappe.db.get_value("Teacher", teacher_ou_user.name, "user")
		frappe.set_user(user)
		return user

	def test_filtre_classe_du_planning_selon_le_role(self):
		"""Planning : un seul champ « Classe » ; le coordonnateur n'y voit que ses classes, l'enseignant aucune."""
		from udshed.api.planning_calendar import classes_du_planning

		autre = make_field_of_study(self.faculte)
		l2 = make_level(autre, "Licence 2", 2)
		toutes = {c["value"] for c in classes_du_planning()}
		self.assertTrue({self.l1.name, l2.name} <= toutes, "administrateur : toutes les classes")
		ligne = next(c for c in classes_du_planning() if c["value"] == self.l1.name)
		self.assertEqual((ligne["filiere"], ligne["faculty"]), (self.fos.name, self.faculte.name))
		self.assertIn("Licence 1", ligne["label"])
		self._en(self.coord)
		self.assertEqual([c["value"] for c in classes_du_planning()], [self.l1.name])
		self._en(self.a)
		self.assertEqual(classes_du_planning(), [])

	def test_filtre_classe_commun_grille_fiches_et_notes(self):
		"""Grille, fiches de cours et saisie des notes : même champ « Classe ». L'enseignant y voit les classes de ses
		matières de l'année (fiches, notes), pas la grille ; le coordonnateur ses classes partout."""
		from udshed.api.filtre_classe import classes

		autre = make_field_of_study(self.faculte)
		l2 = make_level(autre, "Licence 2", 2)
		valeurs = lambda usage: [c["value"] for c in classes(usage, self.annee.name)]  # noqa: E731
		for usage in ("planning", "grille", "cours", "notes"):
			self.assertTrue({self.l1.name, l2.name} <= set(valeurs(usage)), usage)
		ligne = next(c for c in classes("notes", self.annee.name) if c["value"] == self.l1.name)
		self.assertEqual(ligne["niveau_label"], "Licence 1")  # libellé attendu par l'API de saisie
		self._en(self.coord)
		for usage in ("planning", "grille", "cours", "notes"):
			self.assertEqual(valeurs(usage), [self.l1.name], usage)
		self._en(self.a)
		self.assertEqual(valeurs("grille"), [])
		self.assertEqual(valeurs("notes"), [self.l1.name])
		self.assertEqual(valeurs("cours"), [self.l1.name])
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			classes("autre")

	# ------------------------------------------------------------------ enseignant simple
	def test_enseignant_ne_voit_et_ne_saisit_que_ses_matieres(self):
		self._en(self.a)
		self.assertTrue(frappe.has_permission("Session Examen Note", "write", doc=self.n1))
		self.assertFalse(frappe.has_permission("Session Examen Note", "read", doc=self.n2))
		self.assertFalse(frappe.has_permission("Session Examen Note", "write", doc=self.n2))
		self.assertFalse(frappe.has_permission("Session Examen Note", "delete", doc=self.n1), "pas de suppression")
		self.assertEqual(set(frappe.get_list("Session Examen Note", filters={"session_examen": self.session.name},
											 pluck="name")), {self.n1.name})
		saisie_notes._verifier_acces_enseignant(self.m1.name, ecriture=True)
		for ecriture in (False, True):
			with self.assertRaises(frappe.PermissionError):
				saisie_notes._verifier_acces_enseignant(self.m2.name, ecriture=ecriture)
		ues = {u["name"] for u in saisie_notes.get_ues(self.annee.name, self.fos.name, "Licence 1")}
		self.assertEqual(ues, {self.m1.name}, "liste des matières limitée côté serveur")
		with self.assertRaises(frappe.PermissionError):
			examen_anonymat._exiger_matiere_corrigeable(self.m2.name)
		self.assertEqual(set(frappe.get_list("Teaching Unit", filters={"academic_year": self.annee.name}, pluck="name")),
						 {self.m1.name}, "fiches de cours : les siennes")
		self.assertFalse(frappe.has_permission("Teaching Unit", "write", doc=self.m1), "fiche non modifiable")
		self.assertFalse(frappe.has_permission("Course", "write"), "catalogue en lecture seule")

	def test_filtres_de_saisie_limites_aux_matieres_assignees(self):
		autre = make_field_of_study(self.faculte)
		l2 = make_level(autre, "Licence 2", 1)
		tu = make_teaching_unit(make_course(), self.annee, autre, l2)
		tu.append("table_enseignant", {"enseignant": self.b.name, "type_de_cours": "Cours Magistral (CM)"})
		tu.save(ignore_permissions=True)
		self._en(self.a)
		portee = saisie_notes.portee_saisie(self.annee.name)
		self.assertFalse(portee["libre"])
		self.assertEqual(portee["filieres"], [self.fos.name], "la filière d'une matière d'un autre enseignant n'est pas proposée")
		self.assertEqual(portee["facultes"], [self.faculte.name])
		self.assertEqual([n["name"] for n in portee["niveaux"][self.fos.name]], [str(self.l1.name)])
		self.assertEqual(saisie_notes.portee_saisie(make_academic_year("2030", "2031").name)["filieres"], [],
						 "aucune matière cette année-là")
		frappe.set_user("Administrator")
		self.assertTrue(saisie_notes.portee_saisie(self.annee.name)["libre"])

	def test_saisie_par_matiere_regroupe_tronc_commun_et_cours_lies(self):
		from udshed.utils import inscriptions_annuelles as annuel

		autre = make_field_of_study(self.faculte)
		l2 = make_level(autre, "Licence 2", 1)
		# Tronc commun : une matière, deux classes.
		tronc = self._matiere(self.a)
		tronc.append("course_levels", {"filiere": autre.name, "niveau": l2.name})
		tronc.save(ignore_permissions=True)
		# Cours liés, même enseignant : deux matières d'un même groupe, une par classe.
		lie_a = self._matiere(self.a)
		lie_b = make_teaching_unit(make_course(), self.annee, autre, l2)
		lie_b.append("table_enseignant", {"enseignant": self.a.name, "type_de_cours": "Cours Magistral (CM)"})
		lie_b.save(ignore_permissions=True)
		for tu in (lie_a, lie_b):
			frappe.db.set_value("Teaching Unit", tu.name, "groupe_cours_commun", "GRP-TEST-SAISIE")
		annuel.inscrire_annee(self.student.name, self.annee.name, self.fos.name, "Licence 1", annuel.INSCRIPTION)
		autre_etudiant = make_student(autre, l2)
		annuel.inscrire_annee(autre_etudiant.name, self.annee.name, autre.name, "Licence 2", annuel.INSCRIPTION)
		make_session_examen_note(self.session, self.student, tronc, note_examen=12, statut="Saisi")

		self._en(self.a)
		groupes = {g["cle"]: g for g in saisie_notes.matieres_de_saisie(self.annee.name, "Semestre 1")}
		self.assertEqual(set(groupes), {self.m1.name, tronc.name, "GRP-TEST-SAISIE"}, "pas la matière de l'enseignant B")
		self.assertEqual({(c["filiere"], c["niveau_label"]) for c in groupes[tronc.name]["classes"]},
						 {(self.fos.name, "Licence 1"), (autre.name, "Licence 2")})
		self.assertEqual({c["teaching_unit"] for c in groupes["GRP-TEST-SAISIE"]["classes"]}, {lie_a.name, lie_b.name})

		# Raccourci entre classes : avancement de chaque classe pour le type d'évaluation.
		(g,) = saisie_notes.matieres_de_saisie(self.annee.name, "Semestre 1", "Examen normal", tronc.name)
		avancement = {c["filiere"]: (c["saisies"], c["effectif"]) for c in g["classes"]}
		self.assertEqual(avancement, {self.fos.name: (1, 1), autre.name: (0, 1)})
		(g,) = saisie_notes.matieres_de_saisie(self.annee.name, "Semestre 1", "Examen normal", lie_b.name)
		self.assertEqual(g["cle"], "GRP-TEST-SAISIE")

	def test_pages_et_rapports_retires_a_l_enseignant(self):
		self._en(self.a)
		# Insight : conservé (vue « enseignant » limitée à ses propres cours et à sa rémunération).
		for page in ("releve_notes", "consultation-candidatures", "liste-des-inscriptions", "gestion-concours"):
			self.assertFalse(frappe.get_doc("Page", page).is_permitted(), page)
		self.assertTrue(frappe.get_doc("Page", "mes-sollicitations").is_permitted())
		self.assertFalse(frappe.get_doc("Report", "Proces Verbal Recapitulatif").is_permitted())
		for dt in ("Requete Etudiant", "Conseil Discipline", "Mesure Disciplinaire", "Examen Anonymat",
				   "Inscription Academique", "Academic Reregistration", "Acte Academique", "Diplome Etudiant"):
			self.assertFalse(frappe.has_permission(dt, "read"), dt)

	# ------------------------------------------------------------------ scolarité / coordonnateur
	def test_scolarite_consulte_sans_saisir(self):
		self._en(make_user_with_role("Registration Manager").name)
		self.assertTrue(frappe.has_permission("Session Examen Note", "read", doc=self.n2))
		self.assertFalse(frappe.has_permission("Session Examen Note", "write", doc=self.n2))
		saisie_notes._verifier_acces_enseignant(self.m2.name)
		with self.assertRaises(frappe.PermissionError):
			saisie_notes._verifier_acces_enseignant(self.m2.name, ecriture=True)
		self.assertFalse(frappe.has_permission("Requete Etudiant", "create"), "les requêtes viennent des étudiants")

	def test_coordonnateur_limite_a_ses_classes_et_role_synchronise(self):
		user_coord = frappe.db.get_value("Teacher", self.coord.name, "user")
		self.assertIn("Coordonateur", frappe.get_roles(user_coord), "rôle donné au coordonnateur désigné")
		self._en(user_coord)
		self.assertTrue(frappe.has_permission("Session Examen Note", "read", doc=self.n2), "notes de sa classe")
		self.assertFalse(frappe.has_permission("Session Examen Note", "write", doc=self.n2), "sans les saisir")
		self.assertTrue(acces.peut_modifier_fiche_cours(self.m2.name), "fiches de cours de sa classe")
		for dt in ("Udshed Setting", "Session Inscription Candidate", "Inscription Academique", "Concours",
				   "Examen Anonymat", "Requete Etudiant", "Diplome Etudiant"):
			self.assertFalse(frappe.has_permission(dt, "read"), dt)
		self.assertFalse(frappe.get_doc("Page", "consultation-candidatures").is_permitted())
		# Autre filière : hors de son périmètre.
		autre = make_field_of_study(make_faculty())
		self.assertFalse(acces.peut_lire_matiere(make_teaching_unit(make_course(), self.annee, autre,
																	 make_level(autre, "Licence 1", 1)).name))
		# Il ne coordonne plus : le rôle lui est retiré, et donné au nouveau coordonnateur.
		frappe.set_user("Administrator")
		fos = frappe.get_doc("Field of study", self.fos.name)
		fos.field_of_study_level[0].coordonateur = self.a.name
		fos.save(ignore_permissions=True)
		self.assertNotIn("Coordonateur", frappe.get_roles(user_coord))
		self.assertIn("Coordonateur", frappe.get_roles(frappe.db.get_value("Teacher", self.a.name, "user")))

	# ------------------------------------------------------------------ requête transférée à l'enseignant
	def test_reclamation_transferee_a_l_enseignant_puis_appliquee_par_le_vice_doyen(self):
		doyen = make_user_with_role("Vice-Doyen").name
		frappe.db.set_value("Faculty", self.faculte.name, "vice_doyen", doyen)
		req = frappe.get_doc({"doctype": "Requete Etudiant", "student": self.student.name, "type_requete": "Réclamation de note",
							  "destinataire": "Doyen / Vice-doyen", "objet": "Note d'examen", "description": "Erreur de report",
							  "teaching_unit": self.m2.name, "statut": "Soumise"}).insert(ignore_permissions=True)
		# Avant le transfert, l'enseignant ne voit rien.
		self._en(self.b)
		self.assertEqual(espace_enseignant.mes_sollicitations()["requetes"], [])
		with self.assertRaises(frappe.PermissionError):
			requetes.repondre_enseignant(req.name, "avis")
		self._en(doyen)
		with patch("udshed.notifications.emettre"):
			self.assertEqual(requetes.transferer_enseignant(req.name)["enseignant"], self.b.name)
		# Un autre enseignant ne la voit pas ; l'enseignant de la matière y répond et propose la note.
		self._en(self.a)
		self.assertEqual(espace_enseignant.mes_sollicitations()["requetes"], [])
		self._en(self.b)
		vues = espace_enseignant.mes_sollicitations()["requetes"]
		self.assertEqual([(r["name"], r["a_repondre"]) for r in vues], [(req.name, True)])
		self.assertIn("note_examen", [c["champ"] for c in requetes.droits_requete(req.name)["composantes"]])
		with patch("udshed.notifications.emettre"):
			res = requetes.repondre_enseignant(req.name, "Erreur de report confirmée",
											   [{"champ": "note_examen", "nouvelle_valeur": 12}])
		self.assertEqual(res["destinataire"], "Doyen / Vice-doyen")
		correction = frappe.get_doc("Correction Note", res["correction_note"])
		self.assertEqual(correction.statut, "En attente", "l'enseignant propose, il n'applique pas")
		self.assertEqual(frappe.db.get_value("Session Examen Note", self.n2.name, "note_examen"), 8)
		# Le vice-doyen applique la décision : la note change.
		self._en(doyen)
		self.assertTrue(requetes.droits_requete(req.name)["traiter"])
		with patch("udshed.utils.correction_note.recalculer_apres_correction", return_value=[]), \
				patch("udshed.utils.correction_note.notifier_etudiant"):
			correction.reload()
			correction.approuver()
		self.assertEqual(frappe.db.get_value("Session Examen Note", self.n2.name, "note_examen"), 12)

	def test_correction_approuvee_par_le_doyen_seulement(self):
		self._en(make_user_with_role("Registration Manager").name)
		self.assertFalse(acces.peut_approuver_correction(teaching_unit=self.m2.name))
		frappe.set_user("Administrator")
		doyen = make_user_with_role("Doyen").name
		frappe.db.set_value("Faculty", self.faculte.name, "doyen", doyen)
		self._en(doyen)
		self.assertTrue(acces.peut_approuver_correction(teaching_unit=self.m2.name))
		autre = make_field_of_study(make_faculty())
		tu_autre = make_teaching_unit(make_course(), self.annee, autre, make_level(autre, "Licence 1", 1))
		self.assertFalse(acces.peut_approuver_correction(teaching_unit=tu_autre.name), "hors de sa faculté")

	# ------------------------------------------------------------------ discipline
	def test_enseignant_membre_d_un_conseil_voit_ses_decisions(self):
		frappe.get_doc({"doctype": "Conseil Discipline", "objet": "Fraude à l'examen", "faculte": self.faculte.name,
						"date": "2026-12-10 10:00:00",
						"academic_year": self.annee.name, "statut": "Convoqué",
						"membres": [{"nom": "Membre", "qualite": "Enseignant", "teacher": self.a.name}],
						"cas": [{"student": self.student.name, "faits": "Antisèche", "decision": "En attente"}]}).insert(
			ignore_permissions=True)
		self._en(self.a)
		conseils = espace_enseignant.mes_sollicitations()["conseils"]
		self.assertEqual([c["objet"] for c in conseils], ["Fraude à l'examen"])
		self.assertEqual(len(conseils[0]["cas"]), 1)
		self._en(self.b)
		self.assertEqual(espace_enseignant.mes_sollicitations()["conseils"], [])
