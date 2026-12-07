import type { ReactNode } from 'react';
import { Link as RouterLink } from 'react-router-dom';
import Box from '@mui/material/Box';
import Container from '@mui/material/Container';
import Typography from '@mui/material/Typography';
import Link from '@mui/material/Link';
import { useTheme } from '@mui/material/styles';
import BrandMark from './BrandMark';

const FOUNDERS = [
  { name: 'Mufeez Hanif', role: 'Founder' },
  { name: 'Abdul Rahman Azam', role: 'Co-founder' },
];

const PRODUCT = [
  { label: 'Subjects', href: '/#subjects' },
  { label: 'Compare', href: '/#compare' },
  { label: 'FAQ', href: '/#faq' },
];

function ColTitle({ children }: { children: ReactNode }) {
  const theme = useTheme();
  return (
    <Typography
      sx={{
        fontSize: '0.68rem',
        fontWeight: 700,
        letterSpacing: '0.14em',
        textTransform: 'uppercase',
        color: theme.palette.ink.faint,
        mb: 1.5,
      }}
    >
      {children}
    </Typography>
  );
}

export default function MarketingFooter() {
  const theme = useTheme();
  const linkSx = {
    fontSize: '0.85rem',
    color: theme.palette.ink.body,
    '&:hover': { color: theme.palette.chalk.main },
  };

  return (
    <Box
      component="footer"
      sx={{
        borderTop: `1px solid ${theme.palette.rule.line}`,
        background: theme.palette.paper.sunk,
        py: { xs: 6, md: 7 },
      }}
    >
      <Container maxWidth="lg">
        <Box
          sx={{
            display: 'flex',
            flexDirection: { xs: 'column', md: 'row' },
            justifyContent: 'space-between',
            gap: { xs: 5, md: 4 },
          }}
        >
          <Box sx={{ maxWidth: 300 }}>
            <BrandMark />
            <Typography sx={{ mt: 2, fontSize: '0.86rem', color: theme.palette.ink.muted, lineHeight: 1.7 }}>
              The visual MDCAT &amp; ECAT tutor — every concept drawn, explained, and quizzed live on a
              board, in your language.
            </Typography>
          </Box>

          <Box sx={{ display: 'flex', gap: { xs: 5, sm: 8 }, flexWrap: 'wrap' }}>
            <Box>
              <ColTitle>Product</ColTitle>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                {PRODUCT.map((p) => (
                  <Link key={p.label} href={p.href} underline="none" sx={linkSx}>
                    {p.label}
                  </Link>
                ))}
                <Link component={RouterLink} to="/start" underline="none" sx={linkSx}>
                  Start a lesson
                </Link>
              </Box>
            </Box>

            <Box>
              <ColTitle>Legal</ColTitle>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                <Link component={RouterLink} to="/terms" underline="none" sx={linkSx}>
                  Terms of Use
                </Link>
                <Link component={RouterLink} to="/terms#privacy" underline="none" sx={linkSx}>
                  Privacy
                </Link>
              </Box>
            </Box>

            <Box>
              <ColTitle>Founders</ColTitle>
              <Box sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
                {FOUNDERS.map((f) => (
                  <Box key={f.name}>
                    <Typography sx={{ fontSize: '0.85rem', color: theme.palette.ink.strong, fontWeight: 600, lineHeight: 1.3 }}>
                      {f.name}
                    </Typography>
                    <Typography sx={{ fontSize: '0.74rem', color: theme.palette.ink.muted }}>
                      {f.role}
                    </Typography>
                  </Box>
                ))}
              </Box>
            </Box>
          </Box>
        </Box>

        <Box
          sx={{
            mt: { xs: 5, md: 6 },
            pt: 3,
            borderTop: `1px solid ${theme.palette.rule.line}`,
            display: 'flex',
            flexDirection: { xs: 'column', sm: 'row' },
            justifyContent: 'space-between',
            alignItems: { xs: 'flex-start', sm: 'center' },
            gap: 1.5,
          }}
        >
          <Typography sx={{ fontSize: '0.78rem', color: theme.palette.ink.faint }}>
            © 2026 Sir Jee
          </Typography>
        </Box>
      </Container>
    </Box>
  );
}
