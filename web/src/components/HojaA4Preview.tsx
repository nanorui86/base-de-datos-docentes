import type { PlantillaMeta } from '../types';
import { reemplazarMarcadores, renderLineaHtml } from '../lib/constancias';

interface HojaA4PreviewProps {
  meta: Required<PlantillaMeta>;
  ctx: Record<string, string>;
  headerImgUrl?: string;
  footerImgUrl?: string;
  selloImgUrl?: string;
  firmaImgUrl?: string;
  etiqueta?: string;
}

const POS_PX = { pegado: 8, normal: 22, medio: 40, centrado: 68 } as const;
const ESP_PX = { compacto: 16, normal: 30, amplio: 52 } as const;

export function HojaA4Preview(props: HojaA4PreviewProps) {
  const { meta, ctx } = props;
  const titulo = reemplazarMarcadores(meta.titulo || '', ctx);
  const cuerpo = reemplazarMarcadores(meta.cuerpo || '', ctx);
  const pie = reemplazarMarcadores(meta.pie_firma || '{{ pie_firma }}', ctx);

  const align =
    meta.alineacion === 'izquierda'
      ? 'left'
      : meta.alineacion === 'centrado'
        ? 'center'
        : 'justify';
  const topSpace = POS_PX[meta.posicion_vertical || 'normal'] || 22;
  const firmaSpace = ESP_PX[meta.espacio_firma || 'normal'] || 30;

  return (
    <div className="paper-frame">
      <div className="row" style={{ justifyContent: 'space-between', marginBottom: 10 }}>
        <span className="sub">
          <strong>{props.etiqueta || 'Vista previa A4 en vivo'}</strong>
        </span>
        <span className="badge b-ok">Hoja A4</span>
      </div>

      <div
        className="paper-sheet"
        style={{
          fontFamily: `'${meta.fuente}', sans-serif`,
          fontSize: `${Math.max(10, Math.min(16, (meta.tamano_cuerpo || 12) * 0.96))}px`,
          lineHeight: meta.interlineado || 1.35,
        }}
      >
        {/* Membrete superior */}
        {props.headerImgUrl ? (
          <div style={{ marginBottom: 6 }}>
            <img
              src={props.headerImgUrl}
              alt="Membrete"
              style={{ width: '100%', maxHeight: 74, objectFit: 'contain', margin: '0 auto' }}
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
                marginBottom: 16,
                fontSize: `${Math.max(13, (meta.tamano_titulo || 16) * 0.96)}px`,
                fontWeight: meta.titulo_negrita !== false ? 700 : 400,
                fontStyle: meta.titulo_cursiva ? 'italic' : 'normal',
                textDecoration: meta.titulo_subrayado !== false ? 'underline' : 'none',
              }}
            >
              {titulo}
            </div>
          )}

          {cuerpo.split(/\n{2,}/).map((bloque, i) => (
            <p
              key={i}
              style={{ margin: '0 0 10px' }}
              dangerouslySetInnerHTML={{
                __html: bloque.split('\n').map(renderLineaHtml).join('<br/>'),
              }}
            />
          ))}
        </div>

        {/* Bloque inferior 1x2: Sello a la izquierda + Firma y pie a la derecha */}
        <div
          style={{
            marginTop: 'auto',
            paddingTop: firmaSpace,
            display: 'flex',
            alignItems: 'flex-end',
            justifyContent: 'space-between',
            gap: 16,
          }}
        >
          <div style={{ width: '44%', textAlign: 'left' }}>
            {props.selloImgUrl && (
              <img
                src={props.selloImgUrl}
                alt="Sello de la escuela"
                style={{ maxWidth: 96, maxHeight: 74, objectFit: 'contain' }}
              />
            )}
          </div>
          <div style={{ width: '48%', textAlign: 'center' }}>
            {props.firmaImgUrl ? (
              <img
                src={props.firmaImgUrl}
                alt="Firma"
                style={{ maxWidth: 118, maxHeight: 54, objectFit: 'contain', margin: '0 auto 4px' }}
              />
            ) : (
              <div style={{ height: 34 }} />
            )}
            {pie.trim() && (
              <div style={{ borderTop: '1px solid #334155', paddingTop: 4, fontSize: 11, fontWeight: 600 }}>
                {pie}
              </div>
            )}
          </div>
        </div>

        {/* Pie institucional */}
        {props.footerImgUrl && (
          <div style={{ marginTop: 14 }}>
            <img
              src={props.footerImgUrl}
              alt="Pie de página"
              style={{ width: '100%', maxHeight: 46, objectFit: 'contain', margin: '0 auto' }}
            />
          </div>
        )}
      </div>
    </div>
  );
}
