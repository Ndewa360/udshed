# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Séances hors du planning horaire de leur classe et réalignement (udshed/utils/realignement.py).

Scénario : la classe A suit l'ancien planning (matin 08-12, après-midi 13-17) ; elle a une séance passée
et deux séances à venir, puis son niveau passe au nouveau planning (08-10, 10-12, 14-17).
"""

from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from udshed.api import planning_calendar, planning_duplication, planning_realignement, reregistration
from udshed.udshed._fixture_factory import (
	make_academic_year,
	make_calendar_planing,
	make_course,
	make_faculty,
	make_field_of_study,
	make_level,
	make_session_examen,
	make_teacher,
	make_teaching_unit,
)
from udshed.udshed.tests.outils_modules import exige_module
from udshed.utils import realignement


def _jour_ouvre(depart, sens=1):
	"""Premier lundi à partir de `depart` (vers le futur, ou vers le passé si sens = -1)."""
	jour = getdate(depart)
	while jour.weekday() != 0:
		jour += timedelta(days=sens)
	return jour


@exige_module("planning")
class TestRealignement(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.annee = make_academic_year("2026", "2027")
		self.ancien = self.calendrier([("Matin", "08:00", "12:00"), ("Après-midi", "13:00", "17:00")])
		self.nouveau = self.calendrier([("1re heure", "08:00", "10:00"), ("2e heure", "10:00", "12:00"),
										("Soir", "14:00", "17:00")])
		self.faculte = make_faculty()
		self.fil = make_field_of_study(self.faculte, self.ancien, make_teacher())
		self.niv = make_level(self.fil)
		self.cours = self.ue(self.fil, self.niv)
		self.lundi = _jour_ouvre(add_days(today(), 7))
		self.passe = _jour_ouvre(add_days(today(), -7), -1)
		self.s_passee = self.seance(self.cours, self.passe, self.creneau(self.ancien, "Matin"))
		self.s_matin = self.seance(self.cours, self.lundi, self.creneau(self.ancien, "Matin"))
		self.s_aprem = self.seance(self.cours, self.lundi, self.creneau(self.ancien, "Après-midi"))

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	# ------------------------------------------------------------ outils
	def calendrier(self, creneaux):
		cal = make_calendar_planing()
		for libelle, debut, fin in creneaux:
			cal.append("heure_planification", {"libelle": libelle, "heure_de_debut": debut + ":00",
											   "heure_de_fin": fin + ":00"})
		cal.save(ignore_permissions=True)
		return cal

	def creneau(self, cal, libelle):
		return next(r.name for r in cal.heure_planification if r.libelle == libelle)

	def ue(self, *classe, autres=()):
		tu = make_teaching_unit(make_course(), self.annee, *classe)
		for fil, niv in autres:
			tu.append("course_levels", {"filiere": fil.name, "niveau": niv.name, "course_poid": 3})
		tu.append("table_enseignant", {"enseignant": make_teacher().name, "type_de_cours": "Cours Magistral (CM)"})
		tu.save(ignore_permissions=True)
		return tu

	def seance(self, cours, jour, period):
		return frappe.get_doc({
			"doctype": "Planning Item", "cours": cours.name, "type": "Cours Magistral (CM)", "date": str(jour),
			"period": period, "academic_year": self.annee.name, "mode": "En ligne",
		}).insert(ignore_permissions=True)

	def changer_planning(self, calendrier):
		return reregistration.update_level(self.fil.name, self.niv.name, calendrier=calendrier.name)

	def periode(self, seance):
		return frappe.db.get_value("Planning Item", seance.name, "period")

	# ------------------------------------------------------------ correspondance
	def test_proposition_de_creneau(self):
		nouveaux = realignement.creneaux(self.nouveau.name)
		ancien = {c["libelle"]: c for c in realignement.creneaux(self.ancien.name)}
		# 08-12 recouvre autant 08-10 que 10-12 : le début le plus proche l'emporte.
		self.assertEqual(realignement.proposer(ancien["Matin"], nouveaux), self.creneau(self.nouveau, "1re heure"))
		self.assertEqual(realignement.proposer(ancien["Après-midi"], nouveaux), self.creneau(self.nouveau, "Soir"))
		# Mêmes heures : ce créneau-là.
		identique = self.calendrier([("Matin bis", "08:00", "12:00")])
		self.assertEqual(realignement.proposer(ancien["Matin"], realignement.creneaux(identique.name)),
						 self.creneau(identique, "Matin bis"))
		# Aucun recouvrement : rien.
		nuit = self.calendrier([("Soirée", "18:00", "20:00")])
		self.assertIsNone(realignement.proposer(ancien["Matin"], realignement.creneaux(nuit.name)))

	# ------------------------------------------------------------ repérage
	def test_rien_a_signaler_avant_le_changement(self):
		self.assertEqual(realignement.analyser(self.niv.name)["a_venir"], 0)
		self.assertNotIn(str(self.niv.name), {d["niveau"] for d in realignement.diagnostic()})

	def test_changement_de_planning_signale(self):
		r = self.changer_planning(self.nouveau)
		self.assertEqual((r["a_realigner"], r["hors_planning_passees"]), (2, 1))
		a = realignement.analyser(self.niv.name)
		self.assertEqual((a["calendrier"], a["a_venir"], a["passees"]), (self.nouveau.name, 2, 1))
		groupes = {g["libelle"]: g for g in a["groupes"]}
		self.assertEqual((groupes["Matin"]["a_venir"], groupes["Matin"]["passees"]), (1, 1))
		self.assertEqual(groupes["Matin"]["propose"], self.creneau(self.nouveau, "1re heure"))
		self.assertEqual(groupes["Après-midi"]["propose"], self.creneau(self.nouveau, "Soir"))
		self.assertEqual([c["libelle"] for c in a["creneaux"]], ["1re heure", "2e heure", "Soir"])
		ligne = next(d for d in realignement.diagnostic() if d["niveau"] == str(self.niv.name))
		self.assertEqual((ligne["a_venir"], ligne["passees"], ligne["calendrier"]), (2, 1, self.nouveau.name))

	def test_realignement_des_seances_a_venir(self):
		self.changer_planning(self.nouveau)
		a = realignement.analyser(self.niv.name)
		bilan = planning_realignement.appliquer(self.niv.name, {g["period"]: g["propose"] for g in a["groupes"]})
		self.assertEqual((bilan["realignees"], bilan["echecs"], bilan["restantes"]), (2, [], 0))
		self.assertEqual(self.periode(self.s_matin), self.creneau(self.nouveau, "1re heure"))
		self.assertEqual(self.periode(self.s_aprem), self.creneau(self.nouveau, "Soir"))
		# La séance passée garde ses heures réelles.
		self.assertEqual(self.periode(self.s_passee), self.creneau(self.ancien, "Matin"))
		self.assertEqual(realignement.analyser(self.niv.name)["passees"], 1)

	def test_creneau_laisse_tel_quel(self):
		self.changer_planning(self.nouveau)
		bilan = realignement.appliquer(self.niv.name, {self.creneau(self.ancien, "Matin"): self.creneau(self.nouveau, "2e heure")})
		self.assertEqual((bilan["realignees"], bilan["ignorees"]), (1, 1))
		self.assertEqual(self.periode(self.s_matin), self.creneau(self.nouveau, "2e heure"))
		self.assertEqual(self.periode(self.s_aprem), self.creneau(self.ancien, "Après-midi"))

	def test_conflit_rapporte_sans_rien_casser(self):
		self.changer_planning(self.nouveau)
		# Le matin envoyé sur 14-17 heurte la séance de l'après-midi (13-17), laissée telle quelle.
		bilan = realignement.appliquer(self.niv.name, {self.creneau(self.ancien, "Matin"): self.creneau(self.nouveau, "Soir")})
		self.assertEqual((bilan["realignees"], bilan["ignorees"]), (0, 1))
		self.assertEqual(len(bilan["echecs"]), 1)
		self.assertEqual(bilan["echecs"][0]["seance"], self.s_matin.name)
		self.assertTrue(bilan["echecs"][0]["motif"])
		self.assertEqual(self.periode(self.s_matin), self.creneau(self.ancien, "Matin"))
		self.assertEqual(self.periode(self.s_aprem), self.creneau(self.ancien, "Après-midi"))

	def test_creneau_etranger_refuse(self):
		self.changer_planning(self.nouveau)
		with self.assertRaises(frappe.ValidationError):
			realignement.appliquer(self.niv.name, {self.creneau(self.ancien, "Matin"): self.creneau(self.ancien, "Après-midi")})

	def test_cours_commun_et_session_d_examen_admis(self):
		# Classe C (ancien planning) suit le même cours que A : son créneau reste admis après le changement de A.
		fil_c = make_field_of_study(self.faculte, self.ancien, make_teacher())
		niv_c = make_level(fil_c)
		commun = self.ue(self.fil, self.niv, autres=[(fil_c, niv_c)])
		s_commun = self.seance(commun, add_days(self.lundi, 1), self.creneau(self.ancien, "Matin"))
		# Session d'examen de A avec son propre planning : ses créneaux sont admis pendant la session.
		examen = self.calendrier([("Épreuve", "09:00", "12:00")])
		mardi_suivant = add_days(self.lundi, 8)
		make_session_examen(self.annee, examen, self.fil, self.niv, date_debut=str(mardi_suivant),
							date_de_fin=str(add_days(mardi_suivant, 3)))
		s_examen = self.seance(self.cours, mardi_suivant, self.creneau(examen, "Épreuve"))
		self.changer_planning(self.nouveau)
		hors = {s.name for s in realignement.seances_hors_planning([self.niv.name])}
		self.assertNotIn(s_commun.name, hors)
		self.assertNotIn(s_examen.name, hors)
		self.assertEqual(hors, {self.s_passee.name, self.s_matin.name, self.s_aprem.name})

	# ------------------------------------------------------------ protections
	def test_creneau_utilise_protege(self):
		self.ancien.reload()
		self.ancien.heure_planification = [r for r in self.ancien.heure_planification if r.libelle != "Matin"]
		with self.assertRaisesRegex(frappe.ValidationError, "utilisés par des séances"):
			self.ancien.save(ignore_permissions=True)
		self.ancien.reload()
		with self.assertRaises(frappe.ValidationError):
			self.ancien.delete(ignore_permissions=True)
		# Un créneau inutilisé se retire librement.
		self.nouveau.reload()
		self.nouveau.heure_planification = [r for r in self.nouveau.heure_planification if r.libelle != "2e heure"]
		self.nouveau.save(ignore_permissions=True)

	def test_droits(self):
		self.changer_planning(self.nouveau)
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			planning_realignement.analyser(self.niv.name)
		with self.assertRaises(frappe.PermissionError):
			planning_realignement.appliquer(self.niv.name, "{}")

	def test_formulaire_de_la_filiere_previent(self):
		fil = frappe.get_doc("Field of study", self.fil.name)
		fil.field_of_study_level[0].calendrier = self.nouveau.name
		with patch("frappe.msgprint") as msgprint:
			fil.save(ignore_permissions=True)
		self.assertEqual(msgprint.call_count, 1)
		self.assertIn("2 séance(s) à venir", msgprint.call_args.args[0])
		self.assertIn(self.ancien.name, msgprint.call_args.args[0])

	def test_prevenir_les_responsables(self):
		self.changer_planning(self.nouveau)
		with patch("udshed.notifications.emettre", return_value=1) as emettre:
			self.assertGreaterEqual(realignement.prevenir(), 1)
		appel = next(c for c in emettre.call_args_list if f":{self.niv.name}:" in c.kwargs["cle"])
		self.assertEqual(appel.args[0], "seances_hors_planning")
		self.assertEqual(appel.kwargs["cle"], f"hors_planning:{self.niv.name}:{self.nouveau.name}")

	# ------------------------------------------------------------ affichage et duplication
	def test_semaine_porte_les_heures_du_creneau(self):
		self.changer_planning(self.nouveau)
		rows = planning_calendar.semaine_planning(self.annee.name, str(self.lundi), self.fil.name, self.niv.name)
		matin = next(r for r in rows if r.name == self.s_matin.name)
		self.assertEqual((matin["periode_debut"], matin["periode_fin"], matin["periode_calendrier"]),
						 ("08:00:00", "12:00:00", self.ancien.name))

	def test_duplication_adapte_le_creneau(self):
		self.changer_planning(self.nouveau)
		data = planning_duplication.previsualiser_duplication(
			academic_year=self.annee.name, filiere=self.fil.name, niveau=self.niv.name,
			semaine_source=str(self.lundi), semaine_cible=str(add_days(self.lundi, 14)))
		par_source = {e["source"]: e for e in data["seances"]}
		self.assertEqual(par_source[self.s_matin.name]["period"], self.creneau(self.nouveau, "1re heure"))
		self.assertEqual(par_source[self.s_aprem.name]["period"], self.creneau(self.nouveau, "Soir"))
		self.assertEqual(par_source[self.s_matin.name]["action"], "a_creer")
