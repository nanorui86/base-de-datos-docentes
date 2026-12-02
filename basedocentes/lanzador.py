"""Arranque de la app: configuración, respaldo al abrir, servidor único en red local y navegador."""
import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

from . import db, respaldo, version as app_version

CAIDO_DESPUES_DE = 600   # segundos sin latido (.lock heredado)
LATIDO = 60
PUERTO_DEFECTO = 5842
ARCHIVO_SERVIDOR = ".servidor.json"
LATIDO_SERVIDOR = 30
SERVIDOR_RECIENTE = 120  # 2 minutos: latido reciente pero /salud no responde => probable Firewall
POR_DEFECTO = {"salida": "Documentos", "respaldos": "respaldos",
               "plantillas": "plantillas_usuario", "listas": "Listas guardadas",
               "carpeta_firmas": "", "puerto": PUERTO_DEFECTO}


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
    try:
        puerto_cfg = int(cfg.get("puerto") or PUERTO_DEFECTO)
        if not (1024 <= puerto_cfg <= 65535):
            puerto_cfg = PUERTO_DEFECTO
    except (TypeError, ValueError):
        puerto_cfg = PUERTO_DEFECTO
    cfg["puerto"] = puerto_cfg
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


def _preguntar_inaccesible(info: dict) -> str:
    """Aviso cuando otra PC tiene la app abierta pero no responde /salud (probable Firewall).
    Devuelve 'reintentar', 'forzar' o 'cancelar'."""
    pc = info.get("pc") or info.get("host") or "otra PC"
    url = info.get("url_host") or info.get("url") or ""
    texto = (
        f"La app ya está abierta en la PC «{pc}» ({url}), pero esta PC no pudo "
        "conectarse por la red local.\n\n"
        f"Revisá en «{pc}» que se haya aceptado «Permitir acceso» (en redes privadas) "
        "si apareció el cartel del Firewall de Windows.\n\n"
        f"• Sí: volver a intentar conectarse a «{pc}»\n"
        f"• No: abrir igualmente desde esta PC (solo si sabés que «{pc}» ya se cerró)\n"
        "• Cancelar: cerrar este aviso"
    )
    try:
        # 0x23 = MB_YESNOCANCEL (0x3) | MB_ICONQUESTION (0x20)
        resp = ctypes.windll.user32.MessageBoxW(0, texto, "Base de docentes", 0x23)
        if resp == 6:  # IDYES
            return "reintentar"
        if resp == 7:  # IDNO
            return "forzar"
        return "cancelar"
    except (AttributeError, OSError):
        print(f"Base de docentes: {texto}")
        return "cancelar"


def _puerto_libre(host: str = "127.0.0.1") -> int:
    with socket.socket() as s:
        s.bind((host, 0))
        return s.getsockname()[1]


def elegir_puerto(preferido: int = PUERTO_DEFECTO, host: str = "0.0.0.0") -> int:
    """Usa el puerto preferido si está disponible; si está ocupado, busca uno libre."""
    try:
        p = int(preferido)
    except (TypeError, ValueError):
        p = PUERTO_DEFECTO
    if 1024 <= p <= 65535:
        try:
            with socket.socket() as s:
                s.bind((host, p))
                return p
        except OSError:
            pass
    return _puerto_libre(host)


def obtener_ip_lan() -> str:
    """Detecta la IP local de red (LAN) sin enviar tráfico externo ni requerir internet."""
    for destino in (("10.255.255.255", 1), ("192.0.2.1", 80)):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(destino)
                ip = s.getsockname()[0]
                if ip and not ip.startswith("127."):
                    return ip
        except OSError:
            continue
    try:
        for fam, _, _, _, sockaddr in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if fam == socket.AF_INET:
                ip = sockaddr[0]
                if ip and not ip.startswith("127."):
                    return ip
    except OSError:
        pass
    return "127.0.0.1"


def obtener_ips_locales() -> set[str]:
    """Devuelve todas las IPs locales/LAN conocidas de esta PC."""
    ips = {"127.0.0.1", "localhost", "::1"}
    lan = obtener_ip_lan()
    if lan:
        ips.add(lan)
    try:
        for _, _, _, _, sockaddr in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if sockaddr and sockaddr[0]:
                ips.add(sockaddr[0])
    except OSError:
        pass
    return ips


# ---------- Servidor único en red local (.servidor.json) ----------
def ruta_servidor(carpeta: str) -> str:
    return os.path.join(carpeta, ARCHIVO_SERVIDOR)


