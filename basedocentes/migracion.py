"""Migración única desde la tabla LISTA PROF ACTUALIZAR del Access."""
from . import docentes
from .db import sin_tildes

MAPA = {
    "Apellidos": "apellido", "Nombre": "nombre", "DNI": "dni",
    "Tratamiento": "tratamiento", "COHORTE": "cohorte", "Email": "email",
    "TELÉFONO": "telefono", "TELÉFONO 2": "telefono2", "CARGO": "cargo",
}
INSTITUCION = {
    "ESCUELA": "escuela", "CUE": "cue", "DIEGEP": "diegep",
    "DISTRITO": "distrito", "REPRESENTANTE LEGAL": "representante_legal",
}


def _texto(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip()


def importar_filas(con, filas: list[dict]) -> dict:
    """Importa filas del Access. Devuelve importados, existentes y omitidos."""
    importados, existentes, omitidos, sin_dni = 0, 0, [], []
    institucion_cargada = False
    for f in filas:
        v = {destino: _texto(f.get(origen)) for origen, destino in MAPA.items()}
        etiqueta = f"{v['apellido']}, {v['nombre']}".strip(", ")
        if not v["apellido"] and not v["nombre"]:
            omitidos.append("(fila vacía)")
            continue
        if not docentes.normalizar_dni(v["dni"]):
            if con.execute("SELECT 1 FROM docente WHERE dni IS NULL AND busqueda = ?",
                           (sin_tildes(f"{v['apellido']} {v['nombre']} "),)).fetchone():
                existentes += 1  # ya se importó antes: no se duplica
                continue
            sin_dni.append(etiqueta)
        if not institucion_cargada:
            datos = {d: _texto(f.get(o)) for o, d in INSTITUCION.items()}
            if any(datos.values()):
                sets = ", ".join(f"{c} = ?" for c in datos)
                con.execute(f"UPDATE institucion SET {sets} WHERE id = 1",
                            list(datos.values()))
                con.commit()
                institucion_cargada = True
        apellido, nombre, dni = v.pop("apellido"), v.pop("nombre"), v.pop("dni")
        if sin_tildes(v["tratamiento"]) in (sin_tildes(f"{apellido}, {nombre}"),
                                            sin_tildes(f"{nombre} {apellido}")):
            v["tratamiento"] = ""  # el Access guarda ahí el nombre completo
        try:
            docentes.crear(con, apellido, nombre, dni, **v)
            importados += 1
        except ValueError as e:
            if "Ya existe" in str(e):
                existentes += 1
            else:
                omitidos.append(f"{etiqueta}: {e}")
    return {"importados": importados, "existentes": existentes,
            "omitidos": omitidos, "sin_dni": sin_dni}
