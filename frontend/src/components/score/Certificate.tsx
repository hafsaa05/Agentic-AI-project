import { useRef, useCallback, useState } from 'react';
import jsPDF from 'jspdf';
import { L } from '../../theme/lessonTokens';

interface CertificateProps {
  learnerName: string;
  topic: string;
  score: number;
  onBack: () => void;
}

function CertificateSVG({ learnerName, topic, score }: Omit<CertificateProps, 'onBack'>) {
  const date = new Date().toLocaleDateString('en-US', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
  });

  return (
    <svg
      width={800}
      height={560}
      viewBox="0 0 800 560"
      xmlns="http://www.w3.org/2000/svg"
      style={{ maxWidth: '100%', height: 'auto' }}
    >
      <rect width={800} height={560} fill={L.paper.raised} rx={16} />

      <rect x={16} y={16} width={768} height={528} fill="none" stroke={L.chalk.main} strokeWidth={2} rx={12} />
      <rect x={24} y={24} width={752} height={512} fill="none" stroke={L.chalk.soft} strokeWidth={1} rx={10} />

      {[
        [40, 40, 0],
        [760, 40, 90],
        [760, 520, 180],
        [40, 520, 270],
      ].map(([cx, cy, rot], i) => (
        <g key={i} transform={`translate(${cx},${cy}) rotate(${rot})`}>
          <line x1={0} y1={0} x2={28} y2={0} stroke={L.warm.main} strokeWidth={2} />
          <line x1={0} y1={0} x2={0} y2={28} stroke={L.warm.main} strokeWidth={2} />
        </g>
      ))}

      <defs>
        <radialGradient id="centerGlow" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor={L.chalk.main} stopOpacity="0.06" />
          <stop offset="100%" stopColor={L.chalk.main} stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect x={40} y={40} width={720} height={480} fill="url(#centerGlow)" rx={8} />

      <rect x={380} y={52} width={40} height={40} fill={L.chalk.tint} rx={10} />
      <text x={400} y={77} textAnchor="middle" fill={L.chalk.main} fontSize={16} fontFamily="serif">✦</text>

      <text x={400} y={110} textAnchor="middle" fill={L.warm.main} fontSize={11} fontFamily={L.font.body} letterSpacing={5}>
        CERTIFICATE OF COMPLETION
      </text>

      <line x1={240} y1={128} x2={560} y2={128} stroke={L.rule.line} strokeWidth={1} />

      <text x={400} y={175} textAnchor="middle" fill={L.ink.muted} fontSize={13} fontFamily={L.font.body}>
        This is to certify that
      </text>

      <text x={400} y={230} textAnchor="middle" fill={L.ink.strong} fontSize={38} fontFamily={L.font.hand} fontWeight={700}>
        {learnerName}
      </text>

      <line x1={240} y1={244} x2={560} y2={244} stroke={L.rule.line} strokeWidth={1} />

      <text x={400} y={284} textAnchor="middle" fill={L.ink.muted} fontSize={13} fontFamily={L.font.body}>
        has successfully completed the lesson on
      </text>

      <text x={400} y={330} textAnchor="middle" fill={L.chalk.main} fontSize={24} fontFamily={L.font.display} fontWeight={600}>
        {topic.length > 50 ? topic.slice(0, 50) + '...' : topic}
      </text>

      <text x={400} y={388} textAnchor="middle" fill={L.warm.main} fontSize={18} fontFamily={L.font.mono} fontWeight={700}>
        Score: {score}%
      </text>

      <text x={400} y={436} textAnchor="middle" fill={L.ink.faint} fontSize={12} fontFamily={L.font.body}>
        {date}
      </text>

      <line x1={320} y1={472} x2={480} y2={472} stroke={L.rule.line} strokeWidth={1} />
      <text x={400} y={500} textAnchor="middle" fill={L.ink.strong} fontSize={15} fontFamily={L.font.display} fontWeight={600}>
        Sir Jee
      </text>
      <text x={400} y={520} textAnchor="middle" fill={L.ink.faint} fontSize={10} fontFamily={L.font.body}>
        MDCAT &amp; ECAT Visual Tutor
      </text>
    </svg>
  );
}

export default function Certificate({ learnerName, topic, score, onBack }: CertificateProps) {
  const svgContainerRef = useRef<HTMLDivElement>(null);
  const [downloading, setDownloading] = useState(false);

  const downloadPDF = useCallback(async () => {
    const svgEl = svgContainerRef.current?.querySelector('svg');
    if (!svgEl) return;
    setDownloading(true);

    const svgData = new XMLSerializer().serializeToString(svgEl);
    const svgBlob = new Blob([svgData], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(svgBlob);

    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = 1600;
      canvas.height = 1120;
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        setDownloading(false);
        URL.revokeObjectURL(url);
        return;
      }
      ctx.drawImage(img, 0, 0, 1600, 1120);
      URL.revokeObjectURL(url);

      const pngDataUrl = canvas.toDataURL('image/png');
      const pdf = new jsPDF({ orientation: 'landscape', unit: 'px', format: [1600, 1120] });
      pdf.addImage(pngDataUrl, 'PNG', 0, 0, 1600, 1120);
      pdf.save('sirjee-certificate.pdf');
      setDownloading(false);
    };
    img.onerror = () => {
      setDownloading(false);
      URL.revokeObjectURL(url);
    };
    img.src = url;
  }, []);

  return (
    <div
      className="paper-bg grain-overlay"
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: '100vh',
        padding: 32,
        gap: 24,
      }}
    >
      <div ref={svgContainerRef}>
        <CertificateSVG learnerName={learnerName} topic={topic} score={score} />
      </div>

      <div style={{ display: 'flex', gap: 12 }}>
        <button
          onClick={onBack}
          style={{
            padding: '10px 20px',
            borderRadius: 12,
            background: 'transparent',
            border: `1px solid ${L.rule.line}`,
            color: L.ink.muted,
            cursor: 'pointer',
            fontSize: 13,
            fontFamily: L.font.body,
          }}
        >
          Back
        </button>
        <button
          onClick={downloadPDF}
          disabled={downloading}
          style={{
            padding: '10px 20px',
            borderRadius: 12,
            background: L.warm.main,
            border: 'none',
            color: '#FDFBF6',
            cursor: downloading ? 'default' : 'pointer',
            opacity: downloading ? 0.7 : 1,
            fontSize: 13,
            fontWeight: 700,
            fontFamily: L.font.body,
            boxShadow: L.shadow.warm,
          }}
        >
          {downloading ? 'Preparing PDF…' : 'Download Certificate'}
        </button>
      </div>
    </div>
  );
}
