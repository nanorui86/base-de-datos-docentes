"""Arranque de la app: configuración, respaldo al abrir, bloqueo de doble uso y navegador."""
import ctypes
import json
import os
import shutil
import socket
import subprocess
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


def resolver_carpeta_base(dir_exe: str) -> str:
    """Devuelve la carpeta de datos (`docentes.db`, `.lock`, `config.json`).
    - Si junto al .exe existe `ubicacion.txt` (creado por el instalador), usa esa ruta
      (ideal para instalar el programa local en cada PC y compartir una sola base en red).
    - Si no existe `ubicacion.txt`, usa la propia carpeta del .exe (modo portátil)."""
    marca = os.path.join(dir_exe, "ubicacion.txt")
    if not os.path.exists(marca):
        return dir_exe
    try:
        with open(marca, encoding="utf-8-sig") as f:
            lineas = [ln.strip().strip('"') for ln in f if ln.strip() and not ln.strip().startswith("#")]
    except OSError as e:
        raise RuntimeError(
            f"No se pudo leer «ubicacion.txt». Detalle: {e}") from None
    if not lineas:
        return dir_exe
    ruta = os.path.expandvars(lineas[0])
    if not os.path.isabs(ruta):
        ruta = os.path.normpath(os.path.join(dir_exe, ruta))
    try:
        os.makedirs(ruta, exist_ok=True)
    except OSError as e:
        raise RuntimeError(
            f"No se pudo acceder a la carpeta de datos «{ruta}». "
            "Revisá que la red esté conectada y que la carpeta compartida esté disponible. "
            f"Detalle: {e}") from None
    return ruta


def carpeta_base() -> str:
    """Junto al .exe (o en la ruta de `ubicacion.txt` si fue instalado); en desarrollo,
    una carpeta local ignorada por git."""
    if getattr(sys, "frozen", False):
        return resolver_carpeta_base(os.path.dirname(sys.executable))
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


def _puerto_activo(puerto: int) -> bool:
    """True si el servidor local de BaseDocentes responde en 127.0.0.1:puerto."""
    if not puerto:
        return False
    try:
        with socket.create_connection(("127.0.0.1", int(puerto)), timeout=0.35):
            return True
    except OSError:
        return False


def tomar_lock(carpeta: str, puerto: int = 0) -> str | None:
    """None si la tomó; si no, un texto que dice quién la tiene abierta."""
    ruta, yo = _ruta_lock(carpeta), socket.gethostname()
    if os.path.exists(ruta):
        actual = leer_lock(carpeta)
        try:
            antiguedad = time.time() - os.path.getmtime(ruta)
        except OSError:
            antiguedad = CAIDO_DESPUES_DE
        if actual is None:
            # Archivo .lock vacío o dañado tras un corte brusco / reinicio forzado
            if antiguedad < 5:
                return "la app se está abriendo en otra PC en este momento"
            try:
                os.remove(ruta)
            except OSError:
                pass
        else:
            vigente = antiguedad < CAIDO_DESPUES_DE
            if vigente:
                if actual.get("host") != yo:
                    return f"la app está abierta en la PC {actual.get('host')}"
                pid_prev = actual.get("pid", 0)
                if pid_prev == os.getpid():
                    return f"la app ya está abierta en esta PC ({yo})"
                puerto_prev = actual.get("port", 0)
                vivo = _pid_vivo(pid_prev) and (
                    _puerto_activo(puerto_prev) if puerto_prev else True)
                if vivo:
                    return f"la app ya está abierta en esta PC ({yo})"
            try:
                os.remove(ruta)  # bloqueo caído o PID reutilizado tras reinicio: se retoma
            except OSError:
                pass
    try:  # creación exclusiva: si dos PCs arrancan a la vez, solo una gana
        fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return "la app se está abriendo en otra PC en este momento"
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"host": yo, "pid": os.getpid(), "port": puerto}, f)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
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


def _buscar_chrome_registro() -> str | None:
    """Consulta App Paths del registro de Windows para ubicar chrome.exe sin fallar."""
    try:
        import winreg
    except ImportError:
        return None
    subclave = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe"
    for raiz in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(raiz, subclave) as clave:
                ruta, _ = winreg.QueryValueEx(clave, "")
            if isinstance(ruta, str):
                ruta = os.path.expandvars(ruta.strip().strip('"'))
                if ruta and os.path.isfile(ruta):
                    return ruta
        except OSError:
            continue
    return None


def buscar_chrome() -> str | None:
    """Devuelve la ruta de Google Chrome si está instalado en esta PC, o None."""
    candidatos: list[str] = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(var)
        if base:
            candidatos.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    for ruta in candidatos:
        if os.path.isfile(ruta):
            return ruta
    for nombre in ("chrome", "google-chrome"):
        encontrado = shutil.which(nombre)
        if encontrado and os.path.isfile(encontrado):
            return encontrado
    return _buscar_chrome_registro()


