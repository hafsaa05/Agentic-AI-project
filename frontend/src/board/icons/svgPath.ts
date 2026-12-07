/* Bake a uniform scale + translate into SVG path data.

   Diagram items cannot carry their own transform: the layout engine stamps one
   placement transform on every item (emitDiagramItems), and bounds, audit and
   PDF export read raw coordinates. So an icon authored in a 24x24 box is moved
   onto the board by rewriting its numbers, not by wrapping it.

   Output uses only absolute M L C Q A Z — H/V become L and the smooth S/T forms
   are expanded with their reflected control point — so every consumer that
   parses paths (pathBBox in audit.ts included) sees the plainest grammar. */

const ARITY: Record<string, number> = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0 };

type Tok = string | number;

/** Tokenize, reading arc flags as single digits: Material icons write
    `a1 1 0 011 1`, where "011" is two flags and a coordinate, not eleven. */
function tokenize(d: string): Tok[] {
  const out: Tok[] = [];
  const num = /^[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?/;
  let i = 0;
  let cmd = '';
  let argIdx = 0;
  while (i < d.length) {
    const ch = d[i];
    if (/[\s,]/.test(ch)) { i++; continue; }
    if (/[A-Za-z]/.test(ch)) {
      out.push(ch);
      cmd = ch.toUpperCase();
      argIdx = 0;
      i++;
      continue;
    }
    const pos = cmd === 'A' ? argIdx % 7 : -1;
    if (pos === 3 || pos === 4) {
      out.push(ch === '1' ? 1 : 0);
      i++;
    } else {
      const m = d.slice(i).match(num);
      if (!m) throw new Error(`bad path data near "${d.slice(i, i + 12)}"`);
      out.push(Number(m[0]));
      i += m[0].length;
    }
    argIdx++;
  }
  return out;
}

const f = (n: number) => String(Math.round(n * 100) / 100);

export function transformPath(d: string, scale: number, tx: number, ty: number): string {
  const toks = tokenize(d);
  const X = (x: number) => f(x * scale + tx);
  const Y = (y: number) => f(y * scale + ty);
  const out: string[] = [];
  let cx = 0, cy = 0, sx = 0, sy = 0;
  let lastCtrl: [number, number] | null = null; // for S
  let lastQ: [number, number] | null = null; // for T
  let cmd = '';
  let i = 0;
  while (i < toks.length) {
    const t = toks[i];
    if (typeof t === 'string') {
      cmd = t;
      i++;
      if (cmd === 'Z' || cmd === 'z') {
        out.push('Z');
        cx = sx; cy = sy;
        lastCtrl = lastQ = null;
        continue;
      }
    } else if (!cmd) {
      throw new Error('path data does not start with a command');
    }
    const up = cmd.toUpperCase();
    const n = ARITY[up];
    const a = toks.slice(i, i + n) as number[];
    if (a.length < n || a.some((v) => typeof v !== 'number')) throw new Error(`truncated ${cmd} in path data`);
    i += n;
    const rel = cmd !== up;
    const ox = rel ? cx : 0, oy = rel ? cy : 0;
    let ctrl: [number, number] | null = null;
    let q: [number, number] | null = null;
    switch (up) {
      case 'M':
        cx = a[0] + ox; cy = a[1] + oy; sx = cx; sy = cy;
        out.push(`M${X(cx)} ${Y(cy)}`);
        cmd = rel ? 'l' : 'L'; // implicit lineto after moveto
        break;
      case 'L':
        cx = a[0] + ox; cy = a[1] + oy;
        out.push(`L${X(cx)} ${Y(cy)}`);
        break;
      case 'H':
        cx = a[0] + (rel ? cx : 0);
        out.push(`L${X(cx)} ${Y(cy)}`);
        break;
      case 'V':
        cy = a[0] + (rel ? cy : 0);
        out.push(`L${X(cx)} ${Y(cy)}`);
        break;
      case 'C': {
        const p = [a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy, a[4] + ox, a[5] + oy];
        out.push(`C${X(p[0])} ${Y(p[1])} ${X(p[2])} ${Y(p[3])} ${X(p[4])} ${Y(p[5])}`);
        ctrl = [p[2], p[3]]; cx = p[4]; cy = p[5];
        break;
      }
      case 'S': {
        const c1: [number, number] = lastCtrl ? [2 * cx - lastCtrl[0], 2 * cy - lastCtrl[1]] : [cx, cy];
        const p = [a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy];
        out.push(`C${X(c1[0])} ${Y(c1[1])} ${X(p[0])} ${Y(p[1])} ${X(p[2])} ${Y(p[3])}`);
        ctrl = [p[0], p[1]]; cx = p[2]; cy = p[3];
        break;
      }
      case 'Q': {
        const p = [a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy];
        out.push(`Q${X(p[0])} ${Y(p[1])} ${X(p[2])} ${Y(p[3])}`);
        q = [p[0], p[1]]; cx = p[2]; cy = p[3];
        break;
      }
      case 'T': {
        const c: [number, number] = lastQ ? [2 * cx - lastQ[0], 2 * cy - lastQ[1]] : [cx, cy];
        const ex = a[0] + ox, ey = a[1] + oy;
        out.push(`Q${X(c[0])} ${Y(c[1])} ${X(ex)} ${Y(ey)}`);
        q = c; cx = ex; cy = ey;
        break;
      }
      case 'A': {
        const ex = a[5] + ox, ey = a[6] + oy;
        out.push(`A${f(a[0] * scale)} ${f(a[1] * scale)} ${f(a[2])} ${a[3]} ${a[4]} ${X(ex)} ${Y(ey)}`);
        cx = ex; cy = ey;
        break;
      }
    }
    lastCtrl = ctrl;
    lastQ = q;
  }
  return out.join('');
}
