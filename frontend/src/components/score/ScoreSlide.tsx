import { motion } from 'framer-motion';
import type { QuizResults } from '../../types/lesson';
import Certificate from './Certificate';
import { useState } from 'react';
import { L } from '../../theme/lessonTokens';

interface ScoreSlideProps {
  results: QuizResults;
  topic: string;
  learnerName: string;
  onNewTopic: () => void;
  /** Save the board frames as PDF notes. Absent = the button is not offered. */
  onDownloadNotes?: () => void;
  notesBusy?: boolean;
}

function ScoreArc({ score }: { score: number }) {
  const radius = 70;
  const circumference = 2 * Math.PI * radius;
  const progress = score / 100;
  const dashOffset = circumference * (1 - progress);
  const color = score >= 70 ? L.chalk.main : L.warm.main;

  return (
    <svg width={180} height={180} viewBox="0 0 180 180">
      <circle cx={90} cy={90} r={radius} fill="none" stroke={L.rule.line} strokeWidth={8} />
      <motion.circle
        cx={90}
        cy={90}
        r={radius}
        fill="none"
        stroke={color}
        strokeWidth={8}
        strokeDasharray={circumference}
        strokeDashoffset={circumference}
        strokeLinecap="round"
        transform="rotate(-90 90 90)"
        animate={{ strokeDashoffset: dashOffset }}
        transition={{ duration: 1.5, ease: 'easeOut' }}
      />
      <text x={90} y={82} textAnchor="middle" fill={L.ink.strong} fontSize={36} fontWeight={700} fontFamily={L.font.mono}>
        {score}%
      </text>
      <text x={90} y={108} textAnchor="middle" fill={L.ink.muted} fontSize={12} fontFamily={L.font.body}>
        Score
      </text>
    </svg>
  );
}

export default function ScoreSlide({ results, topic, learnerName, onNewTopic, onDownloadNotes, notesBusy = false }: ScoreSlideProps) {
  const [showCertificate, setShowCertificate] = useState(false);

  const passedScenes = results.perScene.filter((s) => s.correct >= 2);
  const needsFocusScenes = results.perScene.filter((s) => s.correct < 2);

  if (showCertificate) {
    return (
      <Certificate
        learnerName={learnerName}
        topic={topic}
        score={results.score}
        onBack={() => setShowCertificate(false)}
      />
    );
  }

  return (
    <div
      className="paper-bg grain-overlay"
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: '100vh',
        color: L.ink.body,
        fontFamily: L.font.body,
        padding: 32,
        gap: 24,
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      <motion.div
        initial={{ scale: 0.5, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 0.5, ease: 'easeOut' }}
      >
        <ScoreArc score={results.score} />
      </motion.div>

      <motion.div
        initial={{ y: 20, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ delay: 0.3 }}
        style={{
          padding: '8px 20px',
          borderRadius: 20,
          background: results.passed ? L.chalk.tint : L.warm.tint,
          border: `1px solid ${results.passed ? L.chalk.border : L.warm.border}`,
          color: results.passed ? L.chalk.main : L.warm.main,
          fontSize: 14,
          fontWeight: 600,
        }}
      >
        {results.passed ? 'Great job — you passed!' : "Keep learning — you'll get there!"}
      </motion.div>

      <div style={{ fontSize: 13, color: L.ink.muted, textAlign: 'center' }}>
        {results.correctCount} of {results.totalQuestions} questions correct
      </div>

      <motion.div
        initial={{ y: 20, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ delay: 0.5 }}
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: 8,
          width: '100%',
          maxWidth: 420,
        }}
      >
        {results.perScene.map((scene) => {
          const pct = scene.total > 0 ? Math.round((scene.correct / scene.total) * 100) : 0;
          const barColor = pct >= 67 ? L.chalk.main : pct >= 34 ? L.warm.main : L.error.main;
          return (
            <div
              key={scene.scene}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 12,
                padding: '10px 14px',
                borderRadius: 12,
                background: L.paper.raised,
                border: `1px solid ${L.rule.line}`,
                boxShadow: '0 1px 2px rgba(28,25,23,0.04)',
              }}
            >
              <div style={{ flex: 1, fontSize: 13, color: L.ink.body }}>
                {scene.sceneTitle}
              </div>
              <div style={{ width: 60, height: 4, borderRadius: 2, background: L.rule.soft, overflow: 'hidden' }}>
                <div style={{ width: `${pct}%`, height: '100%', borderRadius: 2, background: barColor, transition: 'width 0.5s' }} />
              </div>
              <div
                style={{
                  fontSize: 12,
                  color: barColor,
                  fontFamily: L.font.mono,
                  minWidth: 36,
                  textAlign: 'right',
                }}
              >
                {scene.correct}/{scene.total}
              </div>
            </div>
          );
        })}
      </motion.div>

      {passedScenes.length > 0 && (
        <div style={{ fontSize: 12, color: L.chalk.main, textAlign: 'center' }}>
          ✓ Strong: {passedScenes.map((s) => s.sceneTitle).join(', ')}
        </div>
      )}
      {needsFocusScenes.length > 0 && (
        <div style={{ fontSize: 12, color: L.warm.main, textAlign: 'center' }}>
          ↑ Review: {needsFocusScenes.map((s) => s.sceneTitle).join(', ')}
        </div>
      )}

      <motion.div
        initial={{ y: 20, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ delay: 0.7 }}
        style={{ display: 'flex', gap: 12, marginTop: 8, flexWrap: 'wrap', justifyContent: 'center' }}
      >
        <button
          onClick={onNewTopic}
          style={{
            padding: '12px 24px',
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
          New topic
        </button>
        {onDownloadNotes && (
          <button
            onClick={onDownloadNotes}
            disabled={notesBusy}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 8,
              padding: '12px 24px',
              borderRadius: 14,
              background: L.paper.raised,
              border: `1px solid ${L.rule.line}`,
              color: L.ink.body,
              cursor: notesBusy ? 'wait' : 'pointer',
              opacity: notesBusy ? 0.6 : 1,
              fontSize: 14,
              fontWeight: 600,
              fontFamily: L.font.body,
            }}
          >
            <span className="material-symbols-outlined" style={{ fontSize: 18 }}>
              {notesBusy ? 'hourglass_top' : 'picture_as_pdf'}
            </span>
            {notesBusy ? 'Preparing...' : 'Save notes (PDF)'}
          </button>
        )}
        {results.passed && (
          <button
            onClick={() => setShowCertificate(true)}
            style={{
              padding: '12px 24px',
              borderRadius: 14,
              background: L.chalk.tint,
              border: `1px solid ${L.chalk.border}`,
              color: L.chalk.main,
              cursor: 'pointer',
              fontSize: 14,
              fontWeight: 600,
              fontFamily: L.font.body,
            }}
          >
            View certificate
          </button>
        )}
      </motion.div>
    </div>
  );
}
