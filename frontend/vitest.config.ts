import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'node',
    // `scripts/` holds the diagram contact-sheet generator. It runs with the
    // suite on purpose: it asserts every kind compiles clean AND refreshes
    // diagram-gallery.html, so the visual check is never stale.
    include: ['src/**/*.test.ts', 'scripts/**/*.test.ts'],
    server: {
      deps: {
        // three-svg-renderer (the kit3:compare harness only) pulls in
        // three-mesh-bvh, whose published entry is a UMD bundle. Left external,
        // that bundle takes its browser-global branch under Vite's SSR
        // transform and gets `undefined` for THREE, so it dies on the first
        // `THREE.Vector3`. Inlining makes Vite resolve its real ESM imports.
        inline: ['three-svg-renderer', 'three-mesh-bvh', 'three-mesh-halfedge'],
      },
    },
  },
});
