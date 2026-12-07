import { Routes, Route } from 'react-router-dom';
import LandingPage from './pages/LandingPage';
import StartPage from './pages/StartPage';
import BoardPage from './pages/BoardPage';
import LessonByIdPage from './pages/LessonByIdPage';
import TermsPage from './pages/TermsPage';
import AuthPage from './pages/AuthPage';
import AdminPage from './pages/AdminPage';
import ReplayPage from './pages/ReplayPage';
import LiveFigurePage from './pages/LiveFigurePage';
import ConnectPage from './pages/ConnectPage';
import { AuthProvider } from './contexts/AuthContext';
import { usePageTracking } from './hooks/usePageTracking';

function AppRoutes() {
  usePageTracking();
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/start" element={<StartPage />} />
      <Route path="/board/:topic" element={<BoardPage />} />
      <Route path="/lesson/:lessonId" element={<LessonByIdPage />} />
      <Route path="/terms" element={<TermsPage />} />
      <Route path="/auth" element={<AuthPage />} />
      <Route path="/connect" element={<ConnectPage />} />
      <Route path="/admin" element={<AdminPage />} />
      <Route path="/admin/replay/:recordingId" element={<ReplayPage />} />
      <Route path="/dashboard" element={<AdminPage />} />
      <Route path="/live" element={<LiveFigurePage />} />
    </Routes>
  );
}

function App() {
  return (
    <AuthProvider>
      <AppRoutes />
    </AuthProvider>
  );
}

export default App;
