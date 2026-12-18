# Copyright (c) 2026, Cédric Nguendap Bedjama and contributors
# For license information, please see license.txt

"""Tests propres à un module optionnel.

La suite complète se relance avec chaque module coupé (variable UDSHED_MODULES_COUPES, voir
`udshed.modules.modules_coupes_en_test`). Les tests du socle doivent alors passer ; ceux qui
éprouvent le module coupé lui-même sont sautés grâce à `@exige_module("finances")`, posé sur la
classe ou sur la méthode.
"""

import os
import unittest

from udshed.modules import MODULES


def _coupes():
	coupes = {c.strip() for c in os.environ.get("UDSHED_MODULES_COUPES", "").split(",") if c.strip()}
	# Un module dont un prérequis est coupé l'est aussi (Stages et Partenariats sans Planning).
	return coupes | {c for c, m in MODULES.items() if any(p in coupes for p in m["prerequis"])}


def exige_module(*codes):
	manquants = sorted(set(codes) & _coupes())
	return unittest.skipIf(bool(manquants), f"module coupé : {', '.join(manquants)}")
