"""Arranque de la app: configuración, respaldo al abrir, bloqueo de doble uso y navegador."""
import ctypes
import json
import os
import socket
import sys
import threading
import time
import webbrowser

from . import db, respaldo

CAIDO_DESPUES_DE = 600   # segundos sin latido: se considera que esa copia se cerró mal
LATIDO = 60
POR_DEFECTO = {"salida": "Documentos", "respaldos": "respaldos",
               "plantillas": "plantillas_usuario", "listas": "Listas guardadas",
               "carpeta_firmas": ""}


def carpeta_base() -> str:
    """Junto al .exe; en desarrollo, una carpeta local ignorada por git."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "datos_locales")
    os.makedirs(base, exist_ok=True)
    return base


def preparar(base: str, respaldar: bool = True) -> dict:
    """Lee (o crea) config.json y crea las carpetas. Con respaldar=True hace la copia
    del día (el arranque real la hace recién cuando consiguió abrir la app)."""
    ruta_cfg = os.path.join(base, "config.json")
    if os.path.exists(ruta_cfg):
        try:
            with open(ruta_cfg, encoding="utf-8") as f:
                guardado = json.load(f)
        except ValueError as e:
            raise RuntimeError(
                "No se pudo leer config.json: revisá que las barras de las rutas estén "
                f"dobles (\\) y las comillas completas. Detalle: {e}") from None
    else:
        guardado = {}
        with open(ruta_cfg, "w", encoding="utf-8") as f:
            json.dump(POR_DEFECTO, f, ensure_ascii=False, indent=2)
    cfg = {**POR_DEFECTO, **guardado}
    for clave in ("salida", "respaldos", "plantillas", "listas"):
        cfg[clave] = os.path.join(base, cfg[clave])  # una ruta absoluta se respeta tal cual
        try:
            os.makedirs(cfg[clave], exist_ok=True)
        except OSError as e:
            raise RuntimeError(
                f"No se pudo acceder a la carpeta «{cfg[clave]}». Revisá que exista y que "
                f"tengas permiso (¿está conectada la carpeta de red?). Detalle: {e}") from None
    cfg["base"] = base
    cfg["ruta_db"] = os.path.join(base, "docentes.db")
    if os.path.exists(cfg["ruta_db"]):
        estado = respaldo.diagnostico(cfg["ruta_db"])
        if estado == "bloqueada":
            raise RuntimeError(
                "La base de docentes está en uso por otra persona o programa en este "
                "momento. No se modificó nada: probá de nuevo en unos minutos.")
        if estado == "danada":
            raise RuntimeError(
                "La base de docentes está dañada. No se modificó nada: restaurá un "
                "respaldo de la carpeta «respaldos».")
        if respaldar:
            respaldo.hacer(cfg["ruta_db"], cfg["respaldos"])
    else:
        db.conectar(cfg["ruta_db"]).close()
    return cfg


def respaldar(cfg: dict) -> None:
    """Copia del día (se llama solo cuando la app se pudo abrir)."""
    if os.path.exists(cfg["ruta_db"]):
        respaldo.hacer(cfg["ruta_db"], cfg["respaldos"])


# ---------- Bloqueo: una sola persona edita a la vez ----------
def _ruta_lock(carpeta: str) -> str:
    return os.path.join(carpeta, ".lock")


def _pid_vivo(pid: int) -> bool:
    """Ojo: os.kill(pid, 0) en Windows TERMINA el proceso; por eso se usa la API de Windows."""
    try:
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        codigo = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(codigo))
        k.CloseHandle(h)
        return codigo.value == 259  # STILL_ACTIVE
    except (AttributeError, OSError):
        return True


def leer_lock(carpeta: str) -> dict | None:
    try:
        with open(_ruta_lock(carpeta), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def tomar_lock(carpeta: str, puerto: int = 0) -> str | None:
    """None si la tomó; si no, un texto que dice quién la tiene abierta."""
    ruta, yo = _ruta_lock(carpeta), socket.gethostname()
    actual = leer_lock(carpeta)
    if actual and os.path.exists(ruta):
        vigente = time.time() - os.path.getmtime(ruta) < CAIDO_DESPUES_DE
        if vigente:
            if actual.get("host") != yo:
                return f"la app está abierta en la PC {actual.get('host')}"
            if actual.get("pid") == os.getpid() or _pid_vivo(actual.get("pid", 0)):
                return f"la app ya está abierta en esta PC ({yo})"
        try:
            os.remove(ruta)  # bloqueo caído: se retoma
        except OSError:
            pass
    try:  # creación exclusiva: si dos PCs arrancan a la vez, solo una gana
        fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return "la app se está abriendo en otra PC en este momento"
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"host": yo, "pid": os.getpid(), "port": puerto}, f)
    return None


def renovar_lock(carpeta: str) -> bool:
    """Renueva el latido. False si el bloqueo ya no es de esta copia (otra PC lo tomó)."""
    actual = leer_lock(carpeta)
    if not actual or actual.get("host") != socket.gethostname()             or actual.get("pid") != os.getpid():
        return False
    try:
        os.utime(_ruta_lock(carpeta))
    except OSError:
        return False
    return True


def liberar_lock(carpeta: str) -> None:
    actual = leer_lock(carpeta)
    if actual and actual.get("host") == socket.gethostname() \
            and actual.get("pid") == os.getpid():
        try:
            os.remove(_ruta_lock(carpeta))
        except OSError:
            pass


def _aviso(titulo: str, texto: str) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, texto, titulo, 0x40)
    except (AttributeError, OSError):
        print(f"{titulo}: {texto}")


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    """Punto de entrada del .exe. Cualquier error se muestra en un cartel en castellano:
    el programa no tiene consola y, si no, se cerraría sin decir nada."""
    try:
        _arrancar()
    except RuntimeError as e:
        _aviso("Base de docentes", str(e))
    except Exception as e:  # noqa: BLE001
        _aviso("Base de docentes",
               f"No se pudo abrir la app ({type(e).__name__}: {e}). Si pasa de nuevo, "
               "avisá a quien mantiene la base.")


def _arrancar() -> None:
    from werkzeug.serving import make_server

    from .web.app import crear_app
    base = carpeta_base()
    cfg = preparar(base, respaldar=False)
    puerto = _puerto_libre()
    ocupado = tomar_lock(base, puerto)
    if ocupado:
        previo = leer_lock(base) or {}
        if previo.get("host") == socket.gethostname() and previo.get("port"):
            webbrowser.open(f"http://127.0.0.1:{previo['port']}/")  # ya estaba abierta
        else:
            _aviso("Base de docentes",
                   f"No se puede abrir porque {ocupado}. Para no pisar cambios, esperá "
                   "a que la cierren. Si fue un cierre brusco, probá de nuevo en 10 minutos.")
        return
    try:
        respaldar(cfg)  # recién ahora: la app se va a abrir de verdad
        app = crear_app(cfg["ruta_db"], cfg)
        app.config["PUERTO"] = puerto
        servidor = make_server("127.0.0.1", puerto, app, threaded=True)
    except Exception:
        liberar_lock(base)
        raise
    apagar = lambda: threading.Thread(target=servidor.shutdown).start()  # noqa: E731
    app.config["APAGAR"] = apagar

    def latido():
        while True:
            time.sleep(LATIDO)
            if not renovar_lock(base):  # otra PC tomó el bloqueo: no seguir escribiendo
                _aviso("Base de docentes",
                       "Otra PC abrió la base mientras esta estaba detenida. Para no "
                       "pisar cambios, esta copia se cierra ahora.")
                apagar()
                return

    threading.Thread(target=latido, daemon=True).start()
    threading.Timer(0.8, webbrowser.open, args=[f"http://127.0.0.1:{puerto}/"]).start()
    try:
        servidor.serve_forever()
    finally:
        liberar_lock(base)


if __name__ == "__main__":
    main()
