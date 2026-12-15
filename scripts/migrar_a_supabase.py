"""Migración única e idempotente desde SQLite local (`docentes.db` + carpetas de
plantillas/membretes/sellos/firmas) hacia Supabase (esquema `docentes` + Storage `docentes-assets`).

Uso (desde PowerShell en la PC que tiene acceso a `docentes.db`):
  $env:SUPABASE_URL = "https://flkrrpiiigwtzpowqxjr.supabase.co"
  $env:SUPABASE_SERVICE_KEY = "sb_secret_..."  # o service_role JWT
  python scripts/migrar_a_supabase.py --db "RUTA\\A\\docentes.db" --plantillas "RUTA\\A\\plantillas_usuario" --firmas "RUTA\\A\\firmas"

Notas de seguridad:
- No modifica ni borra `docentes.db` (solo lectura).
- Es idempotente (usa upsert por ID/PK): si se corta, se puede volver a correr sin duplicar.
- Soporta tanto claves `sb_secret_...` como JWT `eyJ...`.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def _headers(service_key: str, schema: str = "docentes", extra: dict | None = None) -> dict:
    h = {
        "apikey": service_key,
        "Content-Type": "application/json",
        "Accept-Profile": schema,
        "Content-Profile": schema,
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    if service_key.startswith("eyJ"):
        h["Authorization"] = f"Bearer {service_key}"
    if extra:
        h.update(extra)
    return h


def _post_json(url: str, headers: dict, payload) -> None:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} en {url}: {body[:500]}") from None


def _upsert_lotes(base_url: str, key: str, tabla: str, filas: list[dict],
                  on_conflict: str | None = None, tam: int = 200) -> int:
    if not filas:
        return 0
    url = f"{base_url.rstrip('/')}/rest/v1/{tabla}"
    if on_conflict:
        url += f"?on_conflict={urllib.parse.quote(on_conflict)}"
    headers = _headers(key)
    for i in range(0, len(filas), tam):
        _post_json(url, headers, filas[i:i + tam])
    return len(filas)


def _subir_storage(base_url: str, key: str, ruta_remota: str, datos: bytes, mime: str) -> None:
    url = f"{base_url.rstrip('/')}/storage/v1/object/docentes-assets/{urllib.parse.quote(ruta_remota)}"
    h = {
        "apikey": key,
        "Content-Type": mime,
        "x-upsert": "true",
    }
    if key.startswith("eyJ"):
        h["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, data=datos, headers=h, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Error subiendo {ruta_remota} (HTTP {e.code}): {body[:300]}") from None


def _leer_filas(con: sqlite3.Connection, sql: str) -> list[dict]:
    try:
        return [dict(r) for r in con.execute(sql).fetchall()]
    except sqlite3.OperationalError:
        return []


def migrar(ruta_db: str, base_url: str, key: str,
           carpeta_plantillas: str | None = None,
           carpeta_firmas: str | None = None) -> dict:
    if not os.path.isfile(ruta_db):
        raise FileNotFoundError(f"No existe la base SQLite: {ruta_db}")

    con = sqlite3.connect(f"file:{ruta_db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    resumen: dict[str, int] = {}

    try:
        # 1. Instituciones
        inst = _leer_filas(con, "SELECT * FROM institucion ORDER BY id")
        for r in inst:
            r.setdefault("sello", "")
            r["actualizado_por"] = "migracion"
        resumen["instituciones"] = _upsert_lotes(base_url, key, "instituciones", inst, "id")

        # 2. Docentes
        docs = _leer_filas(con, "SELECT * FROM docente ORDER BY id")
        for r in docs:
            r["en_listas"] = bool(r.get("en_listas", 1))
            r["dni"] = (r.get("dni") or "").strip() or None
            for k in ("tratamiento", "cohorte", "email", "telefono", "telefono2", "cargo", "turno", "observaciones", "busqueda"):
                r[k] = r.get(k) or ""
            r["actualizado_por"] = "migracion"
        resumen["docentes"] = _upsert_lotes(base_url, key, "docentes", docs, "id")

        # 3. Períodos
        pers = _leer_filas(con, "SELECT * FROM periodo ORDER BY id")
        for r in pers:
            r["hasta_desconocida"] = bool(r.get("hasta_desconocida", 0))
            r["motivo"] = r.get("motivo") or ""
            r["actualizado_por"] = "migracion"
        resumen["periodos"] = _upsert_lotes(base_url, key, "periodos", pers, "id")

        # 4. Campos y valores extra
        ce = _leer_filas(con, "SELECT * FROM campo_extra ORDER BY id")
        resumen["campos_extra"] = _upsert_lotes(base_url, key, "campos_extra", ce, "id")
        ve = _leer_filas(con, "SELECT * FROM valor_extra")
        for r in ve:
            r["valor"] = r.get("valor") or ""
        resumen["valores_extra"] = _upsert_lotes(base_url, key, "valores_extra", ve, "docente_id,campo_id")

        # 5. Eventos y asistencias
        ev = _leer_filas(con, "SELECT * FROM evento ORDER BY id")
        for r in ev:
            r["actualizado_por"] = "migracion"
        resumen["eventos"] = _upsert_lotes(base_url, key, "eventos", ev, "id")
        asis = _leer_filas(con, "SELECT * FROM asistencia")
        resumen["asistencias"] = _upsert_lotes(base_url, key, "asistencias", asis, "evento_id,docente_id")

        # 6. Horas planta
        ha = _leer_filas(con, "SELECT * FROM hs_anio ORDER BY anio")
        for r in ha:
            r["actualizado_por"] = "migracion"
        resumen["hs_anios"] = _upsert_lotes(base_url, key, "hs_anios", ha, "anio")

        hf = _leer_filas(con, "SELECT * FROM hs_fila ORDER BY id")
        for r in hf:
            for k in ("sub_1", "sub_2", "nosub_1", "nosub_2", "fuera", "nota"):
                r[k] = r.get(k) or ""
            r["actualizado_por"] = "migracion"
        resumen["hs_filas"] = _upsert_lotes(base_url, key, "hs_filas", hf, "id")

        # 7. Constancias generales
        cg_rows = _leer_filas(con, "SELECT * FROM constancia_general ORDER BY id")
        cg_out = []
        for r in cg_rows:
            cg_out.append({
                "id": r["id"],
                "emitida_en": r.get("emitida_en") or "2026-01-01T00:00:00Z",
                "fecha": r.get("fecha") or "",
                "tratamiento": r.get("tratamiento") or "",
                "nombre_completo": r.get("nombre_completo") or "",
                "dni": r.get("dni") or "",
                "vinculo": r.get("vinculo") or "",
                "alumno": r.get("alumno") or "",
                "curso": r.get("curso") or "",
                "motivo": r.get("motivo") or "",
                "localidad": r.get("localidad") or "Villa Ballester",
                "destinatario": r.get("destinatario") or "quien corresponda",
                "formato": r.get("formato") or "pdf",
                "firma": r.get("firma") or "",
                "sello": r.get("sello") or "",
                "pie_firma": r.get("pie_firma") or "",
                "emitida_por": "migracion",
            })
        resumen["constancias_generales"] = _upsert_lotes(base_url, key, "constancias_generales", cg_out, "id")

        # 8. Plantillas (leyendo .docx.json cuando exista)
        pl_rows = _leer_filas(con, "SELECT * FROM plantilla ORDER BY id")
        pl_out = []
        for r in pl_rows:
            meta = {}
            editable = False
            if carpeta_plantillas and r.get("archivo"):
                meta_path = Path(carpeta_plantillas) / f"{r['archivo']}.json"
                if meta_path.is_file():
                    try:
                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        editable = True
                    except ValueError:
                        meta = {}
            uso = meta.get("uso", "jornada")
            if uso not in ("laboral", "jornada", "general"):
                uso = "laboral"
            pl_out.append({
                "id": r["id"],
                "nombre": r["nombre"],
                "uso": uso,
                "predeterminada_para": r.get("predeterminada_para") or "",
                "editable": editable,
                "meta": meta,
                "actualizado_por": "migracion",
            })
        resumen["plantillas"] = _upsert_lotes(base_url, key, "plantillas", pl_out, "id")

        # 9. Assets en Storage (membretes propios, sellos propios y firmas)
        assets_rows = []
        if carpeta_plantillas:
            dir_mem = Path(carpeta_plantillas) / "membretes"
            if dir_mem.is_dir():
                for meta_f in sorted(dir_mem.glob("*.json")):
                    try:
                        info = json.loads(meta_f.read_text(encoding="utf-8"))
                    except ValueError:
                        continue
                    mid = info.get("id") or meta_f.stem
                    hdr = info.get("header") or ""
                    ftr = info.get("footer") or ""
                    if not hdr or not (dir_mem / hdr).is_file():
                        continue
                    mime_h = mimetypes.guess_type(hdr)[0] or "image/png"
                    sp_h = f"membretes/{hdr}"
                    _subir_storage(base_url, key, sp_h, (dir_mem / hdr).read_bytes(), mime_h)
                    sp_f = ""
                    if ftr and (dir_mem / ftr).is_file():
                        mime_f = mimetypes.guess_type(ftr)[0] or "image/png"
                        sp_f = f"membretes/{ftr}"
                        _subir_storage(base_url, key, sp_f, (dir_mem / ftr).read_bytes(), mime_f)
                    assets_rows.append({
                        "id": mid,
                        "tipo": "membrete",
                        "nombre": info.get("nombre") or mid,
                        "storage_path": sp_h,
                        "footer_storage_path": sp_f,
                        "mime": mime_h,
                        "actualizado_por": "migracion",
                    })

            dir_sel = Path(carpeta_plantillas) / "sellos"
            if dir_sel.is_dir():
                for meta_f in sorted(dir_sel.glob("*.json")):
                    try:
                        info = json.loads(meta_f.read_text(encoding="utf-8"))
                    except ValueError:
                        continue
                    sid = info.get("id") or meta_f.stem
                    arch = info.get("archivo") or ""
                    if not arch or not (dir_sel / arch).is_file():
                        continue
                    mime_s = mimetypes.guess_type(arch)[0] or "image/png"
                    sp_s = f"sellos/{arch}"
                    _subir_storage(base_url, key, sp_s, (dir_sel / arch).read_bytes(), mime_s)
                    assets_rows.append({
                        "id": sid,
                        "tipo": "sello",
                        "nombre": info.get("nombre") or sid,
                        "storage_path": sp_s,
                        "footer_storage_path": "",
                        "mime": mime_s,
                        "actualizado_por": "migracion",
                    })

        if carpeta_firmas and Path(carpeta_firmas).is_dir():
            for img in sorted(Path(carpeta_firmas).iterdir()):
                if img.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                    continue
                mime_f = mimetypes.guess_type(img.name)[0] or "image/png"
                sp_f = f"firmas/{img.name}"
                _subir_storage(base_url, key, sp_f, img.read_bytes(), mime_f)
                assets_rows.append({
                    "id": f"firma_{img.stem.lower().replace(' ', '_')}",
                    "tipo": "firma",
                    "nombre": img.stem,
                    "storage_path": sp_f,
                    "footer_storage_path": "",
                    "mime": mime_f,
                    "actualizado_por": "migracion",
                })

        resumen["assets"] = _upsert_lotes(base_url, key, "assets", assets_rows, "id")

        # 10. Sincronizar secuencias IDENTITY
        _post_json(f"{base_url.rstrip('/')}/rest/v1/rpc/sync_sequences", _headers(key), {})
    finally:
        con.close()

    return resumen


def main() -> int:
    parser = argparse.ArgumentParser(description="Migrar docentes.db local a Supabase (esquema docentes).")
    parser.add_argument("--db", required=True, help="Ruta a docentes.db")
    parser.add_argument("--plantillas", default="", help="Carpeta plantillas_usuario (opcional)")
    parser.add_argument("--firmas", default="", help="Carpeta de firmas PNG/JPG (opcional)")
    parser.add_argument("--url", default=os.environ.get("SUPABASE_URL", "https://flkrrpiiigwtzpowqxjr.supabase.co"))
    parser.add_argument("--key", default=os.environ.get("SUPABASE_SERVICE_KEY", ""))
    args = parser.parse_args()

    if not args.key:
        print("ERROR: Definí SUPABASE_SERVICE_KEY o pasala con --key.", file=sys.stderr)
        return 1

    resumen = migrar(args.db, args.url, args.key, args.plantillas or None, args.firmas or None)
    print("MIGRACIÓN COMPLETADA:", json.dumps(resumen, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
