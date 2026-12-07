import { useState, useEffect, useId, useRef, type ReactNode } from 'react';
import { useNavigate, Link as RouterLink } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import InputBase from '@mui/material/InputBase';
import { useTheme } from '@mui/material/styles';
import { toast } from 'sonner';
import { useAuth } from '../contexts/AuthContext';
import { apiUrl } from '../config/api';
import { WHATSAPP_DISPLAY, whatsappLink } from '../config/founders';
import BrandMark from '../components/layout/BrandMark';
import Button from '../components/ui/Button';
import SirJeeAvatar from '../components/landing/SirJeeAvatar';

const USAGE_LIMIT_MESSAGE = `Our free plan's server credits are used up right now. Please try again later, or WhatsApp the founders at ${WHATSAPP_DISPLAY}.`;

type Tab = 'signup' | 'login';

const HAND = '"Caveat", cursive';
const INK = '#2A2320';
const ORANGE = '#E17C34';
const TEAL = '#2D6F6A';

/* What Sir Jee writes on his board. It changes with the form, so the board
   answers the learner: a hello for a new account, a welcome back otherwise. */
const BOARD: Record<Tab, { title: string; lines: string[]; mark: number }> = {
  signup: {
    title: 'Hello! I’m Sir Jee.',
    lines: ['Make an account and I’ll', 'keep every lesson we draw', 'together, on any device.'],
    mark: 1,
  },
  login: {
    title: 'Welcome back!',
    lines: ['Your lessons are right', 'where you left them.', 'Shall we carry on?'],
    mark: 1,
  },
};

/** One line of handwriting that writes itself left to right. */
function HandLine({
  text, x, y, size, color, start, dur, still,
}: {
  text: string; x: number; y: number; size: number; color: string; start: number; dur: number; still: boolean;
}) {
  const id = useId().replace(/:/g, '');
  return (
    <g>
      <clipPath id={`w${id}`}>
        <motion.rect
          x={x - 4}
          y={y - size}
          height={size * 1.5}
          initial={{ width: still ? 460 : 0 }}
          animate={{ width: 460 }}
          transition={{ delay: start, duration: dur, ease: 'linear' }}
        />
      </clipPath>
      <text x={x} y={y} clipPath={`url(#w${id})`} style={{ fontFamily: HAND, fontSize: size, fill: color, fontWeight: 600 }}>
        {text}
      </text>
    </g>
  );
}

/** After the words, Sir Jee sketches something from the syllabus in the
    space beside them: an atom for a new learner, a heartbeat for one coming
    back. Strokes draw on with pathLength, like the lesson board does. */
function Doodle({ tab, start, still }: { tab: Tab; start: number; still: boolean }) {
  const draw = (delay: number, duration = 0.5) => ({
    initial: { pathLength: still ? 1 : 0, opacity: still ? 1 : 0 },
    animate: { pathLength: 1, opacity: 1 },
    transition: { delay: start + delay, duration, ease: 'easeInOut' as const },
  });
  const pop = (delay: number) => ({
    initial: { scale: still ? 1 : 0 },
    animate: { scale: 1 },
    transition: { delay: start + delay, duration: 0.25 },
  });
  if (tab === 'signup') {
    const cx = 364;
    const cy = 205;
    return (
      <g>
        {[0, 60, -60].map((deg, i) => (
          <motion.ellipse
            key={deg}
            cx={cx} cy={cy} rx={42} ry={15}
            transform={`rotate(${deg} ${cx} ${cy})`}
            fill="none" stroke={i === 0 ? TEAL : INK} strokeWidth={2.6} strokeLinecap="round"
            {...draw(i * 0.4)}
          />
        ))}
        <motion.circle cx={cx} cy={cy} r={7} fill={ORANGE} style={{ transformOrigin: `${cx}px ${cy}px` }} {...pop(1.25)} />
        {[[cx + 42, cy], [cx - 21, cy - 36.4], [cx - 21, cy + 36.4]].map(([x, y], i) => (
          <motion.circle key={i} cx={x} cy={y} r={4} fill={TEAL} style={{ transformOrigin: `${x}px ${y}px` }} {...pop(1.4 + i * 0.1)} />
        ))}
      </g>
    );
  }
  return (
    <g>
      <motion.path
        d="M316 214 L338 214 L347 194 L358 238 L371 168 L384 230 L392 214 L408 214"
        fill="none" stroke={ORANGE} strokeWidth={3.2} strokeLinecap="round" strokeLinejoin="round"
        {...draw(0, 1.1)}
      />
      <motion.path
        d="M362 150 C 352 138, 334 146, 344 160 L 362 176 L 380 160 C 390 146, 372 138, 362 150 Z"
        fill="none" stroke={INK} strokeWidth={2.6} strokeLinejoin="round"
        {...draw(1.1, 0.6)}
      />
    </g>
  );
}

