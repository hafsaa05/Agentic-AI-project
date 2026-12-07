/**
 * Canned lesson used by PREVIEW mode (VITE_APP_MODE=dev). Lets you open /board
 * and see the real rendering — headings, paragraphs, bullets, emphasis, two
 * diagrams and quizzes — WITHOUT calling the backend, so no tokens are spent on
 * research, lesson generation or quiz generation.
 *
 * Colors here use the backend's dark-board palette on purpose; DrawCommand
 * remaps them to the light board, exactly like a real lesson.
 */
import type { Lesson, SceneQuiz } from '../types/lesson';
import type { ServerQuizResults } from '../hooks/useVoiceSession';

/** A right-column diagram: the sun evaporating the sea (local space 300×210). */
const DIAGRAM_A = {
  block: 'diagram' as const,
  placement: 'right' as const,
  width: 300,
  height: 210,
  caption: 'Energy drives the change',
  items: [
    { type: 'circle' as const, cx: 60, cy: 60, r: 26, stroke: '#f5c842', fill: '#f5c842', strokeWidth: 2 },
    { type: 'line' as const, x1: 60, y1: 20, x2: 60, y2: 8, stroke: '#f5c842', strokeWidth: 2 },
    { type: 'line' as const, x1: 96, y1: 60, x2: 110, y2: 60, stroke: '#f5c842', strokeWidth: 2 },
    { type: 'line' as const, x1: 30, y1: 30, x2: 20, y2: 20, stroke: '#f5c842', strokeWidth: 2 },
    { type: 'text' as const, x: 60, y: 104, content: 'Sun', color: '#f5c842', fontSize: 15 },
    { type: 'rect' as const, x: 120, y: 150, w: 160, h: 44, stroke: '#5ba3e6', fill: '#5ba3e6', strokeWidth: 1, rx: 4 },
    { type: 'text' as const, x: 200, y: 142, content: 'Sea', color: '#e8e4d9', fontSize: 15 },
    { type: 'arrow' as const, x1: 175, y1: 150, x2: 150, y2: 80, stroke: '#5ba3e6', strokeWidth: 2, dash: true },
  ],
};

/** A full-width diagram: a simple 3-stage flow (local space 440×210). */
const DIAGRAM_B = {
  block: 'diagram' as const,
  placement: 'full' as const,
  width: 440,
  height: 200,
  caption: 'The process, step by step',
  items: [
    { type: 'rect' as const, x: 10, y: 70, w: 110, h: 64, stroke: '#5cb85c', fill: 'none', strokeWidth: 2, rx: 8 },
    { type: 'text' as const, x: 65, y: 107, content: 'Stage 1', color: '#5cb85c', fontSize: 15 },
    { type: 'arrow' as const, x1: 124, y1: 102, x2: 166, y2: 102, stroke: '#e8e4d9', strokeWidth: 2 },
    { type: 'rect' as const, x: 172, y: 70, w: 110, h: 64, stroke: '#5ba3e6', fill: 'none', strokeWidth: 2, rx: 8 },
    { type: 'text' as const, x: 227, y: 107, content: 'Stage 2', color: '#5ba3e6', fontSize: 15 },
    { type: 'arrow' as const, x1: 286, y1: 102, x2: 328, y2: 102, stroke: '#e8e4d9', strokeWidth: 2 },
    { type: 'rect' as const, x: 332, y: 70, w: 100, h: 64, stroke: '#e07050', fill: 'none', strokeWidth: 2, rx: 8 },
    { type: 'text' as const, x: 382, y: 107, content: 'Stage 3', color: '#e07050', fontSize: 15 },
  ],
};

const MOCK_QUIZZES: SceneQuiz[] = [
  {
    scene: 1,
    scene_title: 'How It Works',
    questions: [
      {
        question: 'Why does understanding the steps matter?',
        options: [
          { label: 'A', text: 'It scores more marks' },
          { label: 'B', text: 'It looks nicer' },
          { label: 'C', text: 'It is faster to forget' },
          { label: 'D', text: 'It avoids studying' },
        ],
        correct: 'A',
        difficulty: 'easy',
        explanation: 'Exams reward reasoning through the steps, not just the final answer.',
      },
      {
        question: 'What should you do with a long process?',
        options: [
          { label: 'A', text: 'Skip it entirely' },
          { label: 'B', text: 'Break it into labelled stages' },
          { label: 'C', text: 'Memorise it blindly' },
          { label: 'D', text: 'Ignore the order' },
        ],
        correct: 'B',
        difficulty: 'easy',
        explanation: 'Labelled stages make each step easy to recall and check.',
      },
      {
        question: 'Each stage of a process...',
        options: [
          { label: 'A', text: 'is random' },
          { label: 'B', text: 'connects to the next in order' },
          { label: 'C', text: 'can always be skipped' },
          { label: 'D', text: 'never needs a label' },
        ],
        correct: 'B',
        difficulty: 'medium',
        explanation: 'A process is a chain — order is what makes it work.',
      },
    ],
  },
  {
    scene: 2,
    scene_title: 'Key Takeaways',
    questions: [
      {
        question: 'Best way to lock in a concept?',
        options: [
          { label: 'A', text: 'Never revise it' },
          { label: 'B', text: 'Practice a past-paper MCQ' },
          { label: 'C', text: 'Read it once only' },
          { label: 'D', text: 'Avoid all quizzes' },
        ],
        correct: 'B',
        difficulty: 'easy',
        explanation: 'Active recall through practice questions makes it stick.',
      },
      {
        question: 'If a step feels tricky you should...',
        options: [
          { label: 'A', text: 'Give up on the topic' },
          { label: 'B', text: 'Ask Sir Jee to zoom in on it' },
          { label: 'C', text: 'Skip the whole chapter' },
          { label: 'D', text: 'Guess and move on' },
        ],
        correct: 'B',
        difficulty: 'easy',
        explanation: 'Zooming into the hard step is exactly what the tutor is for.',
      },
      {
        question: 'A good lesson ends with...',
        options: [
          { label: 'A', text: 'confusion' },
          { label: 'B', text: 'clear key takeaways' },
          { label: 'C', text: 'no summary' },
          { label: 'D', text: 'more myths' },
        ],
        correct: 'B',
        difficulty: 'medium',
        explanation: 'A summary of takeaways is what you carry into the exam.',
      },
    ],
  },
];

