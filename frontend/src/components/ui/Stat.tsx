import Box from '@mui/material/Box';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';

interface StatProps {
  value: string;
  label: string;
}

/** Big number + caption, for proof/metric rows. */
export default function Stat({ value, label }: StatProps) {
  const theme = useTheme();
  return (
    <Box>
      <Typography
        sx={{
          fontFamily: '"Fraunces", serif',
          fontWeight: 800,
          fontSize: { xs: '1.9rem', md: '2.3rem' },
          lineHeight: 1,
          letterSpacing: '-0.02em',
          color: theme.palette.chalk.main,
        }}
      >
        {value}
      </Typography>
      <Typography
        sx={{
          mt: 0.75,
          fontSize: '0.82rem',
          color: theme.palette.ink.muted,
          lineHeight: 1.4,
        }}
      >
        {label}
      </Typography>
    </Box>
  );
}