/** Marker tray under the board, as on the home page's smart board. */
function MarkerTray() {
  return (
    <Box aria-hidden sx={{ display: 'flex', alignItems: 'center', gap: 1.1, px: 2, py: 1, borderTop: '1px solid #EFE4D3' }}>
      {['edit', 'ink_eraser'].map((ic) => (
        <span key={ic} className="material-symbols-outlined" style={{ fontSize: 17, color: 'rgba(42,35,32,0.6)' }}>{ic}</span>
      ))}
      <Box sx={{ width: '1px', height: 16, background: '#E7DAC6', mx: 0.4 }} />
      {['#E9A0A6', '#D64545', ORANGE, '#3E9B5F', '#3B6FD8', INK].map((c) => (
        <Box key={c} sx={{ width: 13, height: 13, borderRadius: '50%', background: c, boxShadow: c === ORANGE ? `0 0 0 2px #FFFDF9, 0 0 0 3.5px ${ORANGE}` : 'none' }} />
      ))}
    </Box>
  );
}

/** The smart board from the home page, at a desk, with Sir Jee beside it. */
function WelcomeBoard({ tab }: { tab: Tab }) {
  const still = !!useReducedMotion();
  const b = BOARD[tab];
  const t0 = 0.25;
  const titleDur = 0.9;
  const lineDur = 0.85;
  const underlineAt = t0 + titleDur;
  const doodleAt = underlineAt + 0.45 + b.lines.length * lineDur;
  // The badge reads "Writing" while he writes and "Ready" once the board is done.
  const [readyFor, setReadyFor] = useState<Tab | null>(null);
  useEffect(() => {
    const id = window.setTimeout(() => setReadyFor(tab), still ? 0 : (doodleAt + 1.8) * 1000);
    return () => window.clearTimeout(id);
  }, [tab, still, doodleAt]);
  const ready = readyFor === tab;
  const badge = ready ? ORANGE : TEAL;
  return (
    <Box sx={{ position: 'relative', width: '100%', maxWidth: 560, mx: 'auto', pb: 4 }}>
      <Box
        sx={{
          position: 'relative',
          width: '86%',
          p: '9px',
          borderRadius: '24px',
          background: 'linear-gradient(160deg, #352C25 0%, #221B16 100%)',
          boxShadow: '0 30px 60px rgba(28,24,21,0.26), 0 8px 18px rgba(28,24,21,0.16), inset 0 2px 0 rgba(255,255,255,0.08)',
        }}
      >
        <Box sx={{ borderRadius: '16px', overflow: 'hidden', background: '#FFFDF9' }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, px: 2, py: 1.1, borderBottom: '1px solid #EFE4D3' }}>
            <BrandMark size="sm" showWordmark={false} />
            <Typography sx={{ fontWeight: 700, fontSize: '0.88rem', color: 'ink.strong' }}>Sir Jee</Typography>
            <Box sx={{ ml: 'auto', display: 'flex', alignItems: 'center', gap: 0.6, px: 1.1, py: 0.3, borderRadius: 99, background: `${badge}14`, border: `1px solid ${badge}40`, transition: 'background 0.3s, border-color 0.3s' }}>
              <Box sx={{ width: 6, height: 6, borderRadius: '50%', background: badge }} />
              <Typography sx={{ fontSize: '0.7rem', fontWeight: 700, color: badge }}>{ready ? 'Ready' : 'Writing'}</Typography>
            </Box>
          </Box>
          <Box
            component="svg"
            viewBox="0 0 480 300"
            role="img"
            aria-label={`${b.title} ${b.lines.join(' ')}`}
            sx={{
              display: 'block',
              width: '100%',
              backgroundImage: 'linear-gradient(#F1E7D8 1px, transparent 1px), linear-gradient(90deg, #F1E7D8 1px, transparent 1px)',
              backgroundSize: '24px 24px',
            }}
          >
            {/* key on the tab: switching the form wipes the board and writes again */}
            <g key={tab}>
              <HandLine text={b.title} x={34} y={70} size={46} color={INK} start={t0} dur={titleDur} still={still} />
              <motion.path
                d="M34 88 C 120 82, 220 92, 300 84"
                fill="none"
                stroke={ORANGE}
                strokeWidth={4}
                strokeLinecap="round"
                initial={{ pathLength: still ? 1 : 0 }}
                animate={{ pathLength: 1 }}
                transition={{ delay: underlineAt, duration: 0.45 }}
              />
              {b.lines.map((line, i) => (
                <HandLine
                  key={line}
                  text={line}
                  x={34}
                  y={146 + i * 42}
                  size={31}
                  color={i === b.mark ? ORANGE : INK}
                  start={underlineAt + 0.45 + i * lineDur}
                  dur={lineDur}
                  still={still}
                />
              ))}
              <Doodle tab={tab} start={doodleAt} still={still} />
            </g>
          </Box>
          <MarkerTray />
        </Box>
      </Box>
      {/* desk */}
      <Box sx={{ position: 'absolute', left: '-4%', right: '-4%', bottom: 0, height: 34, borderRadius: '6px', background: 'linear-gradient(180deg, #C98A52 0%, #A96B3A 100%)', boxShadow: '0 10px 22px rgba(28,24,21,0.18)' }} />
      <SirJeeAvatar
        pose="point"
        float={false}
        alt=""
        width={{ md: 190, lg: 220 }}
        sx={{ position: 'absolute', right: { md: '-8%', lg: '-10%' }, bottom: 18, zIndex: 2 }}
      />
    </Box>
  );
}

