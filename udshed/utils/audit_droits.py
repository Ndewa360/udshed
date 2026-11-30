# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Audit des droits réels par rôle (DocTypes, pages, rapports), pour comparer à la matrice cible.

bench --site <site> execute udshed.utils.audit_droits.ecrire --kwargs "{'chemin': '/tmp/audit_droits.json'}"

Pour chaque rôle, un utilisateur portant CE SEUL rôle est créé puis annulé (savepoint). Les droits d'un DocType
sont ceux des rôles (DocPerm / Custom DocPerm) ; une restriction par document (hook has_permission, périmètre)
est signalée à part, car elle s'applique en plus.
"""

import json

import frappe

from udshed.utils.navigation import ROLES_UDSHED, visibilite

PTYPES = ("read", "write", "create", "delete", "export", "report")


def _doctypes():
	return frappe.get_all("DocType", filters={"module": "Udshed", "istable": 0}, fields=["name", "issingle"],
						  order_by="name")


def _droits_role(user):
	from frappe.permissions import get_role_permissions

	res = {}
	for dt in _doctypes():
		perms = get_role_permissions(frappe.get_meta(dt.name), user=user)
		droits = [p for p in PTYPES if perms.get(p)]
		if droits:
			res[dt.name] = droits
	return res


def _pages(user):
	vues = []
	for p in frappe.get_all("Page", filters={"module": "Udshed"}, pluck="name", order_by="name"):
		if frappe.get_doc("Page", p).is_permitted():
			vues.append(p)
	return vues


def _rapports():
	return frappe.get_all("Report", filters={"module": "Udshed"}, pluck="name", order_by="name")


def audit():
	hooks_doc = set(frappe.get_hooks("has_permission") or {})
	resultat = {"roles": {}, "restreints": sorted(hooks_doc)}
	frappe.db.savepoint("udshed_audit_droits")
	try:
		for i, role in enumerate(ROLES_UDSHED):
			email = f"audit-droits-{i}@udshed.invalid"
			if not frappe.db.exists("User", email):
				u = frappe.get_doc({"doctype": "User", "email": email, "first_name": f"Audit {role}",
									"send_welcome_email": 0, "roles": [{"role": role}]})
				u.flags.no_welcome_mail = True
				u.insert(ignore_permissions=True)
			precedent = frappe.session.user
			frappe.set_user(email)
			if getattr(frappe.local, "request_cache", None) is not None:
				frappe.local.request_cache.clear()
			try:
				resultat["roles"][role] = {
					"doctypes": _droits_role(email),
					"pages": _pages(email),
					"rapports": [r for r in _rapports() if frappe.get_doc("Report", r).is_permitted()],
				}
			finally:
				frappe.set_user(precedent)
			resultat["roles"][role]["menus"] = visibilite(email)
	finally:
		frappe.db.rollback(save_point="udshed_audit_droits")
	return resultat


def ecrire(chemin="/tmp/audit_droits.json"):
	donnees = audit()
	with open(chemin, "w", encoding="utf-8") as f:
		json.dump(donnees, f, ensure_ascii=False, indent=1)
	print("écrit :", chemin, "—", len(donnees["roles"]), "rôles")
