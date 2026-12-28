import { useEffect, useRef, useState, type ReactNode } from 'react';
import type { PlantillaMeta } from '../types';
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
  const stageRef = useRef<HTMLDivElement | null>(null);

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

      {/* Bloque inferior 1x2: Sello + Firma y pie con tamaño y posición configurables */}
      {(() => {
        if (!props.selloImgUrl && !props.firmaImgUrl && !pie.trim()) return null;
        const selloTam = Number(meta.sello_tamano) || 125;
        const firmaTam = Number(meta.firma_tamano) || 115;
        const selloPos = meta.sello_posicion || 'balanceado';
        const selloDesp = Number(meta.sello_desplazamiento) || 0;
        const factorEsc = studioMode ? 1 : 0.88;
        const selloMaxW = Math.round(104 * (selloTam / 100) * factorEsc);
        const selloMaxH = Math.round(82 * (selloTam / 100) * factorEsc);
        const firmaMaxW = Math.round(122 * (firmaTam / 100) * factorEsc);
        const firmaMaxH = Math.round(58 * (firmaTam / 100) * factorEsc);
        const offsetPx = Math.round(selloDesp * (studioMode ? 2.86 : 2.3));

        const esJuntosDer = selloPos === 'juntos_derecha';
        const esInvertidos = selloPos === 'invertidos';
        const esIzq = selloPos === 'izquierda';

        const selloAlign: 'left' | 'center' | 'right' = esIzq
          ? 'left'
          : esJuntosDer
            ? 'right'
            : 'center';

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
            {props.selloImgUrl && (
              <img
                src={props.selloImgUrl}
                alt="Sello de la escuela"
                style={{
                  maxWidth: selloMaxW,
                  maxHeight: selloMaxH,
                  objectFit: 'contain',
                  transform: offsetPx ? `translateX(${offsetPx}px)` : undefined,
                  transition: 'transform .1s ease',
                }}
              />
            )}
          </div>
        );

        const firmaCol = (
          <div style={{ width: esJuntosDer ? '46%' : '48%', textAlign: 'center' }}>
            {props.firmaImgUrl ? (
              <img
                src={props.firmaImgUrl}
                alt="Firma"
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