/* How strong a new password is: length first, then the kinds of
   characters in it. Only a guide; the server's rule is 4 characters. */
function strength(pw: string): { score: number; label: string; color: string } {
  if (pw.length < 4) return { score: 0, label: 'Too short', color: '#B91C1C' };
  let score = 1;
  if (pw.length >= 8) score++;
  if (pw.length >= 12) score++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score++;
  if (/[^A-Za-z]/.test(pw)) score++;
  const s = Math.min(4, score);
  if (s <= 1) return { score: 1, label: 'Weak: try 8 or more characters', color: '#D64545' };
  if (s <= 2) return { score: 2, label: 'Okay: add a number or symbol', color: ORANGE };
  if (s === 3) return { score: 3, label: 'Good', color: '#3E9B5F' };
  return { score: 4, label: 'Strong', color: '#2F7D4C' };
}

function StrengthMeter({ password }: { password: string }) {
  const theme = useTheme();
  if (!password) return null;
  const st = strength(password);
  return (
    <Box sx={{ mt: 1 }} aria-live="polite">
      <Box sx={{ display: 'flex', gap: 0.6 }}>
        {[1, 2, 3, 4].map((i) => (
          <Box key={i} sx={{ flex: 1, height: 4, borderRadius: 99, background: i <= st.score ? st.color : theme.palette.rule.line, transition: 'background 0.25s' }} />
        ))}
      </Box>
      <Typography sx={{ mt: 0.6, fontSize: '0.76rem', fontWeight: 600, color: st.color }}>{st.label}</Typography>
    </Box>
  );
}

const TRUST = [
  { icon: 'check_circle', label: 'No card needed' },
  { icon: 'translate', label: 'Urdu + English' },
  { icon: 'verified', label: 'PMDC & HEC aligned' },
];

/** The same promises the home page makes under its hero. */
function TrustRow({ center = false }: { center?: boolean }) {
  const theme = useTheme();
  return (
    <Box sx={{ display: 'flex', flexWrap: 'wrap', justifyContent: center ? 'center' : 'flex-start', gap: { xs: 1.5, sm: 2.5 } }}>
      {TRUST.map((t) => (
        <Box key={t.label} sx={{ display: 'flex', alignItems: 'center', gap: 0.6, fontSize: '0.84rem', color: theme.palette.ink.body }}>
          <span className="material-symbols-outlined" style={{ fontSize: 17, color: ORANGE }}>{t.icon}</span>
          {t.label}
        </Box>
      ))}
    </Box>
  );
}

/* ── Sign in with Google ─────────────────────────────────────────────────────
   Google's own button (Google Identity Services). The server says which OAuth
   client id to use (GET /api/auth/config); with none set, nothing is shown, so
   the page never offers a button that cannot work. Picking an account gives
   the page a signed ID token, which the server checks before signing in. */

