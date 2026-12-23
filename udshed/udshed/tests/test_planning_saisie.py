# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Saisie rapide du planning (udshed/api/planning_saisie.py).

Semaine du lundi 2 novembre 2026, créneaux matin (08-12, 4 h) et soir (13-16, 3 h).
Cours « Algo » de la classe A : 8 h de CM, 6 h de TD ; CM par Mbarga, TD par Fotso.
"""

import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from udshed.api import planning_calendar, planning_saisie as ps
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_teacher,
	make_teaching_unit,
	make_user_with_role,
)

LUNDI, MARDI = "2026-11-02", "2026-11-03"
CM, TD = "Cours Magistral (CM)", "Traveaux Dirigés (TD)"


class TestPlanningSaisie(IntegrationTestCase):
	def setUp(self):
		patcher = patch("frappe.core.doctype.user.user.throttle_user_creation")
		patcher.start()
		self.addCleanup(patcher.stop)
		frappe.set_user("Administrator")
		self.annee = make_academic_year("2026", "2027")
		self.cal = make_calendar_planing()
		self.matin = self.cal.append("heure_planification", {"libelle": "Matin", "heure_de_debut": "08:00:00", "heure_de_fin": "12:00:00"})
		self.soir = self.cal.append("heure_planification", {"libelle": "Soir", "heure_de_debut": "13:00:00", "heure_de_fin": "16:00:00"})
		self.cal.save(ignore_permissions=True)
		self.matin, self.soir = self.matin.name, self.soir.name
		self.coord = make_teacher()
		self.fil = make_field_of_study(make_faculty(), self.cal, self.coord)
		self.niv = make_level(self.fil)
		self.mbarga, self.fotso = make_teacher(), make_teacher()
		self.algo = make_teaching_unit(make_course(intitule="Algo"), self.annee, self.fil, self.niv)
		self.algo.nombre_dheure_cm, self.algo.nombre_dheure_td, self.algo.nombre_dheure_tp = 8, 6, 0
		self.algo.append("table_enseignant", {"enseignant": self.mbarga.name, "type_de_cours": "Cours Magistral (CM)"})
		self.algo.append("table_enseignant", {"enseignant": self.fotso.name, "type_de_cours": "Travaux Dirigés (TD)"})
		self.algo.save(ignore_permissions=True)
		self.autre = make_teaching_unit(make_course(intitule="Bases"), self.annee, self.fil, self.niv)
		self.autre.append("table_enseignant", {"enseignant": make_teacher().name, "type_de_cours": "Cours Magistral (CM)"})
		self.autre.save(ignore_permissions=True)
		code = frappe.generate_hash(length=6)
		self.bat = frappe.get_doc({"doctype": "Building", "batiment": f"Bat {code}", "code": code, "salle": [
			{"code": f"{code}-1", "etage": "1er Etage", "type_de_salle": "Salle de cours"},
			{"code": f"{code}-2", "etage": "1er Etage", "type_de_salle": "Salle de cours"}]}).insert(ignore_permissions=True)
		self.s1, self.s2 = (r.name for r in self.bat.salle)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def seance(self, cours=None, jour=LUNDI, period=None, type_=CM, salle=None, **kw):
		return frappe.get_doc({
			"doctype": "Planning Item", "cours": (cours or self.algo).name, "type": type_, "date": jour,
			"period": period or self.matin, "academic_year": self.annee.name, "mode": "En présentiel",
			"batiment": self.bat.name if salle else None, "salle": salle, **kw}).insert(ignore_permissions=True)

	def ctx(self, **kw):
		return {"academic_year": self.annee.name, "filiere": self.fil.name, "niveau": self.niv.name, **kw}

	# ------------------------------------------------------------------ aide au choix
	def test_heures_restantes_et_type_propose(self):
		info = ps.infos_cours(cours=self.algo.name, **self.ctx())
		self.assertEqual((info["type"], info["heures"]["reste"]), (CM, 14))
		self.seance(type_=CM)  # 4 h de CM
		self.seance(jour=MARDI, type_=CM)  # 8 h : CM terminé
		info = ps.infos_cours(cours=self.algo.name, **self.ctx())
		self.assertEqual(info["type"], TD, "le CM est terminé : le TD est proposé")
		self.assertEqual(info["resume"], "reste 6 h (TD 6)")
		self.assertEqual(info["enseignants"], {"CM": self.mbarga.name, "TD": self.fotso.name})

	def test_un_seul_enseignant_n_est_pas_impose(self):
		self.assertEqual(ps.infos_cours(cours=self.autre.name, **self.ctx())["enseignants"], {})

	def test_salle_habituelle_et_disponibilite(self):
		self.seance(salle=self.s1)
		info = ps.infos_cours(cours=self.algo.name, day_of_week=MARDI, half_day=self.matin, **self.ctx())
		self.assertEqual((info["salle"]["salle"], info["salle"]["libre"]), (self.s1, True))
		self.seance(cours=self.autre, jour=MARDI, salle=self.s1)
		info = ps.infos_cours(cours=self.algo.name, day_of_week=MARDI, half_day=self.matin, **self.ctx())
		self.assertFalse(info["salle"]["libre"])
		salles = ps.salles(self.bat.name, MARDI, self.matin)
		self.assertEqual([(s["value"], s["libre"]) for s in salles], [(self.s2, 1), (self.s1, 0)])
		self.assertIn("occupée : Bases", salles[1]["label"])

	def test_liste_des_cours_avec_heures_restantes(self):
		self.seance(type_=CM)
		self.seance(jour=MARDI, type_=CM)
		self.seance(type_=TD, period=self.soir)
		self.seance(jour=MARDI, type_=TD, period=self.soir)  # 6 h : Algo terminé
		lignes = ps.cours_query("Teaching Unit", "", "name", 0, 20, self.ctx())
		self.assertEqual([n for n, _d in lignes], [self.autre.name, self.algo.name], "les cours terminés en dernier")
		self.assertIn("terminé", lignes[1][1])

	def test_le_cours_de_la_seance_ouverte_reste_propose(self):
		# Cours d'une autre classe (séance vue par enseignant, ou cours lié) : la fenêtre ne doit pas le perdre.
		autre_classe = make_field_of_study(make_faculty(), self.cal, self.coord)
		ailleurs = make_teaching_unit(make_course(intitule="Réseaux"), self.annee, autre_classe, make_level(autre_classe))
		noms = lambda f: [n for n, _d in ps.cours_query("Teaching Unit", "", "name", 0, 20, f)]  # noqa: E731
		self.assertNotIn(ailleurs.name, noms(self.ctx()))
		self.assertIn(ailleurs.name, noms(self.ctx(courant=ailleurs.name)))
		# Validation du champ par Frappe : recherche du nom exact, sans filtre de classe (vue par enseignant).
		self.assertEqual(noms({"academic_year": self.annee.name, "courant": ailleurs.name}), [ailleurs.name])
		lignes = ps.cours_query("Teaching Unit", self.algo.name, "name", 0, 20, self.ctx(courant=ailleurs.name))
		self.assertEqual([n for n, _d in lignes], [self.algo.name])

	# ------------------------------------------------------------------ contrôle avant enregistrement
	def test_verifier_annonce_les_memes_refus_que_l_enregistrement(self):
		args = dict(cours=self.algo.name, course_type=CM, day_of_week=LUNDI, half_day=self.matin, salle=self.s1, **self.ctx())
		self.assertEqual(ps.verifier(**args)["messages"], [])
		self.seance(cours=self.autre, salle=self.s1)
		messages = ps.verifier(**args)["messages"]
		self.assertTrue(messages)
		with self.assertRaises(frappe.ValidationError):
			self.seance(salle=self.s1)
		self.assertTrue(ps.verifier(**{**args, "day_of_week": "2026-11-08"})["messages"], "dimanche non planifiable")

	# ------------------------------------------------------------------ déplacer, copier, annuler
	def test_deplacer_conserve_la_seance_et_se_defait(self):
		s = self.seance(salle=self.s1)
		frappe.db.set_value("Planning Item", s.name, "cahier_contenu", "Chapitre 1")
		r = ps.deplacer(s.name, MARDI, self.soir, self.fil.name, self.niv.name)
		doc = frappe.get_doc("Planning Item", s.name)
		self.assertEqual((str(doc.date)[:10], doc.period, doc.cahier_contenu), (MARDI, self.soir, "Chapitre 1"))
		ps.deplacer(s.name, r["ancien"]["day_of_week"], r["ancien"]["half_day"], self.fil.name, self.niv.name)
		doc.reload()
		self.assertEqual((str(doc.date)[:10], doc.period), (LUNDI, self.matin))

	def test_deplacement_refuse_sur_un_creneau_pris(self):
		s = self.seance()
		self.seance(cours=self.autre, jour=MARDI)
		with self.assertRaises(frappe.ValidationError):
			ps.deplacer(s.name, MARDI, self.matin, self.fil.name, self.niv.name)
		self.assertEqual(str(frappe.db.get_value("Planning Item", s.name, "date"))[:10], LUNDI)

	def test_copier_puis_annuler(self):
		s = self.seance(salle=self.s1)
		r = ps.deplacer(s.name, MARDI, self.matin, self.fil.name, self.niv.name, copier=1)
		copie = frappe.get_doc("Planning Item", r["name"])
		self.assertEqual((copie.cours, copie.salle, str(copie.date)[:10], copie.status), (self.algo.name, self.s1, MARDI, "Non fait"))
		ps.supprimer(json.dumps([r["name"]]), self.fil.name, self.niv.name)
		self.assertFalse(frappe.db.exists("Planning Item", r["name"]))
		self.assertTrue(frappe.db.exists("Planning Item", s.name))

	def test_suppression_retablie(self):
		s = self.seance(salle=self.s1, cahier_contenu="Chapitre 2")
		r = planning_calendar.delete_planning(s.name, self.fil.name, self.niv.name)
		self.assertFalse(frappe.db.exists("Planning Item", s.name))
		nouveau = ps.retablir(json.dumps(r["instantane"], default=str), self.fil.name, self.niv.name)["name"]
		doc = frappe.get_doc("Planning Item", nouveau)
		self.assertEqual((doc.cours, doc.salle, doc.cahier_contenu, str(doc.date)[:10]), (self.algo.name, self.s1, "Chapitre 2", LUNDI))

	# ------------------------------------------------------------------ répéter chaque semaine
	def test_repeter_chaque_semaine(self):
		s = self.seance()
		self.seance(cours=self.autre, jour="2026-11-16")  # semaine 3 prise
		apercu = ps.repeter(s.name, "2026-11-30", self.fil.name, self.niv.name)["semaines"]
		self.assertEqual([(x["date"], x["libre"]) for x in apercu],
						 [("2026-11-09", True), ("2026-11-16", False), ("2026-11-23", True), ("2026-11-30", True)])
		self.assertEqual(frappe.db.count("Planning Item", {"cours": self.algo.name}), 1, "l'aperçu n'écrit rien")
		r = ps.repeter(s.name, "2026-11-30", self.fil.name, self.niv.name, appliquer=1)
		self.assertEqual(len(r["creees"]), 3)
		self.assertEqual(frappe.db.count("Planning Item", {"cours": self.algo.name}), 4)
		with self.assertRaises(frappe.ValidationError):
			ps.repeter(s.name, LUNDI, self.fil.name, self.niv.name)

	# ------------------------------------------------------------------ droits
	def test_droits(self):
		s = self.seance()
		frappe.set_user(make_user_with_role("Teacher").name)
		for appel in (lambda: ps.deplacer(s.name, MARDI, self.matin, self.fil.name, self.niv.name),
					  lambda: ps.supprimer(json.dumps([s.name]), self.fil.name, self.niv.name),
					  lambda: ps.repeter(s.name, "2026-11-30", self.fil.name, self.niv.name)):
			with self.assertRaises(frappe.PermissionError):
				appel()
