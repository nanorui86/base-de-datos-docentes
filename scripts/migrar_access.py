"""Carga docentes.json (exportado con exportar_access.ps1) en la base.

Uso: python scripts/migrar_access.py docentes.json ruta\\docentes.db
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from basedocentes import db, migracion  # noqa: E402


def main(json_ruta: str, db_ruta: str) -> None:
    filas = json.loads(Path(json_ruta).read_text(encoding="utf-8-sig"))
    if isinstance(filas, dict):
        filas = [filas]
    resultado = migracion.importar_filas(db.conectar(db_ruta), filas)
    print(f"Importados: {resultado['importados']}")
    print(f"Ya existían: {resultado['existentes']}")
    print(f"Sin DNI (hay que completarlo): {len(resultado['sin_dni'])}")
    for linea in resultado["omitidos"]:
        print(f"Omitido - {linea}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
