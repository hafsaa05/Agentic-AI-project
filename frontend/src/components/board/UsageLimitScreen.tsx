/**
 * Shown whenever a lesson cannot be generated, whatever the reason. Learners
 * see one consistent story — the free plan's AI credits are used up — and a
 * way to reach the founders, never a stack trace or a server status code. The
 * real cause still goes to analytics (BoardPage's lesson_error event) and the
 * backend logs.
 */
import { L } from '../../theme/lessonTokens';
import { FOUNDERS, WHATSAPP_DISPLAY, whatsappLink } from '../../config/founders';

interface UsageLimitScreenProps {
  topic: string;
  onRetry: () => void;
  onHome: () => void;
}

export default function UsageLimitScreen({ topic, onRetry, onHome }: UsageLimitScreenProps) {
  const waMessage = `Assalam o Alaikum! I was trying to learn "${topic}" on Sir Jee and the free AI credits were used up. I'd like to get access.`;

  return (
    <div
      className="paper-bg"
      style={{
        minHeight: '100vh',
        background: L.paper.base,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '32px 16px',
        fontFamily: L.font.body,
        color: L.ink.body,
      }}
    >
      <div
        style={{
          width: '100%',
          maxWidth: 520,
          background: L.paper.raised,
          border: `1px solid ${L.rule.line}`,
          borderRadius: 24,
          boxShadow: L.shadow.card,
          padding: 'clamp(24px, 5vw, 40px)',
          textAlign: 'center',
        }}
      >
        <div
          style={{
            width: 64,
            height: 64,
            margin: '0 auto',
            borderRadius: '50%',
            background: L.warm.tint,
            border: `1px solid ${L.warm.border}`,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: 30,
          }}
          aria-hidden
        >
          ⏳
        </div>

        <div
          style={{
            marginTop: 18,
            fontSize: 11,
            fontFamily: L.font.mono,
            fontWeight: 700,
            letterSpacing: '0.08em',
            textTransform: 'uppercase',
            color: L.warm.main,
          }}
        >
          Free plan limit reached
        </div>

        <h1
          style={{
            margin: '10px 0 0',
            fontFamily: L.font.display,
            fontSize: 'clamp(22px, 5vw, 28px)',
            lineHeight: 1.25,
            color: L.ink.strong,
            fontWeight: 700,
          }}
        >
          Today's free AI credits are used up
        </h1>

        <p style={{ margin: '14px auto 0', maxWidth: 420, fontSize: 15, lineHeight: 1.65 }}>
          Sir Jee is running on its free version, and the AI usage available to it has
          run out for now, so we couldn't prepare your lesson on{' '}
          <strong style={{ color: L.ink.strong }}>{topic}</strong>.
        </p>
        <p style={{ margin: '10px auto 0', maxWidth: 420, fontSize: 15, lineHeight: 1.65 }}>
          If you'd like to keep learning, get in touch with the founders and we'll help
          you get access.
        </p>

        <div style={{ marginTop: 24, display: 'flex', flexDirection: 'column', gap: 10, textAlign: 'left' }}>
          {FOUNDERS.map((f) => (
            <div
              key={f.name}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 14,
                padding: '12px 14px',
                borderRadius: 14,
                background: L.paper.base,
                border: `1px solid ${L.rule.line}`,
              }}
            >
              <div
                style={{
                  width: 42,
                  height: 42,
                  borderRadius: '50%',
                  flexShrink: 0,
                  background: `linear-gradient(155deg, ${L.chalk.light} 0%, ${L.chalk.main} 60%, ${L.chalk.dark} 100%)`,
                  color: '#fff',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontFamily: L.font.display,
                  fontWeight: 700,
                  fontSize: 15,
                }}
                aria-hidden
              >
                {f.initials}
              </div>
              <div>
                <div style={{ fontWeight: 700, fontSize: 15, color: L.ink.strong }}>{f.name}</div>
                <div style={{ fontSize: 13, fontWeight: 600, color: L.warm.main }}>{f.role}</div>
              </div>
            </div>
          ))}
        </div>

        <a
          href={whatsappLink(waMessage)}
          target="_blank"
          rel="noopener noreferrer"
          style={{
            marginTop: 20,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 10,
            padding: '14px 20px',
            borderRadius: 14,
            background: '#1F9D55',
            color: '#fff',
            textDecoration: 'none',
            fontWeight: 700,
            fontSize: 15,
            boxShadow: '0 6px 20px rgba(31,157,85,0.28)',
          }}
        >
          <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
            <path d="M12.04 2C6.58 2 2.13 6.45 2.13 11.91c0 1.75.46 3.45 1.32 4.95L2.05 22l5.25-1.38a9.9 9.9 0 0 0 4.74 1.21h.01c5.46 0 9.91-4.45 9.91-9.91 0-2.65-1.03-5.14-2.9-7.01A9.82 9.82 0 0 0 12.04 2zm5.8 14.06c-.24.68-1.42 1.3-1.96 1.38-.5.07-1.13.1-1.83-.12-.42-.13-.96-.31-1.65-.61-2.9-1.25-4.8-4.18-4.94-4.37-.14-.19-1.18-1.57-1.18-3s.75-2.13 1.02-2.42c.26-.29.57-.36.76-.36h.55c.17 0 .41-.07.64.49.24.57.81 1.98.88 2.12.07.15.12.32.02.51-.1.19-.14.31-.29.48-.14.17-.3.38-.43.51-.14.14-.29.3-.13.59.17.29.74 1.22 1.58 1.97 1.09.97 2 1.27 2.29 1.42.29.14.45.12.62-.07.17-.19.71-.83.9-1.12.19-.29.38-.24.64-.14.26.1 1.67.79 1.96.93.29.14.48.21.55.33.07.12.07.69-.17 1.37z" />
          </svg>
          WhatsApp us · {WHATSAPP_DISPLAY}
        </a>

        <div style={{ marginTop: 12, display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            onClick={onRetry}
            style={{
              flex: '1 1 140px',
              padding: '12px 16px',
              borderRadius: 14,
              background: L.warm.main,
              border: 'none',
              color: '#FDFBF6',
              cursor: 'pointer',
              fontSize: 14,
              fontWeight: 700,
              fontFamily: L.font.body,
              boxShadow: L.shadow.warm,
            }}
          >
            Try again later
          </button>
          <button
            onClick={onHome}
            style={{
              flex: '1 1 140px',
              padding: '12px 16px',
              borderRadius: 14,
              background: 'transparent',
              border: `1px solid ${L.rule.line}`,
              color: L.ink.strong,
              cursor: 'pointer',
              fontSize: 14,
              fontWeight: 700,
              fontFamily: L.font.body,
            }}
          >
            ← Back to home
          </button>
        </div>
      </div>
    </div>
  );
}
