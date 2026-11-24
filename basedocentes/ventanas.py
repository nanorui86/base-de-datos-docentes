"""Abrir una carpeta en el Explorador de Windows y traerla al frente.

Windows no deja que un programa que está en segundo plano (como esta app, mientras el
navegador tiene el foco) ponga una ventana al frente: solo la hace titilar en la barra de
tareas. Para evitarlo se restaura la ventana, se simula una pulsación de Alt (que habilita
el cambio de primer plano) y se acopla la entrada al hilo de la ventana activa.
"""
import os
import subprocess
import time

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.BringWindowToTop.argtypes = [wintypes.HWND]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    _user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]

_SW_RESTORE, _VK_ALT, _KEYUP = 9, 0x12, 0x0002


def ventanas_del_explorador() -> list[tuple[int, str]]:
    """(identificador, título) de las ventanas de carpetas abiertas."""
    encontradas: list[tuple[int, str]] = []

    @_ENUM
    def ver(hwnd, _):
        if _user32.IsWindowVisible(hwnd):
            clase = ctypes.create_unicode_buffer(64)
            _user32.GetClassNameW(hwnd, clase, 64)
            if clase.value == "CabinetWClass":
                titulo = ctypes.create_unicode_buffer(512)
                _user32.GetWindowTextW(hwnd, titulo, 512)
                encontradas.append((hwnd, titulo.value))
        return True

    _user32.EnumWindows(ver, 0)
    return encontradas


def titulo_en_primer_plano() -> str:
    hwnd = _user32.GetForegroundWindow()
    titulo = ctypes.create_unicode_buffer(512)
    _user32.GetWindowTextW(hwnd, titulo, 512)
    return titulo.value


def traer_al_frente(hwnd: int) -> bool:
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, _SW_RESTORE)
    activa = _user32.GetForegroundWindow()
    hilo_activa = _user32.GetWindowThreadProcessId(activa, None) if activa else 0
    hilo_propio = _kernel32.GetCurrentThreadId()
    _user32.keybd_event(_VK_ALT, 0, 0, 0)          # Alt: habilita el cambio de ventana
    _user32.keybd_event(_VK_ALT, 0, _KEYUP, 0)
    acoplado = bool(hilo_activa) and hilo_activa != hilo_propio and \
        _user32.AttachThreadInput(hilo_propio, hilo_activa, True)
    try:
        _user32.BringWindowToTop(hwnd)
        return bool(_user32.SetForegroundWindow(hwnd))
    finally:
        if acoplado:
            _user32.AttachThreadInput(hilo_propio, hilo_activa, False)


def abrir_carpeta(ruta: str, espera: float = 4.0) -> bool:
    """Abre la carpeta y la deja al frente. Devuelve False si no encontró la ventana."""
    subprocess.Popen(["explorer.exe", ruta])
    nombre = (os.path.basename(ruta.rstrip("\\/")) or ruta).lower()
    limite = time.time() + espera
    while time.time() < limite:
        time.sleep(0.15)
        for hwnd, titulo in ventanas_del_explorador():
            if titulo.lower() == nombre:
                time.sleep(0.2)
                return traer_al_frente(hwnd)
    return False
