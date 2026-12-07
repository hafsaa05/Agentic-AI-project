import { motion } from 'framer-motion';
import { L } from '../../theme/lessonTokens';

interface LessonCompleteSlideProps {
  topic: string;
  learnerName: string;
  lessonTitle: string;
  /** Scene titles in order — the recap of what was actually taught. */
  scenes: string[];
  onReviewBoard: () => void;
  onNewTopic: () => void;
  /** Save the board frames as PDF notes. Absent = the button is not offered. */
  onDownloadNotes?: () => void;
  notesBusy?: boolean;
}

/**
 * Closing slide for a teaching-only lesson (no quiz, so no score to show).
 *
 * Deliberately mirrors ScoreSlide's shell — same paper background, tokens and
 * staggered entrance — so finishing a lesson feels the same either way. The
 * recap of scene titles stands in for the per-scene score breakdown, and
 * "Review the board" goes back to the final frame instead of leaving the board.
 */
export default function LessonCompleteSlide({
  topic,
  learnerName,
  lessonTitle,
  scenes,
  onReviewBoard,
  onNewTopic,
  onDownloadNotes,
  notesBusy = false,
}: LessonCompleteSlideProps) {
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
        gap: 20,
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      <motion.div
        initial={{ scale: 0.5, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 0.5, ease: 'easeOut' }}
        style={{
          width: 96,
          height: 96,
          borderRadius: '50%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: L.success.tint,
          border: `2px solid ${L.success.border}`,
        }}
      >
        <span
          className="material-symbols-outlined"
          style={{ fontSize: 46, color: L.success.main }}
        >
          check
        </span>
      </motion.div>

      <motion.div
        initial={{ y: 20, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ delay: 0.25 }}
        style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}
      >
        <div
          style={{
            padding: '6px 16px',
            borderRadius: 20,
            background: L.success.tint,
            border: `1px solid ${L.success.border}`,
            color: L.success.main,
            fontSize: 13,
            fontWeight: 600,
          }}
        >
          Lesson complete
        </div>
        <div
          style={{
            fontSize: 26,
            fontWeight: 700,
            color: L.ink.strong,
            textAlign: 'center',
            maxWidth: 520,
            lineHeight: 1.25,
          }}
        >
          {lessonTitle || topic}
        </div>
        <div style={{ fontSize: 13, color: L.ink.muted, textAlign: 'center' }}>
          Nice work, {learnerName} — you went through all of it.
        </div>
      </motion.div>

      <motion.div
        initial={{ y: 20, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ delay: 0.45 }}
        style={{ display: 'flex', flexDirection: 'column', gap: 8, width: '100%', maxWidth: 420 }}
      >
        <div
          style={{
            fontSize: 12,
            fontWeight: 600,
            color: L.ink.muted,
            textTransform: 'uppercase',
            letterSpacing: 0.6,
            marginBottom: 2,
          }}
        >
          What Sir Jee covered
        </div>
        {scenes.map((title, i) => (
          <div
            key={`${i}-${title}`}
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
            <div
              style={{
                width: 22,
                height: 22,
                flexShrink: 0,
                borderRadius: '50%',
                background: L.rule.soft,
                color: L.ink.muted,
                fontSize: 11,
                fontFamily: L.font.mono,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              {i + 1}
            </div>
            <div style={{ flex: 1, fontSize: 13, color: L.ink.body }}>{title}</div>
          </div>
        ))}
      </motion.div>

      <motion.div
        initial={{ y: 20, opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        transition={{ delay: 0.65 }}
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
        <button
          onClick={onReviewBoard}
          style={{
            padding: '12px 24px',
            borderRadius: 14,
            background: L.paper.raised,
            border: `1px solid ${L.rule.line}`,
            color: L.ink.body,
            cursor: 'pointer',
            fontSize: 14,
            fontWeight: 600,
            fontFamily: L.font.body,
          }}
        >
          Review the board
        </button>
      </motion.div>
    </div>
  );
}