def abrir_navegador(url: str) -> str:
    """Abre la URL en Google Chrome si está disponible; si no, usa el navegador predeterminado."""
    chrome = buscar_chrome()
    if chrome:
        kwargs: dict = {
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            subprocess.Popen([chrome, url], **kwargs)
            return "chrome"
        except OSError:
            pass
    webbrowser.open(url)
    return "predeterminado"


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


class MonitorActividad:
    """Detecta cuándo se cerraron todas las pestañas del navegador para apagar la app
    y liberar el archivo .lock automáticamente sin depender del botón «Cerrar la app»."""

    def __init__(self, ahora=None) -> None:
        self._lock = threading.Lock()
        t0 = time.monotonic() if ahora is None else ahora
        self.inicio = t0
        self.ultima_actividad = t0
        self.pestanas: dict[str, float] = {}
        self.tuvo_pestana = False
        self.vacio_desde: float | None = None
        self.peticiones_activas = 0

    def entrar_peticion(self, ahora=None) -> None:
        t = time.monotonic() if ahora is None else ahora
        with self._lock:
            self.peticiones_activas += 1
            self.ultima_actividad = t

    def salir_peticion(self, ahora=None) -> None:
        t = time.monotonic() if ahora is None else ahora
        with self._lock:
            self.peticiones_activas = max(0, self.peticiones_activas - 1)
            self.ultima_actividad = t

    def pulso(self, tab_id: str, ahora=None) -> None:
        t = time.monotonic() if ahora is None else ahora
        clave = (tab_id or "default")[:64]
        with self._lock:
            self.pestanas[clave] = t
            self.tuvo_pestana = True
            self.vacio_desde = None
            self.ultima_actividad = t

    def cerrar_pestana(self, tab_id: str, ahora=None) -> None:
        t = time.monotonic() if ahora is None else ahora
        clave = (tab_id or "default")[:64]
        with self._lock:
            self.pestanas.pop(clave, None)
            if not self.pestanas and self.tuvo_pestana:
                self.vacio_desde = t

    def debe_cerrar(self, ahora=None, hay_trabajo: bool = False,
                    espera_cierre: float = 10.0, espera_inactivo: float = 180.0,
                    gracia_inicio: float = 45.0) -> bool:
        t = time.monotonic() if ahora is None else ahora
        with self._lock:
            if hay_trabajo or self.peticiones_activas > 0:
                return False
            expiradas = [k for k, ts in self.pestanas.items() if (t - ts) > espera_inactivo]
            for k in expiradas:
                del self.pestanas[k]
            if not self.tuvo_pestana:
                return (t - self.inicio) >= max(gracia_inicio, espera_inactivo)
            if self.pestanas:
                return False
            if self.vacio_desde is not None:
                return (t - self.vacio_desde) >= espera_cierre and (t - self.ultima_actividad) >= espera_cierre
            return (t - self.ultima_actividad) >= espera_inactivo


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
            abrir_navegador(f"http://127.0.0.1:{previo['port']}/")  # ya estaba abierta
        else:
            _aviso("Base de docentes",
                   f"No se puede abrir porque {ocupado}. Para no pisar cambios, esperá "
                   "a que la cierren. Si fue un cierre brusco, probá de nuevo en 10 minutos.")
        return
    try:
        respaldar(cfg)  # recién ahora: la app se va a abrir de verdad
        app = crear_app(cfg["ruta_db"], cfg)
        monitor = MonitorActividad()
        app.config["MONITOR"] = monitor
        app.config["PUERTO"] = puerto
        servidor = make_server("127.0.0.1", puerto, app, threaded=True)
    except Exception:
        liberar_lock(base)
        raise
    cerrado = threading.Event()

    def apagar():
        if not cerrado.is_set():
            cerrado.set()
            threading.Thread(target=servidor.shutdown, daemon=True).start()

    app.config["APAGAR"] = apagar

    def latido():
        while not cerrado.wait(LATIDO):
            if not renovar_lock(base):  # otra PC tomó el bloqueo: no seguir escribiendo
                _aviso("Base de docentes",
                       "Otra PC abrió la base mientras esta estaba detenida. Para no "
                       "pisar cambios, esta copia se cierra ahora.")
                apagar()
                return

    def vigilar_pestanas():
        while not cerrado.wait(2.0):
            hay_trab = app.config["TRABAJOS"].en_curso() is not None
            if monitor.debe_cerrar(hay_trabajo=hay_trab):
                apagar()
                return

    threading.Thread(target=latido, daemon=True).start()
    threading.Thread(target=vigilar_pestanas, daemon=True).start()
    threading.Timer(0.8, abrir_navegador, args=[f"http://127.0.0.1:{puerto}/"]).start()
    try:
        servidor.serve_forever()
    finally:
        cerrado.set()
        liberar_lock(base)


if __name__ == "__main__":
    main()
