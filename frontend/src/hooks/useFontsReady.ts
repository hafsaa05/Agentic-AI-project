import { useEffect, useState } from 'react';

/** True once the document's fonts (incl. Caveat) are loaded — until then,
    canvas measureText falls back to a system font and widths are wrong. */
export function useFontsReady(): boolean {
  const [ready, setReady] = useState(
    () => typeof document !== 'undefined' && document.fonts?.status === 'loaded',
  );

  useEffect(() => {
    if (ready || typeof document === 'undefined' || !document.fonts?.ready) return;
    let mounted = true;
    document.fonts.ready.then(() => {
      if (mounted) setReady(true);
    });
    return () => {
      mounted = false;
    };
  }, [ready]);

  return ready;
}