def leer_servidor(carpeta: str) -> dict | None:
    try:
        with open(ruta_servidor(carpeta), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _escribir_json_atomico(ruta: str, datos: dict) -> None:
    tmp = f"{ruta}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp, ruta)
    except OSError:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        with open(ruta, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)


def escribir_servidor(carpeta: str, ip: str, puerto: int,
                      host: str | None = None, pid: int | None = None) -> dict:
    pc = host or socket.gethostname()
    ip_efectiva = ip or "127.0.0.1"
    datos = {
        "url": f"http://{ip_efectiva}:{puerto}/",
        "url_host": f"http://{pc}:{puerto}/",
        "ip": ip_efectiva,
        "host": pc,
        "pc": pc,
        "puerto": int(puerto),
        "pid": int(os.getpid() if pid is None else pid),
        "ts": time.time(),
        "version": app_version.VERSION,
    }
    _escribir_json_atomico(ruta_servidor(carpeta), datos)
    return datos


def renovar_servidor(carpeta: str, pid: int | None = None, host: str | None = None) -> bool:
    """Actualiza el latido en `.servidor.json`. False si otra PC reemplazó el servidor."""
    yo_host = host or socket.gethostname()
    yo_pid = os.getpid() if pid is None else pid
    actual = leer_servidor(carpeta)
    if not actual or actual.get("host") != yo_host or actual.get("pid") != yo_pid:
        return False
    actual["ts"] = time.time()
    try:
        _escribir_json_atomico(ruta_servidor(carpeta), actual)
    except OSError:
        return False
    return True


def liberar_servidor(carpeta: str, pid: int | None = None, host: str | None = None) -> None:
    yo_host = host or socket.gethostname()
    yo_pid = os.getpid() if pid is None else pid
    actual = leer_servidor(carpeta)
    if actual and actual.get("host") == yo_host and actual.get("pid") == yo_pid:
        try:
            os.remove(ruta_servidor(carpeta))
        except OSError:
            pass


def consultar_salud(url_base: str, timeout: float = 2.0) -> dict | None:
    """Consulta GET <url_base>/salud ignorando proxies de Windows. Devuelve el JSON o None."""
    if not url_base:
        return None
    objetivo = url_base.rstrip("/") + "/salud"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(objetivo, headers={"Accept": "application/json"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            datos = json.loads(resp.read().decode("utf-8"))
        if isinstance(datos, dict) and datos.get("ok") is True:
            return datos
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    return None


def _candidatas_url(info: dict, mi_host: str) -> list[str]:
    puerto = info.get("puerto") or info.get("port")
    candidatas: list[str] = []
    if info.get("host") == mi_host and puerto:
        candidatas.append(f"http://127.0.0.1:{puerto}/")
    for u in (info.get("url"), info.get("url_host")):
        if u and u not in candidatas:
            candidatas.append(u)
    ip = info.get("ip")
    host = info.get("host") or info.get("pc")
    if ip and puerto:
        u_ip = f"http://{ip}:{puerto}/"
        if u_ip not in candidatas:
            candidatas.append(u_ip)
    if host and puerto:
        u_h = f"http://{host}:{puerto}/"
        if u_h not in candidatas:
            candidatas.append(u_h)
    return candidatas


def descubrir_servidor_activo(carpeta: str, timeout: float = 2.0) -> tuple[str, dict | None]:
    """Inspecciona `.servidor.json` en la carpeta compartida y devuelve:
      - ('activo', info_con_url_activa) si un servidor ya responde `/salud`
      - ('inaccesible', info) si otra PC tiene latido reciente (< 2 min) pero no responde
      - ('caido', info) si el registro existe pero caducó o el proceso local ya murió
      - ('ninguno', None) si no hay servidor registrado
    """
    ruta = ruta_servidor(carpeta)
    if not os.path.exists(ruta):
        return "ninguno", None
    info = leer_servidor(carpeta)
    ahora = time.time()
    try:
        ant_mtime = max(0.0, ahora - os.path.getmtime(ruta))
    except OSError:
        ant_mtime = float(SERVIDOR_RECIENTE)
    if info is None:
        return ("inaccesible", {"host": "otra PC", "pc": "otra PC"}) if ant_mtime < 5 else ("caido", None)

    ts = info.get("ts")
    if isinstance(ts, (int, float)):
        ant_ts = max(0.0, ahora - float(ts))
        antiguedad = max(ant_mtime, ant_ts)
    else:
        antiguedad = ant_mtime

    mi_host = socket.gethostname()
    urls = _candidatas_url(info, mi_host)
    if antiguedad < CAIDO_DESPUES_DE:
        t_consulta = timeout if antiguedad < SERVIDOR_RECIENTE else min(timeout, 1.0)
        for u in urls:
            salud = consultar_salud(u, timeout=t_consulta)
            if salud is not None:
                return "activo", {**info, "url_activa": u, "salud": salud}

    if info.get("host") == mi_host:
        pid = int(info.get("pid") or 0)
        if not pid or not _pid_vivo(pid):
            return "caido", info
    if antiguedad < SERVIDOR_RECIENTE:
        return "inaccesible", info
    return "caido", info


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
    """Detecta cuándo se cerraron todas las pestañas (locales y remotas) para apagar el
    servidor y liberar el archivo de estado automáticamente."""

    def __init__(self, ahora=None) -> None:
        self._lock = threading.Lock()
        t0 = time.monotonic() if ahora is None else ahora
        self.inicio = t0
        self.ultima_actividad = t0
        self.pestanas: dict[str, float] = {}
        self.clientes_por_tab: dict[str, str] = {}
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

    def pulso(self, tab_id: str, ahora=None, cliente: str = "127.0.0.1") -> None:
        t = time.monotonic() if ahora is None else ahora
        clave = (tab_id or "default")[:64]
        with self._lock:
            self.pestanas[clave] = t
            self.clientes_por_tab[clave] = (cliente or "127.0.0.1")[:64]
            self.tuvo_pestana = True
            self.vacio_desde = None
            self.ultima_actividad = t

    def cerrar_pestana(self, tab_id: str, ahora=None) -> None:
        t = time.monotonic() if ahora is None else ahora
        clave = (tab_id or "default")[:64]
        with self._lock:
            self.pestanas.pop(clave, None)
            self.clientes_por_tab.pop(clave, None)
            if not self.pestanas and self.tuvo_pestana:
                self.vacio_desde = t

    def clientes_remotos_activos(self, ahora=None, ventana: float = 120.0) -> list[str]:
        """IPs de otras PCs que enviaron pulso dentro de los últimos `ventana` segundos."""
        t = time.monotonic() if ahora is None else ahora
        remotos: set[str] = set()
        with self._lock:
            for clave, ts in self.pestanas.items():
                if (t - ts) <= ventana:
                    cli = (self.clientes_por_tab.get(clave) or "").strip()
                    if cli and cli not in ("127.0.0.1", "::1", "localhost"):
                        remotos.add(cli)
        return sorted(remotos)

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
                self.clientes_por_tab.pop(k, None)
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

    # 1) Si ya hay un servidor activo en red local, abrir Chrome directo sin tocar docentes.db
    forzar_local = False
    while True:
        estado, info = descubrir_servidor_activo(base)
        if estado == "activo" and info:
            abrir_navegador(info["url_activa"])
            return
        if estado == "inaccesible" and info:
            eleccion = _preguntar_inaccesible(info)
            if eleccion == "reintentar":
                continue
            if eleccion == "forzar":
                forzar_local = True
                break
            return
        break

    # 2) Ningún servidor activo: preparar configuración, elegir puerto y levantar servidor LAN
    cfg = preparar(base, respaldar=False)
    if forzar_local:
        for ruta_vieja in (ruta_servidor(base), _ruta_lock(base)):
            try:
                if os.path.exists(ruta_vieja):
                    os.remove(ruta_vieja)
            except OSError:
                pass
    else:
        # Limpiar .servidor.json caído si existía
        try:
            if os.path.exists(ruta_servidor(base)):
                os.remove(ruta_servidor(base))
        except OSError:
            pass

    puerto = elegir_puerto(cfg.get("puerto", PUERTO_DEFECTO), host="0.0.0.0")
    ocupado = tomar_lock(base, puerto)
    if ocupado:
        previo = leer_lock(base) or {}
        if previo.get("host") == socket.gethostname() and previo.get("port"):
            abrir_navegador(f"http://127.0.0.1:{previo['port']}/")
        else:
            _aviso("Base de docentes",
                   f"La base está abierta desde una versión anterior de la app ({ocupado}). "
                   "Actualizá esa PC a la nueva versión o esperá a que la cierren.")
        return

    pc = socket.gethostname()
    ip_lan = obtener_ip_lan()
    try:
        respaldar(cfg)  # recién ahora: esta PC va a alojar el servidor
        app = crear_app(cfg["ruta_db"], cfg)
        monitor = MonitorActividad()
        app.config["MONITOR"] = monitor
        app.config["PUERTO"] = puerto
        app.config["PC_ANFITRIONA"] = pc
        app.config["IP_LAN"] = ip_lan
        app.config["URL_RED"] = f"http://{pc}:{puerto}/"
        app.config["URL_RED_IP"] = f"http://{ip_lan}:{puerto}/"
        app.config["HOSTS_PERMITIDOS"] = obtener_ips_locales() | {pc.lower(), socket.getfqdn().lower()}
        servidor = make_server("0.0.0.0", puerto, app, threaded=True)
        escribir_servidor(base, ip=ip_lan, puerto=puerto, host=pc)
    except Exception:
        liberar_servidor(base)
        liberar_lock(base)
        raise

    cerrado = threading.Event()

    def apagar():
        if not cerrado.is_set():
            cerrado.set()
            threading.Thread(target=servidor.shutdown, daemon=True).start()

    app.config["APAGAR"] = apagar

    def latido():
        while not cerrado.wait(LATIDO_SERVIDOR):
            ok_srv = renovar_servidor(base)
            ok_lock = renovar_lock(base)
            if not ok_srv and not ok_lock:
                _aviso("Base de docentes",
                       "Otra PC asumió el servidor de la base mientras esta estuvo pausada. "
                       "Para no pisar cambios, esta copia se cierra ahora.")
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
        liberar_servidor(base)
        liberar_lock(base)


if __name__ == "__main__":
    main()
