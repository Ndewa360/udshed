#!/usr/bin/env bash
# Compile la vérification de la licence (udshed/licence/verification.py) pour une livraison client.
#
# Usage :
#   scripts/compiler_licence.sh <copie de livraison de l'app udshed> [python du serveur client]
#
# - travaille sur une COPIE de l'application destinée au client, jamais sur le dépôt de développement ;
# - le python indiqué doit être celui du bench du client (même version, même architecture) : un module
#   compilé pour Python 3.14 / x86_64 ne se charge pas ailleurs. Par défaut : env/bin/python du bench courant ;
# - Cython est installé dans un environnement temporaire, supprimé à la fin ;
# - à la fin, verification.py est retiré de la copie : seul le module compilé (.so) reste.
set -euo pipefail

CIBLE="${1:?Usage : $0 COPIE_DE_LIVRAISON [PYTHON]}"
PYTHON="${2:-$(cd "$(dirname "$0")/../../.." && pwd)/env/bin/python}"
SOURCE="udshed/licence/verification.py"
DEPOT="$(cd "$(dirname "$0")/.." && pwd)"

CIBLE="$(cd "$CIBLE" && pwd)"
if [ "$CIBLE" = "$DEPOT" ]; then
	echo "Refusé : $CIBLE est le dépôt de développement. Travaillez sur une copie de livraison." >&2
	exit 1
fi
if [ ! -f "$CIBLE/$SOURCE" ]; then
	echo "Introuvable : $CIBLE/$SOURCE" >&2
	exit 1
fi
if ! grep -q '"production": "' "$CIBLE/$SOURCE"; then
	echo "Attention : aucune clé publique de production dans $SOURCE ; les licences de production seront refusées." >&2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

"$PYTHON" -m venv "$TMP/venv"
"$TMP/venv/bin/pip" install --quiet --disable-pip-version-check "cython==3.1.2" setuptools

# Compilation dans un dossier à part (le pyproject.toml de l'application gênerait setuptools).
mkdir "$TMP/build"
cp "$CIBLE/$SOURCE" "$TMP/build/verification.py"
(cd "$TMP/build" && "$TMP/venv/bin/cythonize" -3 --inplace --force verification.py >/dev/null)
cd "$CIBLE"
cp "$TMP"/build/verification*.so "$(dirname "$SOURCE")/"
rm -f "$SOURCE"
find "$(dirname "$SOURCE")" -name "verification*.pyc" -delete

MODULE="$(ls "$(dirname "$SOURCE")"/verification*.so)"
# Contrôle : le module compilé se charge avec le python du client et vérifie une clé.
"$PYTHON" - "$CIBLE" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import udshed.licence.verification as v
assert v.__file__.endswith(".so"), v.__file__
try:
	v.lire("UDSHED1.e30.AAAA")
except v.CleInvalide:
	pass
else:
	raise SystemExit("la vérification accepte une clé invalide")
print("Module compilé chargé :", v.__file__)
PY
echo "Livraison prête : $MODULE (verification.py retiré)."
