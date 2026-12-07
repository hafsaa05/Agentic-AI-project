import { motion, AnimatePresence } from 'framer-motion';
import type { QuizQuestion, QuizAnswer } from '../../types/lesson';
import type { QuizState } from '../../hooks/useQuiz';
import { L } from '../../theme/lessonTokens';

interface QuizOverlayProps {
  quizState: QuizState;
  currentQuestionIndex: number;
  currentQuestions: QuizQuestion[];
  timeRemaining: number;
  selectedOption: string | null;
  sceneAnswers: QuizAnswer[];
  onSelectOption: (option: string) => void;
}

const QUIZ_TIMER = Number(import.meta.env.VITE_QUIZ_TIMER_SECONDS) || 6;

function TimerRing({ seconds, total = QUIZ_TIMER }: { seconds: number; total?: number }) {
  const radius = 28;
  const circumference = 2 * Math.PI * radius;
  const progress = seconds / total;
  const dashOffset = circumference * (1 - progress);
  const color = seconds <= 3 ? L.error.main : L.warm.main;

  return (
    <svg width={72} height={72} viewBox="0 0 72 72">
      <circle cx={36} cy={36} r={radius} fill="none" stroke={L.rule.line} strokeWidth={4} />
      <circle
        cx={36}
        cy={36}
        r={radius}
        fill="none"
        stroke={color}
        strokeWidth={4}
        strokeDasharray={circumference}
        strokeDashoffset={dashOffset}
        strokeLinecap="round"
        transform="rotate(-90 36 36)"
        style={{ transition: 'stroke-dashoffset 1s linear, stroke 0.3s' }}
      />
      <text x={36} y={36} textAnchor="middle" dominantBaseline="central" fill={color} fontSize={20} fontWeight={700} fontFamily={L.font.mono}>
        {seconds}
      </text>
    </svg>
  );
}

