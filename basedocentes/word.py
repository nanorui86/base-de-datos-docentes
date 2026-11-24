"""Acceso a Microsoft Word por COM, con instancia propia y reintentos.

DispatchEx abre un Word aparte: nunca toca ni cierra el que el usuario tenga abierto.
"""
import os
import time


def con_documento(ruta: str, accion, intentos: int = 3):
    """Abre `ruta` en modo lectura, llama accion(doc) y devuelve su resultado."""
    import pythoncom
    import pywintypes
    import win32com.client
    for intento in range(intentos):
        pythoncom.CoInitialize()
        word = win32com.client.DispatchEx("Word.Application")
        doc = None
        try:
            word.Visible = False
            word.DisplayAlerts = 0
            word.AutomationSecurity = 3  # msoAutomationSecurityForceDisable: sin macros
            doc = word.Documents.Open(os.path.abspath(ruta), ReadOnly=True)
            return accion(doc)
        except pywintypes.com_error:
            if intento == intentos - 1:
                raise
            time.sleep(2)
        finally:
            try:
                if doc is not None:
                    doc.Close(False)
                word.Quit()
            except pywintypes.com_error:
                pass
            doc = word = None
            pythoncom.CoUninitialize()
