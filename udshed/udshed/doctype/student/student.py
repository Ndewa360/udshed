import frappe
from frappe import _
from frappe.model.document import Document


@frappe.whitelist()
def etudiants_par_annee(academic_year=None, niveau=None):
	"""Matricules des étudiants inscrits une année donnée, et/ou à un niveau donné.

	Filtre « Année académique / Niveau » de la liste Student : le dossier
	Student ne porte pas d'année. On lit l'inscription de l'année (réinscription
	en priorité, sinon inscription initiale) et le niveau de CETTE année.
	Sans année, le niveau est celui de la dernière inscription de l'étudiant.
	"""
	frappe.has_permission("Student", "read", throw=True)

	niveaux = {}  # matricule -> niveau retenu
	rer_filters = {"academic_year": academic_year} if academic_year else {}
	ia_filters = {"matricule": ["is", "set"]}
	if academic_year:
		ia_filters["annee_academique"] = academic_year

	# Inscriptions initiales d'abord, réinscriptions ensuite : la plus récente
	# l'emporte (tri par date de création).
	lignes = [
		(r.creation, r.matricule, r.classe)
		for r in frappe.get_all("Inscription Academique", filters=ia_filters,
								fields=["matricule", "classe", "creation"])
	] + [
		(r.creation, r.student, r.niveau)
		for r in frappe.get_all("Academic Reregistration", filters=rer_filters,
								fields=["student", "niveau", "creation"])
	]
	for _creation, matricule, niv in sorted(lignes, key=lambda x: x[0]):
		if matricule:
			niveaux[matricule] = niv

	return sorted(m for m, niv in niveaux.items() if not niveau or niv == niveau)


class Student(Document):

	def validate(self):
		if not self.matricule:
			frappe.throw(_("Le matricule est obligatoire. Il provient de l'inscription académique validée."))
		self.definir_nom_complet()
		self.determiner_cycle()

	def definir_nom_complet(self):
		self.nom_complet = f"{self.matricule or ''} - {self.nom or ''} {self.prenom or ''}".strip()

	def determiner_cycle(self):
		niveau = self.niveau_actuel
		if not niveau:
			return

		if niveau.startswith("Licence"):
			self.cycle = "Licence"
		elif niveau.startswith("Master"):
			self.cycle = "Master"
		elif niveau.startswith("BTS"):
			self.cycle = "BTS"
		else:
			self.cycle = "Licence"

	def after_insert(self):
		# Compte Frappe de l'étudiant : identifiant = matricule (connexion /login).
		from udshed.utils.compte_etudiant import assurer_compte

		self.utilisateur = assurer_compte(self)

	def after_delete(self):
		# Supprime le compte utilisateur quand l'étudiant est supprimé
		if self.utilisateur and frappe.db.exists("User", self.utilisateur):
			frappe.delete_doc("User", self.utilisateur, ignore_permissions=True)