interface GsiButtonOptions {
  theme?: string; size?: string; shape?: string; text?: string; width?: number; logo_alignment?: string;
}
interface Gsi {
  accounts: { id: {
    initialize: (o: { client_id: string; callback: (r: { credential?: string }) => void; ux_mode?: string; context?: string }) => void;
    renderButton: (el: HTMLElement, o: GsiButtonOptions) => void;
  } };
}
declare global { interface Window { google?: Gsi } }

const GSI_SRC = 'https://accounts.google.com/gsi/client';
let gsiLoading: Promise<Gsi> | null = null;

function loadGsi(): Promise<Gsi> {
  if (window.google?.accounts?.id) return Promise.resolve(window.google);
  gsiLoading ??= new Promise<Gsi>((resolve, reject) => {
    const el = document.createElement('script');
    el.src = GSI_SRC;
    el.async = true;
    el.defer = true;
    el.onload = () => (window.google ? resolve(window.google) : reject(new Error('Google sign-in did not load')));
    el.onerror = () => { gsiLoading = null; reject(new Error('Google sign-in did not load')); };
    document.head.appendChild(el);
  });
  return gsiLoading;
}

function GoogleButton({ signup, onCredential }: { signup: boolean; onCredential: (credential: string) => void }) {
  const theme = useTheme();
  const box = useRef<HTMLDivElement>(null);
  const [clientId, setClientId] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  // The callback Google keeps must always see the latest props.
  const onCred = useRef(onCredential);
  useEffect(() => { onCred.current = onCredential; }, [onCredential]);

  useEffect(() => {
    let live = true;
    fetch(apiUrl('/api/auth/config'))
      .then((r) => (r.ok ? r.json() : { google_client_id: '' }))
      .then((d: { google_client_id?: string }) => { if (live) setClientId(d.google_client_id || ''); })
      .catch(() => { if (live) setClientId(''); });
    return () => { live = false; };
  }, []);

  useEffect(() => {
    if (!clientId || !box.current) return;
    let live = true;
    loadGsi()
      .then((g) => {
        if (!live || !box.current) return;
        g.accounts.id.initialize({
          client_id: clientId,
          context: signup ? 'signup' : 'signin',
          callback: (r) => { if (r.credential) onCred.current(r.credential); },
        });
        box.current.innerHTML = '';
        g.accounts.id.renderButton(box.current, {
          theme: 'outline', size: 'large', shape: 'pill', logo_alignment: 'center',
          text: signup ? 'signup_with' : 'continue_with',
          width: Math.min(400, Math.max(220, Math.floor(box.current.getBoundingClientRect().width))),
        });
      })
      .catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [clientId, signup]);

  if (!clientId) return null;
  return (
    <Box sx={{ mb: 2.5 }}>
      {failed ? (
        <Typography sx={{ fontSize: '0.82rem', color: theme.palette.ink.muted, textAlign: 'center' }}>
          Google sign-in could not load. Check your connection, or use your email below.
        </Typography>
      ) : (
        <Box ref={box} data-testid="google-button" sx={{ display: 'flex', justifyContent: 'center', minHeight: 44 }} />
      )}
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mt: 2.5 }}>
        <Box sx={{ flex: 1, height: '1px', background: theme.palette.rule.line }} />
        <Typography sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted }}>or use your email</Typography>
        <Box sx={{ flex: 1, height: '1px', background: theme.palette.rule.line }} />
      </Box>
    </Box>
  );
}

const FORGOT_LINK = whatsappLink('Hi Sir Jee team, I forgot my password and need help signing in.');

