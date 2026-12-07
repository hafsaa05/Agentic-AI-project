import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';
import { toast } from 'sonner';
import { useAuth } from '../../contexts/AuthContext';
import BrandMark from './BrandMark';
import Button from '../ui/Button';

interface MarketingNavbarProps {
  /** Show the section anchors + CTA (landing only). */
  showAnchors?: boolean;
}

const LINKS = [
  { label: 'Features', href: '#experience' },
  { label: 'Subjects', href: '#subjects' },
  { label: 'Pricing', href: '#compare' },
  { label: 'FAQs', href: '#faq' },
];

export default function MarketingNavbar({ showAnchors = false }: MarketingNavbarProps) {
  const theme = useTheme();
  const { user, logout } = useAuth();

  return (
    <Box
      component="nav"
      sx={{
        position: 'sticky',
        top: 0,
        zIndex: 100,
        background: 'rgba(248,241,231,0.72)',
        backdropFilter: 'blur(14px)',
        WebkitBackdropFilter: 'blur(14px)',
        borderBottom: `1px solid rgba(231,218,198,0.6)`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        px: { xs: 2.5, md: 6 },
        py: 1.5,
      }}
    >
      <Box component={RouterLink} to="/" sx={{ textDecoration: 'none' }}>
        <BrandMark />
      </Box>

      {/* centered section anchors */}
      {showAnchors && (
        <Box sx={{ display: { xs: 'none', md: 'flex' }, alignItems: 'center', gap: 4 }}>
          {LINKS.map((l) => (
            <Box
              key={l.href}
              component="a"
              href={l.href}
              sx={{
                fontSize: '0.9rem',
                fontWeight: 500,
                color: theme.palette.ink.body,
                textDecoration: 'none',
                transition: 'color 0.18s',
                '&:hover': { color: theme.palette.warm.main },
              }}
            >
              {l.label}
            </Box>
          ))}
        </Box>
      )}

      <Box sx={{ display: 'flex', alignItems: 'center', gap: { xs: 1, md: 1.75 } }}>
        <Box
          component={RouterLink}
          to="/connect"
          sx={{
            display: { xs: 'none', md: 'block' },
            fontSize: '0.9rem',
            fontWeight: 600,
            color: theme.palette.ink.body,
            textDecoration: 'none',
            '&:hover': { color: theme.palette.warm.main },
          }}
        >
          Connect your AI
        </Box>
        {user ? (
          <>
            <Box
              sx={{
                display: { xs: 'none', sm: 'flex' },
                alignItems: 'center',
                gap: 1,
                pl: 0.75,
                pr: 1.75,
                py: 0.5,
                borderRadius: '999px',
                border: `1px solid ${theme.palette.rule.line}`,
                background: theme.palette.paper.raised,
              }}
            >
              <Box
                sx={{
                  width: 24,
                  height: 24,
                  borderRadius: '50%',
                  background: theme.palette.chalk.main,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                <Typography sx={{ fontSize: '0.7rem', color: '#fff', fontWeight: 700, lineHeight: 1 }}>
                  {user.name[0].toUpperCase()}
                </Typography>
              </Box>
              <Typography sx={{ fontSize: '0.82rem', color: theme.palette.ink.strong, fontWeight: 600 }}>
                {user.name}
              </Typography>
            </Box>
            <Box
              component="button"
              onClick={() => {
                logout();
                toast.success('Signed out');
              }}
              sx={{
                px: 1.75,
                py: 0.7,
                borderRadius: '999px',
                border: `1px solid ${theme.palette.rule.line}`,
                background: 'transparent',
                color: theme.palette.ink.muted,
                fontSize: '0.78rem',
                fontWeight: 600,
                cursor: 'pointer',
                fontFamily: '"IBM Plex Sans", sans-serif',
                transition: 'all 0.18s',
                '&:hover': {
                  borderColor: 'rgba(220,38,38,0.4)',
                  color: '#DC2626',
                  background: 'rgba(220,38,38,0.04)',
                },
              }}
            >
              Sign out
            </Box>
          </>
        ) : (
          <>
            <Box
              component={RouterLink}
              to="/auth"
              sx={{
                display: { xs: 'none', sm: 'block' },
                fontSize: '0.9rem',
                fontWeight: 600,
                color: theme.palette.ink.body,
                textDecoration: 'none',
                '&:hover': { color: theme.palette.warm.main },
              }}
            >
              Sign in
            </Box>
            <Button component={RouterLink} to="/start" variant="accent" size="md">
              Get Started
            </Button>
          </>
        )}
      </Box>
    </Box>
  );
}
