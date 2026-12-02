"""Acceso a Microsoft Word por COM, con instancia propia, lock global y reintentos.

DispatchEx abre un Word aparte: nunca toca ni cierra el que el usuario tenga abierto.
Un threading.Lock() global serializa las conversiones cuando varias PCs emiten PDFs
o convierten archivos .doc casi al mismo tiempo.
"""
import os
import threading
import time

_LOCK_WORD = threading.Lock()


def con_documento(ruta: str, accion, intentos: int = 3):
    """Abre `ruta` en modo lectura, llama accion(doc) y devuelve su resultado."""
    import pythoncom
    import pywintypes
    import win32com.client
    with _LOCK_WORD:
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


def a_docx(ruta_doc: str, salida_docx: str) -> str:
    """Convierte un documento Word viejo (.doc) a .docx usando Microsoft Word local."""
    destino = os.path.abspath(salida_docx)
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    con_documento(ruta_doc, lambda d: d.SaveAs2(destino, 16))  # wdFormatXMLDocument
    return destino


class SesionWord:
    """Mantiene una única instancia invisible de Word abierta durante un lote de conversiones
    a PDF (evita abrir y cerrar Word por cada archivo) serializada con el lock global."""

    def __init__(self) -> None:
        self._word = None
        self._com_init = False
        self._lock_tomado = False

    def __enter__(self):
        return self

    def _asegurar(self):
        if self._word is not None:
            return self._word
        import pythoncom
        import win32com.client
        if not self._lock_tomado:
            _LOCK_WORD.acquire()
            self._lock_tomado = True
        try:
            pythoncom.CoInitialize()
            self._com_init = True
            w = win32com.client.DispatchEx("Word.Application")
            w.Visible = False
            w.DisplayAlerts = 0
            w.AutomationSecurity = 3  # sin macros
            self._word = w
            return w
        except Exception:
            self._cerrar_word()
            raise

    def _cerrar_word(self) -> None:
        try:
            if self._word is not None:
                try:
                    self._word.Quit()
                except Exception:  # noqa: BLE001
                    pass
                self._word = None
            if self._com_init:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:  # noqa: BLE001
                    pass
                self._com_init = False
        finally:
            if self._lock_tomado:
                self._lock_tomado = False
                _LOCK_WORD.release()

    def exportar_pdf(self, docx: str, pdf: str | None = None, intentos: int = 3) -> str:
        import pywintypes
        destino = pdf or (os.path.splitext(os.path.abspath(docx))[0] + ".pdf")
        for intento in range(intentos):
            doc = None
            try:
                w = self._asegurar()
                doc = w.Documents.Open(os.path.abspath(docx), ReadOnly=True)
                doc.ExportAsFixedFormat(os.path.abspath(destino), 17)  # wdExportFormatPDF
                return destino
            except pywintypes.com_error:
                self._cerrar_word()
                if intento == intentos - 1:
                    raise
                time.sleep(1.5)
            finally:
                if doc is not None:
                    try:
                        doc.Close(False)
                    except Exception:  # noqa: BLE001
                        pass
        return destino

    def __exit__(self, _exc_type, _exc, _tb):
        self._cerrar_word()
        return False

