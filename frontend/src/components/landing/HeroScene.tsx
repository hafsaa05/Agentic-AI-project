import Box from '@mui/material/Box';
import ChalkboardHeroAnimation from './ChalkboardHeroAnimation';
import SirJeeAvatar from './SirJeeAvatar';
import { Plant, Books, Mug } from './HeroDeskProps';

/**
 * The hero "classroom desk" scene: the live smart-board on a warm wooden desk,
 * Sir Jee teaching beside it, with a plant, a stack of books, and his mug in
 * the foreground. Everything is DOM/SVG so it stays crisp and animates.
 */
export default function HeroScene() {
  return (
    <Box
      sx={{
        position: 'relative',
        width: '100%',
        mx: 'auto',
        maxWidth: { xs: 440, md: 'none' },
        height: { xs: 420, sm: 500, md: 560 },
      }}
    >
      {/* warm glow behind the board */}
      <Box
        aria-hidden
        sx={{
          position: 'absolute',
          inset: '-4% -8% 8% -4%',
          background: 'radial-gradient(58% 58% at 58% 42%, rgba(225,124,52,0.12), transparent 72%)',
          filter: 'blur(6px)',
          zIndex: 0,
        }}
      />

      {/* wooden desk */}
      <Box aria-hidden sx={{ position: 'absolute', left: { xs: -24, md: -70 }, right: { xs: -24, md: -90 }, bottom: 0, zIndex: 4 }}>
        <Box
          sx={{
            height: { xs: 24, md: 30 },
            background: 'linear-gradient(180deg, #DB9E60 0%, #C6864A 100%)',
            borderTopLeftRadius: 8,
            borderTopRightRadius: 8,
            boxShadow: 'inset 0 2px 0 rgba(255,255,255,0.30)',
          }}
        />
        <Box sx={{ height: { xs: 14, md: 18 }, background: 'linear-gradient(180deg, #9A6636 0%, #7C4E28 100%)' }} />
      </Box>

      {/* live smart-board */}
      <Box
        sx={{
          position: 'absolute',
          zIndex: 2,
          left: { xs: '1%', md: 0 },
          top: { xs: 6, md: 30 },
          width: { xs: '80%', sm: '72%', md: 442 },
        }}
      >
        <ChalkboardHeroAnimation />
      </Box>

      {/* the mascot — clean cutout, pen raised, standing behind the desk (zIndex < desk) */}
      <SirJeeAvatar
        pose="point"
        alt="Sir Jee pointing at the board"
        float={false}
        width={{ xs: 158, sm: 210, md: 286 }}
        sx={{
          position: 'absolute',
          zIndex: 3,
          right: { xs: -34, md: -54 },
          bottom: { xs: 12, md: 18 },
        }}
      />

      {/* foreground desk props */}
      <Plant
        sx={{ display: { xs: 'none', sm: 'block' }, zIndex: 5, left: { sm: -6, md: -44 }, bottom: { sm: 26, md: 32 } }}
        width={{ sm: 78, md: 106 }}
      />
      <Books
        sx={{ display: { xs: 'none', sm: 'block' }, zIndex: 5, left: { sm: '16%', md: 150 }, bottom: { sm: 30, md: 34 } }}
        width={{ sm: 116, md: 150 }}
      />
      <Mug
        sx={{ display: { xs: 'none', sm: 'block' }, zIndex: 6, right: { sm: 4, md: 44 }, bottom: { sm: 30, md: 36 } }}
        width={{ sm: 74, md: 96 }}
      />
    </Box>
  );
}
