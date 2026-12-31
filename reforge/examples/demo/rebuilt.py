"""Demo rebuild with a different structure: look the residues up instead of solving for them."""
import json
import sys

MODULI = (15, 16, 17, 31)
LEGAL = {tuple(x % m for m in MODULI): x for x in range(15 * 16 * 17)}

value = LEGAL.get(tuple(json.load(sys.stdin)))
print(json.dumps({"ok": value is not None, "value": value}))
