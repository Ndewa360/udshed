# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Modules coupés : menus retirés et accès refusés (docs/udshed_admin/03-preparation-udshed.md, étape 4).

- Au chargement du desk (`extend_bootinfo`), les entrées des modules coupés disparaissent des barres
  latérales, du dock et donc de l'accueil, qui se construit à partir d'elles.
- Avant chaque requête (`before_request`), un seul contrôle refuse :
  - les fonctions serveur d'un module coupé (`/api/method/udshed.…`) ;
  - les lectures et écritures de ses DocTypes (formulaires, listes, recherches, `/api/resource/…`) ;
  - ses pages du desk et ses pages web publiques.

Rien n'est supprimé : réactiver le module rend tout de nouveau visible.
"""

import json
from urllib.parse import unquote

import frappe

from udshed import modules as registre


class ModuleInactif(frappe.PermissionError):
	pass


def message(code):
	return (f"Le module « {registre.nom(code)} » n'est pas inclus dans la licence de cet établissement. "
			"Contactez votre administrateur.")


def refuser(code):
	frappe.throw(message(code), ModuleInactif, title="Module non inclus")


def doctypes_inactifs():
	actifs = registre.modules_actifs()
	return {dt: code for code, m in registre.MODULES.items() if code not in actifs for dt in m["doctypes"]}


def page_disponible(page):
	return registre.disponible(registre.module_de_la_page(page), page)


# ---------------------------------------------------------------------- #
#  Menus du desk
# ---------------------------------------------------------------------- #
def _entree_visible(item, dt_inactifs):
	if item.get("type") != "Link":
		return True
	cible = item.get("link_to")
	if item.get("link_type") == "DocType":
		return cible not in dt_inactifs
	if item.get("link_type") == "Page":
		return page_disponible(cible)
	return True


def filtrer_entrees(items, dt_inactifs):
	"""Entrées visibles ; une section dont toutes les entrées ont disparu disparaît aussi."""
	gardees = [i for i in items if _entree_visible(i, dt_inactifs)]
	resultat = []
	for n, item in enumerate(gardees):
		if item.get("type") == "Section Break":
			suite = next((x for x in gardees[n + 1:] if x.get("type") == "Section Break" and not x.get("child")), None)
			fin = gardees.index(suite) if suite else len(gardees)
			if not any(x.get("type") == "Link" for x in gardees[n + 1:fin]):
				continue
		resultat.append(item)
	return resultat


def filtrer_boot(bootinfo):
	if frappe.session.user in ("Guest", None):
		return
	try:
		if registre.tous_actifs():
			return
		dt_inactifs = doctypes_inactifs()
		retirees = set()
		barres = bootinfo.get("module_sidebars") or {}
		for nom_barre, barre in list(barres.items()):
			if (barre or {}).get("app") != "udshed":
				continue
			items = filtrer_entrees(barre.get("items") or [], dt_inactifs)
			if not any(i.get("type") == "Link" for i in items):
				del barres[nom_barre]
				retirees.add(nom_barre)
			else:
				barre["items"] = items

		def garder(entree):
			if entree.get("link_type") == "Sidebar":
				return entree.get("link_to") not in retirees
			if entree.get("link_type") == "DocType":
				return entree.get("link_to") not in dt_inactifs
			if entree.get("link_type") == "Page":
				return page_disponible(entree.get("link_to"))
			return True

		for app in bootinfo.get("app_data") or []:
			if app.get("app_name") == "udshed" and app.get("dock"):
				app["dock"] = [e for e in app["dock"] if garder(e)]
		dock = bootinfo.get("dock") or {}
		if dock.get("udshed"):
			dock["udshed"] = [e for e in dock["udshed"] if garder(e)]

		# Le desk ouvre chaque élément dans sa barre « canonique » : celles qui ont disparu sont
		# remplacées par l'Accueil (ou la première barre restante), sinon le desk ne se charge plus.
		if retirees:
			restantes = [n for n, b in barres.items() if (b or {}).get("app") == "udshed"]
			repli = "Accueil" if "Accueil" in restantes else (restantes[0] if restantes else bootinfo.get("home_shell"))
			for par_nom in (bootinfo.get("canonical_shell") or {}).values():
				if isinstance(par_nom, dict):
					for nom_entite, barre_ in list(par_nom.items()):
						if barre_ in retirees:
							par_nom[nom_entite] = repli
			if bootinfo.get("home_shell") in retirees:
				bootinfo["home_shell"] = repli
	except Exception:
		frappe.log_error(title="udshed: menus des modules coupés")


# ---------------------------------------------------------------------- #
#  Contrôle central des requêtes
# ---------------------------------------------------------------------- #
CHAMPS_DOCTYPE = ("doctype", "dt", "reference_doctype", "ref_doctype")


def _doctypes_demandes(form_dict):
	noms = [form_dict.get(c) for c in CHAMPS_DOCTYPE]
	for champ in ("doc", "docs"):
		valeur = form_dict.get(champ)
		if isinstance(valeur, str) and valeur.lstrip().startswith(("{", "[")):
			try:
				valeur = json.loads(valeur)
			except ValueError:
				valeur = None
		for d in valeur if isinstance(valeur, list) else [valeur]:
			if isinstance(d, dict):
				noms.append(d.get("doctype"))
	return [n for n in noms if isinstance(n, str) and n]


def verifier_doctypes(noms):
	dt_inactifs = doctypes_inactifs()
	for n in noms:
		if n in dt_inactifs:
			refuser(dt_inactifs[n])


def verifier_methode(methode, form_dict):
	if methode.startswith("udshed."):
		code = registre.module_du_python(methode)
		if not registre.disponible(code, methode):
			refuser(code)
	if methode in ("frappe.desk.desk_page.getpage", "frappe.desk.desk_page.get"):
		page = form_dict.get("name")
		if page and not page_disponible(page):
			refuser(registre.module_de_la_page(page))
	verifier_doctypes(_doctypes_demandes(form_dict))


def verifier_chemin(chemin, form_dict):
	if chemin.startswith("/api/method/"):
		verifier_methode(chemin[len("/api/method/"):].strip("/"), form_dict)
		return
	for prefixe in ("/api/resource/", "/api/v2/document/", "/api/v2/doctype/"):
		if chemin.startswith(prefixe):
			verifier_doctypes([unquote(chemin[len(prefixe):].split("/", 1)[0])])
			return
	if chemin.startswith(("/api/", "/app", "/desk", "/assets", "/files", "/private")):
		return
	code = registre.module_de_la_route(chemin)
	if code != registre.SOCLE and not registre.disponible(code):
		refuser(code)


def avant_requete():
	requete = getattr(frappe.local, "request", None)
	if not requete or frappe.flags.in_test and not frappe.flags.udshed_tester_acces:
		return
	try:
		if registre.tous_actifs():
			return
	except Exception:
		frappe.log_error(title="udshed: modules actifs")
		return
	verifier_chemin(requete.path, frappe.form_dict or {})
