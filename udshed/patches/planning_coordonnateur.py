"""Planning : « Coordonnateur du niveau » aligné à droite, avec la place de la signature en dessous.

Même règle que `planning_hachures` : le style n'est remplacé que s'il n'a pas été retouché dans l'éditeur."""

from udshed.patches import planning_hachures

# Styles par défaut précédents (avant et après les hachures).
ANCIENS_STYLES = planning_hachures.ANCIENS_STYLES | {"ca3c8d0ec39d030a6a223ecaf32fbd61"}


def execute():
	planning_hachures.maj_style(ANCIENS_STYLES)