function OptionButton({
  option,
  isSelected,
  isCorrect,
  isRevealed,
  disabled,
  onClick,
}: {
  option: { label: string; text: string };
  isSelected: boolean;
  isCorrect: boolean;
  isRevealed: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  let bg: string = L.paper.raised;
  let border: string = L.rule.line;
  let textColor: string = L.ink.body;

  if (isRevealed) {
    if (isCorrect) {
      bg = L.success.tint;
      border = L.success.border;
      textColor = L.success.main;
    } else if (isSelected) {
      bg = L.error.tint;
      border = L.error.border;
      textColor = L.error.main;
    }
  } else if (isSelected) {
    bg = L.chalk.tint;
    border = L.chalk.border;
    textColor = L.chalk.main;
  }

  const scale = isSelected && !isRevealed ? 1.02 : 1;

  return (
    <motion.button
      onClick={onClick}
      disabled={disabled}
      animate={{ scale }}
      whileHover={disabled ? {} : { scale: 1.01 }}
      whileTap={disabled ? {} : { scale: 0.99 }}
      style={{
        display: 'flex',
        alignItems: 'center',
        gap: 14,
        width: '100%',
        padding: '14px 18px',
        borderRadius: 12,
        background: bg,
        border: `1px solid ${border}`,
        color: textColor,
        cursor: disabled ? 'default' : 'pointer',
        fontSize: 15,
        fontFamily: L.font.body,
        textAlign: 'left',
        opacity: disabled && !isRevealed && !isSelected ? 0.55 : 1,
        transition: 'all 0.2s',
        boxShadow: isSelected && !isRevealed ? `0 0 0 3px ${L.chalk.glow}` : 'none',
      }}
    >
      <span
        style={{
          width: 32,
          height: 32,
          borderRadius: '50%',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          flexShrink: 0,
          background: isRevealed && isCorrect
            ? L.success.soft
            : isRevealed && isSelected
            ? L.error.soft
            : isSelected
            ? L.chalk.soft
            : L.paper.sunk,
          color: isRevealed && isCorrect
            ? L.success.main
            : isRevealed && isSelected
            ? L.error.main
            : isSelected
            ? L.chalk.main
            : L.ink.muted,
          fontWeight: 700,
          fontSize: 14,
          fontFamily: L.font.mono,
          border: isSelected && !isRevealed ? `1px solid ${L.chalk.border}` : `1px solid ${L.rule.line}`,
        }}
      >
        {isRevealed && isCorrect ? '✓' : isRevealed && isSelected && !isCorrect ? '✗' : option.label}
      </span>
      <span>{option.text}</span>
    </motion.button>
  );
}

export default function QuizOverlay({
  quizState,
  currentQuestionIndex,
  currentQuestions,
  timeRemaining,
  selectedOption,
  sceneAnswers,
  onSelectOption,
}: QuizOverlayProps) {
  if (quizState === 'idle') return null;

  const question = currentQuestions[currentQuestionIndex];

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        transition={{ duration: 0.3 }}
        style={{
          position: 'absolute',
          inset: 0,
          background: 'rgba(250,247,242,0.94)',
          backdropFilter: 'blur(6px)',
          display: 'flex',
          alignItems: quizState === 'reveal' ? 'flex-start' : 'center',
          justifyContent: 'center',
          zIndex: 50,
          overflowY: quizState === 'reveal' ? 'auto' : 'hidden',
          paddingTop: quizState === 'reveal' ? 24 : 0,
          paddingBottom: quizState === 'reveal' ? 24 : 0,
        }}
      >
        {quizState === 'intro' && (
          <motion.div
            initial={{ scale: 0.8, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            style={{ textAlign: 'center', position: 'relative', zIndex: 1 }}
          >
            <div
              style={{
                fontSize: 48,
                fontFamily: L.font.hand,
                color: L.warm.main,
                fontWeight: 700,
              }}
            >
              Quiz time!
            </div>
            <div style={{ fontSize: 14, color: L.ink.muted, marginTop: 8, fontFamily: L.font.body }}>
              Get ready...
            </div>
          </motion.div>
        )}

        {(quizState === 'reading' || quizState === 'waiting' || quizState === 'answered') && question && (
          <motion.div
            key={`q-${currentQuestionIndex}`}
            initial={{ x: 40, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            transition={{ duration: 0.3 }}
            style={{
              width: '100%',
              maxWidth: 560,
              padding: '0 24px',
              display: 'flex',
              flexDirection: 'column',
              gap: 16,
              position: 'relative',
              zIndex: 1,
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span
                style={{
                  fontSize: 11,
                  color: L.ink.muted,
                  fontFamily: L.font.mono,
                  background: L.paper.raised,
                  border: `1px solid ${L.rule.line}`,
                  padding: '3px 10px',
                  borderRadius: 6,
                }}
              >
                {currentQuestionIndex + 1} / {currentQuestions.length}
              </span>
              {quizState === 'waiting' && <TimerRing seconds={timeRemaining} />}
              {quizState === 'answered' && (
                <span style={{ fontSize: 13, color: L.success.main, fontWeight: 600, fontFamily: L.font.body }}>
                  ✓ Locked in!
                </span>
              )}
              {quizState === 'reading' && (
                <span style={{ fontSize: 12, color: selectedOption ? L.success.main : L.chalk.main, fontStyle: 'italic', fontFamily: L.font.body }}>
                  {selectedOption ? '✓ Locked in!' : 'Reading question...'}
                </span>
              )}
            </div>

            <div
              style={{
                fontSize: 24,
                fontFamily: L.font.display,
                color: L.ink.strong,
                fontWeight: 600,
                lineHeight: 1.35,
              }}
            >
              {question.question}
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {question.options.map((opt) => (
                <OptionButton
                  key={opt.label}
                  option={opt}
                  isSelected={selectedOption === opt.label}
                  isCorrect={false}
                  isRevealed={false}
                  disabled={quizState !== 'waiting' && quizState !== 'reading'}
                  onClick={() => onSelectOption(opt.label)}
                />
              ))}
            </div>
          </motion.div>
        )}

        {quizState === 'reveal' && (
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            style={{
              width: '100%',
              maxWidth: 600,
              padding: '0 24px',
              display: 'flex',
              flexDirection: 'column',
              gap: 20,
              maxHeight: '80vh',
              overflowY: 'auto',
              position: 'relative',
              zIndex: 1,
            }}
          >
            <div
              style={{
                fontSize: 28,
                fontFamily: L.font.display,
                color: L.ink.strong,
                fontWeight: 600,
                textAlign: 'center',
              }}
            >
              Results
            </div>

            {currentQuestions.map((q, idx) => {
              const answer = sceneAnswers[idx];
              const isCorrect = answer?.isCorrect ?? false;

              return (
                <motion.div
                  key={idx}
                  initial={{ opacity: 0, x: -20 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: idx * 0.15 }}
                  style={{
                    padding: 16,
                    borderRadius: 14,
                    background: L.paper.raised,
                    border: `1px solid ${isCorrect ? L.success.border : L.error.border}`,
                    boxShadow: L.shadow.card,
                  }}
                >
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 10 }}>
                    <span
                      style={{
                        width: 24,
                        height: 24,
                        borderRadius: '50%',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        background: isCorrect ? L.success.tint : L.error.tint,
                        color: isCorrect ? L.success.main : L.error.main,
                        fontSize: 12,
                        fontWeight: 700,
                        border: `1px solid ${isCorrect ? L.success.border : L.error.border}`,
                      }}
                    >
                      {isCorrect ? '✓' : '✗'}
                    </span>
                    <span style={{ fontSize: 14, color: L.ink.strong, fontFamily: L.font.body }}>
                      {q.question}
                    </span>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    {q.options.map((opt) => (
                      <OptionButton
                        key={opt.label}
                        option={opt}
                        isSelected={answer?.selected === opt.label}
                        isCorrect={opt.label === q.correct}
                        isRevealed={true}
                        disabled={true}
                        onClick={() => {}}
                      />
                    ))}
                  </div>

                  {q.explanation && (
                    <div style={{ fontSize: 12, color: L.ink.muted, marginTop: 8, fontStyle: 'italic', fontFamily: L.font.body }}>
                      {q.explanation}
                    </div>
                  )}
                </motion.div>
              );
            })}
          </motion.div>
        )}
      </motion.div>
    </AnimatePresence>
  );
}
