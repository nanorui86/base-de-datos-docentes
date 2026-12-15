import { useState, type FormEvent } from 'react';
import { KeyRound, Mail, ShieldCheck } from 'lucide-react';
import { supabase } from '../lib/supabase';

interface LoginViewProps {
  onToast: (msg: string, isError?: boolean) => void;
}

export function LoginView({ onToast }: LoginViewProps) {
  const [modo, setModo] = useState<'otp' | 'password'>('otp');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [codigo, setCodigo] = useState('');
  const [esperandoCodigo, setEsperandoCodigo] = useState(false);
  const [loading, setLoading] = useState(false);

  async function handleEnviarCodigo(e: FormEvent) {
    e.preventDefault();
    const clean = email.trim().toLowerCase();
    if (!clean) return;
    setLoading(true);
    try {
      const { error } = await supabase.auth.signInWithOtp({
        email: clean,
        options: { shouldCreateUser: true, emailRedirectTo: window.location.origin },
      });
      if (error) throw error;
      setEsperandoCodigo(true);
      onToast('Te enviamos un enlace y código de acceso a tu correo');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error enviando código', true);
    } finally {
      setLoading(false);
    }
  }

  async function handleVerificarCodigo(e: FormEvent) {
    e.preventDefault();
    const clean = email.trim().toLowerCase();
    const token = codigo.trim().replace(/\s+/g, '');
    if (!clean || !token) return;
    setLoading(true);
    try {
      const { error } = await supabase.auth.verifyOtp({ email: clean, token, type: 'email' });
      if (error) throw error;
      onToast('Sesión iniciada');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Código inválido o vencido', true);
    } finally {
      setLoading(false);
    }
  }

  async function handlePassword(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      const { error } = await supabase.auth.signInWithPassword({
        email: email.trim().toLowerCase(),
        password,
      });
      if (error) throw error;
      onToast('Sesión iniciada');
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Credenciales incorrectas', true);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-page">
      <div className="login-card">
        <div className="row" style={{ gap: 12, marginBottom: 18 }}>
          <div className="brand-logo" style={{ width: 42, height: 42, fontSize: 18 }}>H</div>
          <div>
            <h1 style={{ margin: 0, fontSize: 19, fontWeight: 800 }}>Base de Docentes</h1>
            <p style={{ margin: 0, fontSize: 12.5, color: '#64748B' }}>
              Colegio Hölters · Nivel Secundario (DIEGEP 4258 · 4991)
            </p>
          </div>
        </div>

        <div className="row" style={{ marginBottom: 16 }}>
          <button
            type="button"
            className={`chip ${modo === 'otp' ? 'on' : ''}`}
            onClick={() => setModo('otp')}
          >
            <Mail size={13} /> Código por correo
          </button>
          <button
            type="button"
            className={`chip ${modo === 'password' ? 'on' : ''}`}
            onClick={() => setModo('password')}
          >
            <KeyRound size={13} /> Contraseña
          </button>
        </div>

        {modo === 'otp' ? (
          !esperandoCodigo ? (
            <form onSubmit={handleEnviarCodigo} className="stack-sm">
              <div>
                <label>Correo institucional habilitado</label>
                <input
                  type="email"
                  required
                  placeholder="secundaria@hoelters.edu.ar"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={loading} style={{ width: '100%' }}>
                {loading ? 'Enviando…' : 'Enviar código de acceso'}
              </button>
            </form>
          ) : (
            <form onSubmit={handleVerificarCodigo} className="stack-sm">
              <p style={{ margin: 0, fontSize: 12.5, color: '#334155' }}>
                Ingresá el código que llegó a <strong>{email}</strong> (o hacé clic en el enlace del correo).
              </p>
              <div>
                <label>Código de verificación</label>
                <input
                  type="text"
                  required
                  placeholder="123456"
                  value={codigo}
                  onChange={(e) => setCodigo(e.target.value)}
                />
              </div>
              <button type="submit" className="btn btn-primary" disabled={loading} style={{ width: '100%' }}>
                {loading ? 'Verificando…' : 'Ingresar'}
              </button>
              <button type="button" className="btn btn-sm" onClick={() => setEsperandoCodigo(false)}>
                Cambiar correo
              </button>
            </form>
          )
        ) : (
          <form onSubmit={handlePassword} className="stack-sm">
            <div>
              <label>Correo</label>
              <input
                type="email"
                required
                placeholder="secundaria@hoelters.edu.ar"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div>
              <label>Contraseña</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={loading} style={{ width: '100%' }}>
              {loading ? 'Ingresando…' : 'Ingresar'}
            </button>
          </form>
        )}

        <div
          style={{
            marginTop: 18,
            paddingTop: 12,
            borderTop: '1px solid #E2E8F0',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            fontSize: 11.5,
            color: '#64748B',
          }}
        >
          <ShieldCheck size={15} color="#1E7E46" />
          Acceso restringido a lista blanca de Secretaría / Dirección.
        </div>
      </div>
    </div>
  );
}
