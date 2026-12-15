import { createClient } from '@supabase/supabase-js';

export const SUPABASE_URL =
  import.meta.env.VITE_SUPABASE_URL || 'https://flkrrpiiigwtzpowqxjr.supabase.co';

// Clave pública (anon / publishable). La seguridad real la aplican las políticas RLS
// de lista blanca estricta en `docentes.usuarios_habilitados`.
export const SUPABASE_ANON_KEY =
  import.meta.env.VITE_SUPABASE_ANON_KEY ||
  'sb_publishable_Z5QZJgGtqT3kG4GpZ4ggew_dMiIaDvk';

export const supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
  db: { schema: 'docentes' },
  auth: {
    persistSession: true,
    autoRefreshToken: true,
    detectSessionInUrl: true,
  },
});

export const STORAGE_BUCKET = 'docentes-assets';
