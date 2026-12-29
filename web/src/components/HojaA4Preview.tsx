import { useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react';
import type { FormatoConstancia, PlantillaMeta } from '../types';
import {
  escaparHtml,
  parsearBloqueCuerpo,
  parsearEstilosLinea,
  reemplazarMarcadores,
  renderLineaHtml,
} from '../lib/constancias';

interface HojaA4PreviewProps {
  meta: Required<PlantillaMeta>;
  ctx: Record<string, string>;
  headerImgUrl?: string;
  footerImgUrl?: string;
  selloImgUrl?: string;
  firmaImgUrl?: string;
  etiqueta?: string;
  /** Modo Estudio: barra de zoom (Hoja entera / 100%) + auto-escalado en panel fijo */
  studioMode?: boolean;
  /** Permite mostrar/ocultar resaltado celeste sobre datos automáticos {{ ... }} */
  mostrarResaltadoToggle?: boolean;
  /** Controles extra en la barra superior de la vista previa (ej. selectores de sello/firma) */
  toolbarExtra?: ReactNode;
  /** Si se pasa, habilita arrastrar y redimensionar el sello y la firma directamente con el mouse */
  onAjustarFormato?: (patch: Partial<FormatoConstancia>) => void;
}

const POS_PX = { pegado: 10, normal: 28, medio: 52, centrado: 84 } as const;
const ESP_PX = { compacto: 20, normal: 42, amplio: 78 } as const;
const POS_PX_STUDIO = { pegado: 16, normal: 42, medio: 76, centrado: 122 } as const;
const ESP_PX_STUDIO = { compacto: 26, normal: 56, amplio: 104 } as const;

const A4_W = 560;
const A4_H = 792;

function renderLineaConResaltado(lineaRaw: string, ctx: Record<string, string>): string {
  return parsearEstilosLinea(lineaRaw)
    .map((r) => {
      const partes = r.texto.split(/(\{\{\s*[a-zA-Z0-9_]+\s*\}\})/g);
      let html = partes
        .map((parte) => {
          const m = parte.match(/^\{\{\s*([a-zA-Z0-9_]+)\s*\}\}$/);
          if (!m) return escaparHtml(parte);
          const clave = m[1];
          const val = ctx[clave] !== undefined ? ctx[clave] : '';
          if (!val) {
            return `<span class="var-hl" title="Dato automático: ${escaparHtml(clave)}">[${escaparHtml(clave)}]</span>`;
          }
          const inner = renderLineaHtml(val);
          return `<span class="var-hl" title="Dato automático: ${escaparHtml(clave)}">${inner}</span>`;
        })
        .join('');
      if (r.negrita) html = `<strong>${html}</strong>`;
      if (r.cursiva) html = `<em>${html}</em>`;
      if (r.subrayado) html = `<u>${html}</u>`;
      return html;
    })
    .join('');
}

export function HojaA4Preview(props: HojaA4PreviewProps) {
  const { meta, ctx, studioMode = false } = props;
  const [zoom, setZoom] = useState<'fit' | '100'>('fit');
  const [resaltarDatos, setResaltarDatos] = useState(Boolean(props.mostrarResaltadoToggle));
  const [scale, setScale] = useState(1);
  const [dragActivo, setDragActivo] = useState<string | null>(null);
  const [dragInfo, setDragInfo] = useState('');
  const stageRef = useRef<HTMLDivElement | null>(null);

  const pxPerMm = (studioMode ? A4_W : 480) / 210;
  const escalaEfectiva = studioMode ? scale : 1;

  function iniciarInteraccion(
    modo: 'move-sello' | 'resize-sello' | 'move-firma' | 'resize-firma',
    e: ReactPointerEvent
  ) {
    if (!props.onAjustarFormato) return;
    e.preventDefault();
    e.stopPropagation();

    const startX = e.clientX;
    const startY = e.clientY;
    const iniSelloX = Number(meta.sello_desplazamiento) || 0;
    const iniSelloY = Number(meta.sello_desplazamiento_y) || 0;
    const iniFirmaX = Number(meta.firma_desplazamiento_x) || 0;
    const iniFirmaY = Number(meta.firma_desplazamiento_y) || 0;
    const iniSelloTam = Number(meta.sello_tamano) || 125;
    const iniFirmaTam = Number(meta.firma_tamano) || 115;

    setDragActivo(modo);

    const clamp = (v: number, min: number, max: number) => Math.max(min, Math.min(max, v));

    const onMove = (ev: PointerEvent) => {
      const dxSheet = (ev.clientX - startX) / escalaEfectiva;
      const dySheet = (ev.clientY - startY) / escalaEfectiva;
      const dxMm = Math.round(dxSheet / pxPerMm);
      const dyMm = Math.round(dySheet / pxPerMm);

      if (modo === 'move-sello') {
        const nx = clamp(iniSelloX + dxMm, -90, 120);
        const ny = clamp(iniSelloY + dyMm, -170, 80);
        props.onAjustarFormato?.({ sello_desplazamiento: nx, sello_desplazamiento_y: ny });
        setDragInfo(`Sello: ${nx >= 0 ? `+${nx}` : nx} mm · ${ny >= 0 ? `+${ny}` : ny} mm`);
      } else if (modo === 'move-firma') {
        const nx = clamp(iniFirmaX + dxMm, -120, 90);
        const ny = clamp(iniFirmaY + dyMm, -170, 80);
        props.onAjustarFormato?.({ firma_desplazamiento_x: nx, firma_desplazamiento_y: ny });
        setDragInfo(`Firma: ${nx >= 0 ? `+${nx}` : nx} mm · ${ny >= 0 ? `+${ny}` : ny} mm`);
      } else if (modo === 'resize-sello') {
        const delta = Math.round((Math.max(dxSheet, dySheet) / 104) * 100);
        const nt = clamp(iniSelloTam + delta, 50, 220);
        props.onAjustarFormato?.({ sello_tamano: nt });
        setDragInfo(`Tamaño sello: ${nt}%`);
      } else if (modo === 'resize-firma') {
        const delta = Math.round((Math.max(dxSheet, dySheet) / 122) * 100);
        const nt = clamp(iniFirmaTam + delta, 50, 220);
        props.onAjustarFormato?.({ firma_tamano: nt });
        setDragInfo(`Tamaño firma: ${nt}%`);
      }
    };

    const onUp = () => {
      setDragActivo(null);
      setDragInfo('');
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  }

  useEffect(() => {
    if (!studioMode) return;
    const el = stageRef.current;
    if (!el) return;

    const recalcular = () => {
      if (zoom === '100') {
        setScale(1);
        return;
      }
      const availW = Math.max(240, el.clientWidth - 36);
      const availH = Math.max(280, el.clientHeight - 34);
      const s = Math.min(1, availW / A4_W, availH / A4_H);
      setScale(Math.max(0.45, Number(s.toFixed(3))));
    };

    recalcular();
    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(recalcular);
      ro.observe(el);
      return () => ro.disconnect();
    }
    window.addEventListener('resize', recalcular);
    return () => window.removeEventListener('resize', recalcular);
  }, [studioMode, zoom]);

  const titulo = reemplazarMarcadores(meta.titulo || '', ctx);
  const cuerpoRaw = meta.cuerpo || '';
  const cuerpoResuelto = reemplazarMarcadores(cuerpoRaw, ctx);
  const pie = reemplazarMarcadores(meta.pie_firma ?? '{{ pie_firma }}', ctx);

  const align =
    meta.alineacion === 'izquierda'
      ? 'left'
      : meta.alineacion === 'centrado'
        ? 'center'
        : 'justify';

  const topSpace = studioMode
    ? POS_PX_STUDIO[meta.posicion_vertical || 'normal'] || 30
    : POS_PX[meta.posicion_vertical || 'normal'] || 22;
  const firmaSpace = studioMode
    ? ESP_PX_STUDIO[meta.espacio_firma || 'normal'] || 42
    : ESP_PX[meta.espacio_firma || 'normal'] || 30;

  const fuenteFactor = studioMode ? 1.04 : 0.96;

  const bloques = (resaltarDatos && props.mostrarResaltadoToggle ? cuerpoRaw : cuerpoResuelto).split(/\n{2,}/);

  const contenidoHoja = (
    <div
      className={studioMode ? 'ed-a4-sheet' : 'paper-sheet'}
      style={{
        fontFamily: `'${meta.fuente}', sans-serif`,
        fontSize: `${Math.max(10, Math.min(17, (meta.tamano_cuerpo || 12) * fuenteFactor))}px`,
        lineHeight: meta.interlineado || 1.35,
      }}
    >
      {/* Membrete superior */}
      {props.headerImgUrl ? (
        <div style={{ marginBottom: 6 }}>
          <img
            src={props.headerImgUrl}
            alt="Membrete"
            style={{ width: '100%', maxHeight: studioMode ? 82 : 74, objectFit: 'contain', margin: '0 auto' }}
          />
        </div>
      ) : meta.membrete === 'texto' ? (
        <div style={{ textAlign: 'center', borderBottom: '1.5px solid #1E293B', paddingBottom: 8 }}>
          {meta.membrete_l1 && (
            <div style={{ fontWeight: 700, fontSize: 14 }}>
              {reemplazarMarcadores(meta.membrete_l1, ctx)}
            </div>
          )}
          {meta.membrete_l2 && (
            <div style={{ fontSize: 10.5, color: '#475569' }}>
              {reemplazarMarcadores(meta.membrete_l2, ctx)}
            </div>
          )}
          {meta.membrete_l3 && (
            <div style={{ fontSize: 10.5, color: '#475569' }}>
              {reemplazarMarcadores(meta.membrete_l3, ctx)}
            </div>
          )}
        </div>
      ) : null}

      {/* Título + Cuerpo */}
      <div style={{ marginTop: topSpace, textAlign: align }}>
        {titulo.trim() && (
          <div
            style={{
              textAlign: 'center',
              marginBottom: studioMode ? 20 : 16,
              fontSize: `${Math.max(13, (meta.tamano_titulo || 16) * fuenteFactor)}px`,
              fontWeight: meta.titulo_negrita !== false ? 700 : 400,
              fontStyle: meta.titulo_cursiva ? 'italic' : 'normal',
              textDecoration: meta.titulo_subrayado !== false ? 'underline' : 'none',
            }}
          >
            {titulo}
          </div>
        )}

        {bloques.map((bloque, i) => {
          const parsed = parsearBloqueCuerpo(bloque, align);
          if (parsed.tipo === 'espacio') {
            return <div key={i} style={{ height: studioMode ? 22 : 16 }} />;
          }
          if (parsed.tipo === 'firmas') {
            return (
              <div
                key={i}
                style={{
                  display: 'flex',
                  justifyContent: 'space-around',
                  alignItems: 'flex-end',
                  gap: 24,
                  margin: studioMode ? '22px 0 8px' : '16px 0 6px',
                  textAlign: 'center',
                }}
              >
                {parsed.columnas.map((col, ci) => (
                  <div
                    key={ci}
                    style={{ flex: 1, textAlign: 'center' }}
                    dangerouslySetInnerHTML={{
                      __html:
                        resaltarDatos && props.mostrarResaltadoToggle
                          ? renderLineaConResaltado(col, ctx)
                          : renderLineaHtml(col),
                    }}
                  />
                ))}
              </div>
            );
          }
          return (
            <p
              key={i}
              style={{ margin: '0 0 11px', textAlign: parsed.align }}
              dangerouslySetInnerHTML={{
                __html: parsed.contenido
                  .split('\n')
                  .map((linea) =>
                    resaltarDatos && props.mostrarResaltadoToggle
                      ? renderLineaConResaltado(linea, ctx)
                      : renderLineaHtml(linea)
                  )
                  .join('<br/>'),
              }}
            />
          );
        })}
      </div>

      {/* Bloque inferior 1x2: Sello + Firma y pie con edición directa por mouse */}
      {(() => {
        if (!props.selloImgUrl && !props.firmaImgUrl && !pie.trim()) return null;
        const editable = Boolean(props.onAjustarFormato);
        const selloTam = Number(meta.sello_tamano) || 125;
        const firmaTam = Number(meta.firma_tamano) || 115;
        const selloPos = meta.sello_posicion || 'balanceado';
        const selloDespX = Number(meta.sello_desplazamiento) || 0;
        const selloDespY = Number(meta.sello_desplazamiento_y) || 0;
        const firmaDespX = Number(meta.firma_desplazamiento_x) || 0;
        const firmaDespY = Number(meta.firma_desplazamiento_y) || 0;
        const factorEsc = studioMode ? 1 : 0.88;
        const selloMaxW = Math.round(104 * (selloTam / 100) * factorEsc);
        const selloMaxH = Math.round(82 * (selloTam / 100) * factorEsc);
        const firmaMaxW = Math.round(122 * (firmaTam / 100) * factorEsc);
        const firmaMaxH = Math.round(58 * (firmaTam / 100) * factorEsc);
        const selloTx = Math.round(selloDespX * pxPerMm);
        const selloTy = Math.round(selloDespY * pxPerMm);
        const firmaTx = Math.round(firmaDespX * pxPerMm);
        const firmaTy = Math.round(firmaDespY * pxPerMm);

        const esJuntosDer = selloPos === 'juntos_derecha';
        const esInvertidos = selloPos === 'invertidos';
        const esIzq = selloPos === 'izquierda';

        const selloAlign: 'left' | 'center' | 'right' = esIzq
          ? 'left'
          : esJuntosDer
            ? 'right'
            : 'center';

        const selloImg = props.selloImgUrl ? (
          <img
            src={props.selloImgUrl}
            alt="Sello de la escuela"
            draggable={false}
            style={{
              maxWidth: selloMaxW,
              maxHeight: selloMaxH,
              objectFit: 'contain',
              display: 'block',
            }}
          />
        ) : null;

        const selloCol = (
          <div
            style={{
              width: esJuntosDer ? 'auto' : '48%',
              textAlign: selloAlign,
              display: 'flex',
              justifyContent:
                selloAlign === 'left'
                  ? 'flex-start'
                  : selloAlign === 'right'
                    ? 'flex-end'
                    : 'center',
              alignItems: 'flex-end',
            }}
          >
            {selloImg &&
              (editable ? (
                <div
                  className={`drag-box ${dragActivo?.endsWith('sello') ? 'dragging' : ''}`}
                  style={{
                    transform: selloTx || selloTy ? `translate(${selloTx}px, ${selloTy}px)` : undefined,
                  }}
                  title="Arrastrá el sello para ubicarlo en la hoja"
                  onPointerDown={(e) => iniciarInteraccion('move-sello', e)}
                >
                  <span className="drag-tag">Sello · arrastrá</span>
                  {selloImg}
                  <span
                    className="drag-resize"
                    title="Arrastrá para agrandar o achicar el sello"
                    onPointerDown={(e) => iniciarInteraccion('resize-sello', e)}
                  />
                </div>
              ) : (
                <div
                  style={{
                    transform: selloTx || selloTy ? `translate(${selloTx}px, ${selloTy}px)` : undefined,
                  }}
                >
                  {selloImg}
                </div>
              ))}
          </div>
        );

        const hayFirmaOPie = Boolean(props.firmaImgUrl || pie.trim());
        const firmaInner = (
          <>
            {props.firmaImgUrl ? (
              <img
                src={props.firmaImgUrl}
                alt="Firma"
                draggable={false}
                style={{
                  maxWidth: firmaMaxW,
                  maxHeight: firmaMaxH,
                  objectFit: 'contain',
                  margin: '0 auto 4px',
                }}
              />
            ) : (
              <div style={{ height: 34 }} />
            )}
            {pie.trim() && (
              <div
                style={{
                  borderTop: '1px solid #334155',
                  paddingTop: 4,
                  fontSize: 11,
                  fontWeight: 600,
                  lineHeight: 1.32,
                  whiteSpace: 'pre-line',
                  textAlign: 'center',
                }}
              >
                {pie.trim()}
              </div>
            )}
          </>
        );

        const firmaCol = (
          <div style={{ width: esJuntosDer ? '46%' : '48%', textAlign: 'center' }}>
            {hayFirmaOPie &&
              (editable ? (
                <div
                  className={`drag-box ${dragActivo?.endsWith('firma') ? 'dragging' : ''}`}
                  style={{
                    display: 'block',
                    transform: firmaTx || firmaTy ? `translate(${firmaTx}px, ${firmaTy}px)` : undefined,
                  }}
                  title="Arrastrá la firma para ubicarla en la hoja"
                  onPointerDown={(e) => iniciarInteraccion('move-firma', e)}
                >
                  <span className="drag-tag">Firma · arrastrá</span>
                  {firmaInner}
                  {props.firmaImgUrl && (
                    <span
                      className="drag-resize"
                      title="Arrastrá para agrandar o achicar la firma"
                      onPointerDown={(e) => iniciarInteraccion('resize-firma', e)}
                    />
                  )}
                </div>
              ) : (
                <div
                  style={{
                    transform: firmaTx || firmaTy ? `translate(${firmaTx}px, ${firmaTy}px)` : undefined,
                  }}
                >
                  {firmaInner}
                </div>
              ))}
          </div>
        );

        return (
          <div
            style={{
              marginTop: firmaSpace,
              display: 'flex',
              flexDirection: esInvertidos ? 'row-reverse' : 'row',
              alignItems: 'flex-end',
              justifyContent: esJuntosDer ? 'flex-end' : 'space-between',
              gap: esJuntosDer ? 20 : 16,
            }}
          >
            {selloCol}
            {firmaCol}
          </div>
        );
      })()}

      {/* Pie institucional siempre anclado al borde inferior de la hoja A4 */}
      {props.footerImgUrl && (
        <div style={{ marginTop: 'auto', paddingTop: 18 }}>
          <img
            src={props.footerImgUrl}
            alt="Pie de página"
            style={{ width: '100%', maxHeight: 46, objectFit: 'contain', margin: '0 auto' }}
          />
        </div>
      )}
    </div>
  );

  if (studioMode) {
    const scaledMarginBottom = zoom === 'fit' ? -Math.round(A4_H * (1 - scale)) : 0;
    const hayMovibles = Boolean(props.onAjustarFormato && (props.selloImgUrl || props.firmaImgUrl || pie.trim()));
    const hayDesplazamiento = Boolean(
      (Number(meta.sello_desplazamiento) || 0) !== 0 ||
        (Number(meta.sello_desplazamiento_y) || 0) !== 0 ||
        (Number(meta.firma_desplazamiento_x) || 0) !== 0 ||
        (Number(meta.firma_desplazamiento_y) || 0) !== 0
    );
    return (
      <div className="ed-studio-preview">
        <div className="ed-preview-bar">
          <div className="row" style={{ gap: 8 }}>
            <span className="badge b-ok">{props.etiqueta || 'Vista previa A4 en vivo'}</span>
            {props.mostrarResaltadoToggle && (
              <label className="check-inline" style={{ fontSize: 11.5 }}>
                <input
                  type="checkbox"
                  checked={resaltarDatos}
                  onChange={(e) => setResaltarDatos(e.target.checked)}
                />
                Resaltar datos
              </label>
            )}
            {dragInfo ? (
              <span className="drag-hint-pill" style={{ color: 'var(--primary)', fontWeight: 700 }}>
                {dragInfo}
              </span>
            ) : hayMovibles ? (
              <span className="drag-hint-pill" title="Hacé clic y arrastrá el sello o la firma sobre la hoja; desde la esquina cambiás el tamaño">
                Arrastrá sello/firma
              </span>
            ) : null}
            {hayMovibles && hayDesplazamiento && (
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                style={{ padding: '2px 7px', fontSize: 11 }}
                onClick={() =>
                  props.onAjustarFormato?.({
                    sello_desplazamiento: 0,
                    sello_desplazamiento_y: 0,
                    firma_desplazamiento_x: 0,
                    firma_desplazamiento_y: 0,
                  })
                }
                title="Volver el sello y la firma a su ubicación centrada"
              >
                Centrar
              </button>
            )}
            {props.toolbarExtra}
          </div>
          <div className="fmt-bar" title="Zoom de la hoja A4">
            <button
              type="button"
              className={`fmt-btn ${zoom === 'fit' ? 'on' : ''}`}
              onClick={() => setZoom('fit')}
            >
              Hoja entera
            </button>
            <button
              type="button"
              className={`fmt-btn ${zoom === '100' ? 'on' : ''}`}
              onClick={() => setZoom('100')}
            >
              100%
            </button>
          </div>
        </div>

        <div className="ed-preview-stage" ref={stageRef}>
          <div
            className="ed-a4-wrap"
            style={{
              transform: `scale(${scale})`,
              marginBottom: scaledMarginBottom,
            }}
          >
            {contenidoHoja}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="paper-frame">
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
        <span className="sub">
          <strong>{props.etiqueta || 'Vista previa A4 en vivo'}</strong>
        </span>
        <span className="badge b-ok">Hoja A4</span>
      </div>
      {contenidoHoja}
    </div>
  );
}
