import os
import sys

# Ensure app module is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app.core.cnpj import calcular_dv, validar

# Test a few base numbers until a valid CNPJ is found
bases = [
    '123456780001',
    '111111110001',
    '000000000001',
    '987654320001',
    '314159260001',
    '479609500001',
]

for base in bases:
    cnpj = base + calcular_dv(base)
    try:
        valid = validar(cnpj)
        print(cnpj, valid)
    except Exception as exc:
        print(base, 'invalid', exc)