function Field({
  id, label, type = 'text', value, onChange, placeholder, autoComplete, hint, trailing, below, onCapsLock,
}: {
  id: string; label: string; type?: string; value: string; onChange: (v: string) => void;
  placeholder?: string; autoComplete?: string; hint?: ReactNode; trailing?: ReactNode;
  below?: ReactNode; onCapsLock?: (on: boolean) => void;
}) {
  const caps = (e: React.KeyboardEvent) => onCapsLock?.(e.getModifierState('CapsLock'));
  const theme = useTheme();
  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', mb: 0.7 }}>
        <Box component="label" htmlFor={id} sx={{ fontSize: '0.85rem', fontWeight: 600, color: theme.palette.ink.strong }}>
          {label}
        </Box>
        {hint && <Box sx={{ fontSize: '0.8rem', color: theme.palette.ink.muted }}>{hint}</Box>}
      </Box>
      <Box
        sx={{
          display: 'flex',
          alignItems: 'center',
          height: 50,
          borderRadius: '14px',
          border: `1.5px solid ${theme.palette.rule.line}`,
          bgcolor: theme.palette.paper.raised,
          transition: 'border-color 0.2s, box-shadow 0.2s',
          '&:focus-within': { borderColor: theme.palette.warm.main, boxShadow: `0 0 0 4px ${theme.palette.warm.soft}` },
        }}
      >
        <InputBase
          id={id}
          type={type}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          inputProps={{ autoComplete }}
          onKeyDown={onCapsLock ? caps : undefined}
          onKeyUp={onCapsLock ? caps : undefined}
          onBlur={onCapsLock ? () => onCapsLock(false) : undefined}
          sx={{
            flex: 1,
            px: 1.75,
            color: theme.palette.ink.strong,
            fontSize: '0.95rem',
            '& input::placeholder': { color: theme.palette.ink.faint, opacity: 1 },
          }}
        />
        {trailing}
      </Box>
      {below}
    </Box>
  );
}