/** Build the preview lesson, lightly personalised to the typed topic. */
export function buildMockLesson(topic?: string, name?: string): Lesson {
  const T = (topic && topic.trim()) || 'this concept';
  const who = (name && name.trim()) || 'there';
  return {
    title: topic && topic.trim() ? topic.trim() : 'Sample Lesson',
    scene_count: 3,
    dsl_version: 2,
    quizzes: MOCK_QUIZZES,
    steps: [
      // ── Scene 0 ──
      {
        scene: 0,
        scene_title: 'The Big Picture',
        narration: `Hi ${who}! Let's build up ${T} from the basics.`,
        draws: [],
        blocks: [
          { block: 'heading', text: `What is ${T}?` },
          { block: 'para', text: `${T} is one of the core ideas you'll meet in MDCAT & ECAT — worth understanding deeply.`, emphasis: 'underline' },
          { block: 'para', text: 'We build it up one piece at a time, just like on a real chalkboard.', emphasis: 'none' },
        ],
      },
      {
        scene: 0,
        scene_title: 'The Big Picture',
        narration: 'Every change needs a driver — here, energy.',
        draws: [],
        blocks: [DIAGRAM_A],
      },
      // ── Scene 1 ──
      {
        scene: 1,
        scene_title: 'How It Works',
        narration: 'A common myth trips students up here.',
        draws: [],
        blocks: [
          { block: 'heading', text: 'How It Works' },
          { block: 'para', text: 'Myth: you only need to memorise the final formula.', emphasis: 'strike', color: '#e07050' },
          { block: 'bullet', text: 'Reality: understanding the steps is what scores marks.', emphasis: 'none', color: '#5cb85c', indent: 0 },
          { block: 'bullet', text: 'Break the process into stages and label each one.', emphasis: 'none', indent: 0 },
          { block: 'bullet', text: 'Each stage connects to the next, in order.', emphasis: 'none', indent: 1 },
        ],
      },
      {
        scene: 1,
        scene_title: 'How It Works',
        narration: 'Here is that process as a simple flow.',
        draws: [],
        blocks: [DIAGRAM_B],
      },
      // ── Scene 2 ──
      {
        scene: 2,
        scene_title: 'Key Takeaways',
        narration: `That's the essence of ${T}.`,
        draws: [],
        blocks: [
          { block: 'heading', text: 'Key Takeaways' },
          { block: 'bullet', text: `You now know what ${T} is and why it matters.`, emphasis: 'none', indent: 0 },
          { block: 'bullet', text: 'Practice a past-paper MCQ to lock it in.', emphasis: 'none', indent: 0 },
          { block: 'bullet', text: 'Ask Sir Jee to zoom into any step you find tricky.', emphasis: 'none', indent: 0 },
        ],
      },
    ],
  };
}

/** A believable score so PREVIEW can show the ScoreSlide (5 of 6 correct = 83%). */
export function buildMockServerResults(): ServerQuizResults {
  return {
    total_questions: 6,
    correct_count: 5,
    score: 83,
    passed: true,
    per_scene: [
      { scene: 1, scene_title: 'How It Works', correct: 3, total: 3 },
      { scene: 2, scene_title: 'Key Takeaways', correct: 2, total: 3 },
    ],
    answers: [
      { scene: 1, question_index: 0, selected: 'A', correct: 'A', is_correct: true },
      { scene: 1, question_index: 1, selected: 'B', correct: 'B', is_correct: true },
      { scene: 1, question_index: 2, selected: 'B', correct: 'B', is_correct: true },
      { scene: 2, question_index: 0, selected: 'B', correct: 'B', is_correct: true },
      { scene: 2, question_index: 1, selected: 'B', correct: 'B', is_correct: true },
      { scene: 2, question_index: 2, selected: 'A', correct: 'B', is_correct: false },
    ],
  };
}
