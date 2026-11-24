"""Trabajos largos (generar varios documentos) que corren en segundo plano, con avance
y posibilidad de cancelar. Solo corre uno a la vez: Word no admite varias conversiones."""
import itertools
import threading


class Trabajo:
    def __init__(self, ident: int, titulo: str, total: int, carpeta: str, volver: str = ""):
        self.id, self.titulo, self.total, self.carpeta = ident, titulo, total, carpeta
        self.volver = volver
        self.estado = "corriendo"      # corriendo | terminado | cancelado | error
        self.hechos, self.actual, self.error = 0, "", None
        self.generados: list[str] = []
        self.fallidos: list[str] = []
        self._cancelar = threading.Event()

    def avanzar(self, hechos: int, actual: str = "") -> None:
        self.hechos, self.actual = hechos, actual

    def cancelar(self) -> None:
        self._cancelar.set()

    @property
    def cancelado(self) -> bool:
        return self._cancelar.is_set()

    def datos(self) -> dict:
        return {"id": self.id, "titulo": self.titulo, "total": self.total,
                "hechos": self.hechos, "actual": self.actual, "estado": self.estado,
                "carpeta": self.carpeta, "generados": list(self.generados),
                "fallidos": list(self.fallidos), "error": self.error,
                "volver": self.volver}


class Registro:
    def __init__(self):
        self._trabajos: dict[int, Trabajo] = {}
        self._cerrojo = threading.Lock()
        self._contador = itertools.count(1)

    def en_curso(self) -> Trabajo | None:
        return next((t for t in self._trabajos.values() if t.estado == "corriendo"), None)

    def obtener(self, ident: int) -> Trabajo | None:
        return self._trabajos.get(ident)

    def iniciar(self, titulo: str, total: int, carpeta: str, tarea,
                sincrono: bool = False, volver: str = "") -> Trabajo:
        with self._cerrojo:
            if self.en_curso():
                raise RuntimeError("Ya hay una generación en curso. Esperá a que termine "
                                   "o cancelala antes de empezar otra.")
            t = Trabajo(next(self._contador), titulo, total, carpeta, volver)
            self._trabajos[t.id] = t
            for viejo in sorted(self._trabajos)[:-20]:   # no acumular historial
                del self._trabajos[viejo]

        def correr():
            try:
                tarea(t)
            except Exception as e:  # noqa: BLE001 - se muestra en pantalla, no se pierde
                t.estado, t.error = "error", str(e) or e.__class__.__name__
                return
            t.estado = "cancelado" if t.cancelado else "terminado"

        if sincrono:
            correr()
        else:
            threading.Thread(target=correr, daemon=True).start()
        return t
