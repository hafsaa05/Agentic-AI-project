import { Link, useParams } from 'react-router-dom';
import { useCachedLesson } from '../hooks/useCachedLesson';
import { L } from '../theme/lessonTokens';
import BoardPage from './BoardPage';

export default function LessonByIdPage() {
  const { lessonId = '' } = useParams<{ lessonId: string }>();
  const lessonState = useCachedLesson(lessonId);

  if (lessonState.status === 'success') {
    return <BoardPage key={lessonId} cachedLesson={lessonState.lesson} />;
  }

  return (
    <div className="paper-bg" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: '100vh', gap: 16, background: L.paper.base, color: L.ink.body, fontFamily: L.font.body, padding: '0 24px' }}>
      {lessonState.status === 'loading' ? (
        <p role="status" style={{ fontFamily: L.font.display, fontSize: 20 }}>Opening your lesson…</p>
      ) : (
        <>
          <p role="alert" style={{ fontSize: 18, textAlign: 'center', maxWidth: 440, lineHeight: 1.6 }}>{lessonState.message}</p>
          <button onClick={lessonState.retry} style={{ padding: '12px 28px', borderRadius: 14, background: L.warm.main, border: 'none', color: '#FDFBF6', cursor: 'pointer', fontSize: 14, fontWeight: 700, fontFamily: L.font.body }}>Try again</button>
        </>
      )}
      <Link to="/" style={{ color: L.chalk.main, padding: 12 }}>Back to homepage</Link>
    </div>
  );
}