export default function AuthPage() {
  const theme = useTheme();
  const [tab, setTab] = useState<Tab>('signup');
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [capsOn, setCapsOn] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const { user, login } = useAuth();
  const navigate = useNavigate();

  // ?next=/connect sends the user back where they came from; only same-site paths.
  const next = (() => {
    const n = new URLSearchParams(window.location.search).get('next') || '';
    return n.startsWith('/') && !n.startsWith('//') ? n : '/';
  })();

  useEffect(() => {
    if (user) navigate(next, { replace: true });
  }, [user, navigate, next]);

  const handleSubmit = async (e?: { preventDefault: () => void }) => {
    e?.preventDefault();
    setError('');
    if (tab === 'signup' && !name.trim()) { setError('Enter your name.'); return; }
    if (!email.trim()) { setError('Enter your email.'); return; }
    if (password.length < 4) { setError('Use a password of at least 4 characters.'); return; }

    setLoading(true);
    try {
      const endpoint = tab === 'signup' ? '/api/auth/signup' : '/api/auth/login';
      const body = tab === 'signup'
        ? { name: name.trim(), email: email.trim(), password }
        : { email: email.trim(), password };

      const res = await fetch(apiUrl(endpoint), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      const contentType = res.headers.get('content-type') || '';
      const data = contentType.includes('application/json')
        ? await res.json()
        : { detail: await res.text() };
      // 4xx carries a message meant for the user (wrong password, email taken).
      // Anything server-side reads as the free plan's limit, never as an error.
      if (!res.ok) throw new Error(res.status < 500 && typeof data.detail === 'string' ? data.detail : USAGE_LIMIT_MESSAGE);
      finish(data, tab === 'signup');
    } catch (err: unknown) {
      // A fetch that never reached the server throws a TypeError ("Failed to fetch").
      const msg = err instanceof Error && !(err instanceof TypeError) ? err.message : USAGE_LIMIT_MESSAGE;
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  function finish(data: { name: string; email: string; token: string }, isNew: boolean) {
    login({ name: data.name, email: data.email, token: data.token });
    toast.success(isNew ? `Welcome, ${data.name}!` : `Welcome back, ${data.name}!`);
    navigate(next);
  }

  const handleGoogle = async (credential: string) => {
    setError('');
    setLoading(true);
    try {
      const res = await fetch(apiUrl('/api/auth/google'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ credential }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(res.status < 500 && typeof data.detail === 'string' ? data.detail : USAGE_LIMIT_MESSAGE);
      finish(data, false);
    } catch (err: unknown) {
      const msg = err instanceof Error && !(err instanceof TypeError) ? err.message : USAGE_LIMIT_MESSAGE;
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  };

  const switchTab = (t: Tab) => { setTab(t); setError(''); };
  const signup = tab === 'signup';

  return (
    <Box
      className="paper-bg grain-overlay"
      sx={{
        minHeight: '100vh',
        display: 'flex',
        flexDirection: 'column',
        background: `radial-gradient(1100px 620px at 78% 12%, rgba(225,124,52,0.10), transparent 60%), ${theme.palette.paper.base}`,
      }}
    >
      {/* top bar: the same brand lockup as every other page, and a way back */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', px: { xs: 2.5, md: 6 }, py: 1.5, position: 'relative', zIndex: 3 }}>
        <Box component={RouterLink} to="/" sx={{ textDecoration: 'none' }} aria-label="Sir Jee home">
          <BrandMark />
        </Box>
        <Box
          component={RouterLink}
          to="/"
          sx={{ fontSize: '0.9rem', fontWeight: 600, color: theme.palette.ink.body, textDecoration: 'none', '&:hover': { color: theme.palette.warm.main } }}
        >
          Back to home
        </Box>
      </Box>

      <Box
        sx={{
          flex: 1,
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: '1.1fr 1fr' },
          alignItems: 'center',
          gap: { md: 6, lg: 10 },
          px: { xs: 2.5, sm: 4, md: 6, lg: 10 },
          pb: { xs: 5, md: 6 },
          maxWidth: 1320,
          width: '100%',
          mx: 'auto',
          position: 'relative',
          zIndex: 2,
        }}
      >
        <Box sx={{ display: { xs: 'none', md: 'block' }, pr: { md: 4, lg: 6 } }}>
          <WelcomeBoard tab={tab} />
          <Box sx={{ mt: 4.5, pl: 1 }}>
            <TrustRow />
          </Box>
        </Box>

        <Box sx={{ width: '100%', maxWidth: 440, mx: { xs: 'auto', md: 0 } }}>
          {/* phone: Sir Jee stands above the form in place of the board */}
          <Box sx={{ display: { xs: 'flex', md: 'none' }, justifyContent: 'center', mb: 1 }}>
            <SirJeeAvatar pose="point" float={false} alt="" width={104} />
          </Box>

          <Typography
            component="h1"
            sx={{
              fontFamily: theme.typography.h1.fontFamily,
              fontWeight: 800,
              fontSize: { xs: '2rem', md: '2.6rem' },
              lineHeight: 1.05,
              letterSpacing: '-0.035em',
              color: theme.palette.ink.strong,
              textAlign: { xs: 'center', md: 'left' },
              textWrap: 'balance',
            }}
          >
            {signup ? 'Start learning with Sir Jee' : 'Sign in to Sir Jee'}
          </Typography>
          <Typography sx={{ mt: 1.25, mb: 3.5, color: theme.palette.ink.body, fontSize: '1rem', lineHeight: 1.6, textAlign: { xs: 'center', md: 'left' } }}>
            {signup
              ? 'A free account keeps your lessons, quizzes and progress on every device.'
              : 'Pick up your lessons where you left them.'}
          </Typography>

          <Box
            component="form"
            noValidate
            onSubmit={handleSubmit}
            sx={{
              p: { xs: 2.5, sm: 3.5 },
              borderRadius: '24px',
              background: theme.palette.paper.raised,
              border: `1px solid ${theme.palette.rule.line}`,
              boxShadow: '0 24px 50px rgba(28,24,21,0.08), 0 2px 6px rgba(28,24,21,0.04)',
            }}
          >
            {/* which form: a two-way switch in the site's pill style */}
            <Box role="tablist" aria-label="Account" sx={{ display: 'flex', p: 0.5, mb: 3, borderRadius: 99, background: theme.palette.paper.sunk }}>
              {(['signup', 'login'] as Tab[]).map((t) => (
                <Box
                  key={t}
                  component="button"
                  type="button"
                  role="tab"
                  aria-selected={tab === t}
                  onClick={() => switchTab(t)}
                  sx={{
                    flex: 1,
                    py: 1,
                    borderRadius: 99,
                    border: 'none',
                    cursor: 'pointer',
                    fontFamily: 'inherit',
                    fontSize: '0.88rem',
                    fontWeight: 700,
                    transition: 'background 0.2s, color 0.2s, box-shadow 0.2s',
                    background: tab === t ? 'linear-gradient(180deg, #2E241C 0%, #1C1815 100%)' : 'transparent',
                    color: tab === t ? '#FBF6EE' : theme.palette.ink.body,
                    boxShadow: tab === t ? '0 6px 14px rgba(28,24,21,0.22)' : 'none',
                    '&:focus-visible': { outline: `2px solid ${theme.palette.warm.main}`, outlineOffset: 2 },
                  }}
                >
                  {t === 'signup' ? 'Create account' : 'Sign in'}
                </Box>
              ))}
            </Box>

            <GoogleButton signup={tab === 'signup'} onCredential={handleGoogle} />

            <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
              {signup && (
                <Field id="auth-name" label="Your name" value={name} onChange={setName} placeholder="Ali Khan" autoComplete="name" />
              )}
              <Field id="auth-email" label="Email" type="email" value={email} onChange={setEmail} placeholder="you@example.com" autoComplete="email" />
              <Field
                id="auth-password"
                label="Password"
                type={showPassword ? 'text' : 'password'}
                value={password}
                onChange={setPassword}
                placeholder={signup ? 'At least 4 characters' : 'Your password'}
                autoComplete={signup ? 'new-password' : 'current-password'}
                onCapsLock={setCapsOn}
                hint={signup ? undefined : (
                  <Box
                    component="a"
                    href={FORGOT_LINK}
                    target="_blank"
                    rel="noopener noreferrer"
                    sx={{ color: theme.palette.warm.main, fontWeight: 600, textDecoration: 'none', '&:hover': { textDecoration: 'underline' } }}
                  >
                    Forgot password?
                  </Box>
                )}
                below={(
                  <>
                    {capsOn && (
                      <Box sx={{ mt: 0.8, display: 'flex', alignItems: 'center', gap: 0.5, fontSize: '0.78rem', fontWeight: 600, color: '#B45309' }}>
                        <span className="material-symbols-outlined" style={{ fontSize: 16 }}>keyboard_capslock</span>
                        Caps Lock is on
                      </Box>
                    )}
                    {signup && <StrengthMeter password={password} />}
                  </>
                )}
                trailing={(
                  <Box
                    component="button"
                    type="button"
                    onClick={() => setShowPassword((s) => !s)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    sx={{
                      mr: 0.75, width: 36, height: 36, borderRadius: '10px', border: 'none', background: 'transparent',
                      cursor: 'pointer', display: 'grid', placeItems: 'center', color: theme.palette.ink.muted,
                      '&:hover': { color: theme.palette.ink.strong, background: theme.palette.chalk.tint },
                      '&:focus-visible': { outline: `2px solid ${theme.palette.warm.main}` },
                    }}
                  >
                    <span className="material-symbols-outlined" style={{ fontSize: 20 }}>{showPassword ? 'visibility_off' : 'visibility'}</span>
                  </Box>
                )}
              />
            </Box>

            {error && (
              <Box role="alert" sx={{ mt: 2, p: 1.5, borderRadius: '12px', background: 'rgba(185,28,28,0.06)', border: '1px solid rgba(185,28,28,0.18)' }}>
                <Typography sx={{ fontSize: '0.84rem', color: '#B91C1C' }}>{error}</Typography>
              </Box>
            )}

            <Button
              type="submit"
              variant="accent"
              size="lg"
              disabled={loading}
              fullWidth
              sx={{ mt: 3, py: 1.6 }}
              endIcon={loading ? undefined : <span className="material-symbols-outlined" style={{ fontSize: 20 }}>arrow_forward</span>}
            >
              {loading ? (signup ? 'Creating your account…' : 'Signing in…') : signup ? 'Create account' : 'Sign in'}
            </Button>

            <Typography sx={{ textAlign: 'center', mt: 2.5, fontSize: '0.88rem', color: theme.palette.ink.body }}>
              {signup ? 'Already have an account? ' : 'New to Sir Jee? '}
              <Box
                component="button"
                type="button"
                onClick={() => switchTab(signup ? 'login' : 'signup')}
                sx={{
                  p: 0, border: 'none', background: 'none', font: 'inherit', cursor: 'pointer',
                  color: theme.palette.warm.main, fontWeight: 700, '&:hover': { textDecoration: 'underline' },
                }}
              >
                {signup ? 'Sign in' : 'Create an account'}
              </Box>
            </Typography>
          </Box>

          <Box sx={{ display: { xs: 'block', md: 'none' }, mt: 3 }}>
            <TrustRow center />
          </Box>

          {signup && (
            <Typography sx={{ mt: 2.5, fontSize: '0.8rem', color: theme.palette.ink.muted, textAlign: 'center' }}>
              By creating an account you agree to the{' '}
              <Box component={RouterLink} to="/terms" sx={{ color: 'inherit', fontWeight: 600 }}>Terms of Use</Box>.
            </Typography>
          )}
        </Box>
      </Box>
    </Box>
  );
}
