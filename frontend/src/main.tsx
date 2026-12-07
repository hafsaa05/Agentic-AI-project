import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import { ThemeProvider } from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import { Toaster } from 'sonner';
import theme from './theme';
import App from './App';
import './styles/global.scss';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <ThemeProvider theme={theme}>
        <CssBaseline />
        <App />
        <Toaster
          position="top-right"
          toastOptions={{
            style: {
              fontFamily: '"IBM Plex Sans", system-ui, sans-serif',
              fontSize: '0.875rem',
              borderRadius: '12px',
              border: '1px solid #E7E0D5',
              boxShadow: '0 12px 36px rgba(28,25,23,0.12)',
            },
          }}
          richColors
        />
      </ThemeProvider>
    </BrowserRouter>
  </StrictMode>,
);
