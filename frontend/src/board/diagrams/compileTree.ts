/* tree — a hierarchy at most three deep: root → branch → leaf (taxonomy,
   classification, org chart, decision tree, causes-of-X). Widths are computed
   bottom-up so each subtree owns a slice of the canvas that nothing else can
   enter — siblings cannot overlap by construction. */

import type { DiagramBlock, DrawCommand, RoleName, TreeBranch, TreeNode } from '../../types/lesson';
import { measureTextWidth } from '../measure';
import type { AmbientSlot } from '../rigs/ambient';
import { type CompiledDiagram, tagWalk, fitText, MUTED_STROKE, r1, roleColors } from './contract';

const NODE_H = 30;
const NODE_PAD = 20;
const MIN_NODE_W = 62;
const LEAF_GAP = 12;
const BRANCH_GAP = 22;
const ROW_GAP = 34;
const ROOT_FS = 14;
const BRANCH_FS = 13;
const LEAF_FS = 11.5;
/* Board content band (MARGIN_R - MARGIN_L in layoutEngine.ts). Past this the
   layout engine scales the diagram down, so the compiler reflows instead. */
const MAX_W = 640;

interface Branch {
  text: string;
  role: RoleName | null;
  children: string[];
}

const DEFAULT_ROLES: RoleName[] = ['water', 'plant', 'energy', 'biology'];

const nodeW = (text: string, fs: number) => Math.max(MIN_NODE_W, measureTextWidth(text, fs, 600) + NODE_PAD);

function cleanBranches(block: DiagramBlock): Branch[] {
  return (block.branches ?? [])
    .map((b: TreeBranch | string) => {
      if (typeof b === 'string') return { text: b.trim(), role: null, children: [] };
      if (!b || typeof b.text !== 'string' || !b.text.trim()) return null;
      const children = (Array.isArray(b.children) ? b.children : [])
        .filter((c): c is string => typeof c === 'string' && c.trim().length > 0)
        .map((c) => c.trim())
        .slice(0, 3);
      return { text: b.text.trim(), role: b.role ?? null, children };
    })
    .filter((b): b is Branch => b !== null && b.text.length > 0)
    .slice(0, 4);
}

function pushNode(
  items: DrawCommand[], text: string, cx: number, y: number, w: number, fs: number, role: RoleName | null, fallback: RoleName,
): void {
  const colors = roleColors(role, fallback);
  items.push({
    type: 'rect', x: r1(cx - w / 2), y: r1(y), w: r1(w), h: NODE_H, rx: 7,
    stroke: colors.stroke, fill: colors.fill, strokeWidth: 2,
  });
  items.push({
    type: 'text', x: r1(cx), y: r1(y + NODE_H / 2 + 4.5),
    content: fitText(text, fs, w - NODE_PAD + 8, 600), color: colors.onFill, fontSize: fs,
  });
}

/** Elbow connector: down from the parent, across, then down into the child. */
function pushElbow(items: DrawCommand[], px: number, py: number, kx: number, ky: number): void {
  const mid = (py + ky) / 2;
  items.push({
    type: 'path',
    d: `M${r1(px)} ${r1(py)} V${r1(mid)} H${r1(kx)} V${r1(ky)}`,
    stroke: MUTED_STROKE, fill: 'none', strokeWidth: 1.5,
  });
}

export function compileTree(block: DiagramBlock): CompiledDiagram | null {
  const branches = cleanBranches(block);
  if (!branches.length) return null;
  // The declared type is TreeNode, but payloads reach here straight from JSON —
  // a bare string root is the near-miss worth absorbing rather than rejecting.
  const rootRaw = block.root as TreeNode | string | null | undefined;
  const rootNode: TreeNode | null =
    typeof rootRaw === 'string' ? { text: rootRaw }
    : rootRaw && typeof rootRaw.text === 'string' ? rootRaw
    : null;
  const rootText = rootNode?.text.trim() ?? '';
  if (!rootText) return null;
  const rootRole = rootNode?.role ?? null;

  // Bottom-up: a branch's slot is the wider of its own box and its leaf row.
  const leafWs = branches.map((b) => b.children.map((c) => nodeW(c, LEAF_FS)));
  const branchWs = branches.map((b) => nodeW(b.text, BRANCH_FS));
  const rowSlots = branches.map((_b, i) => {
    const leavesW = leafWs[i].length
      ? leafWs[i].reduce((a, c) => a + c, 0) + (leafWs[i].length - 1) * LEAF_GAP
      : 0;
    return Math.max(branchWs[i], leavesW);
  });
  const rowW = rowSlots.reduce((a, s) => a + s, 0) + (branches.length - 1) * BRANCH_GAP;

  /* Leaves side by side read best, but a full tree of long leaf names runs
     several times wider than the board — and the layout engine would answer by
     scaling the whole thing below the legibility floor. Past MAX_W the leaves
     stack under their branch instead: the slot becomes the WIDEST leaf rather
     than the SUM of them, which is what brings the tree back onto the board. */
  const stackLeaves = rowW > MAX_W;
  const slotWs = stackLeaves
    ? branches.map((_b, i) => Math.max(branchWs[i], ...(leafWs[i].length ? leafWs[i] : [0])))
    : rowSlots;

  /* Stacking is usually enough, but four max-length branch names alone still
     overrun the band. Squeeze the slots proportionally into what is left: the
     node labels then ellipsize (pushNode fits text to its box), which keeps
     them at full size instead of the layout engine shrinking the whole tree. */
  const gaps = (branches.length - 1) * BRANCH_GAP;
  const slotSum = slotWs.reduce((a, s) => a + s, 0);
  if (slotSum + gaps > MAX_W) {
    const k = (MAX_W - gaps) / slotSum;
    for (let i = 0; i < slotWs.length; i++) {
      slotWs[i] = Math.max(MIN_NODE_W, slotWs[i] * k);
      branchWs[i] = Math.min(branchWs[i], slotWs[i]);
      leafWs[i] = leafWs[i].map((w) => Math.min(w, slotWs[i]));
    }
  }

  const W = slotWs.reduce((a, s) => a + s, 0) + gaps;
  const maxLeaves = Math.max(0, ...leafWs.map((l) => l.length));
  const rowY = { root: 0, branch: NODE_H + ROW_GAP, leaf: (NODE_H + ROW_GAP) * 2 };
  const H = maxLeaves
    ? stackLeaves
      ? rowY.leaf + maxLeaves * NODE_H + (maxLeaves - 1) * LEAF_GAP
      : rowY.leaf + NODE_H
    : rowY.branch + NODE_H;

  const items: DrawCommand[] = [];
  const rootW = nodeW(rootText, ROOT_FS);
  const rootCx = W / 2;

  let x = 0;
  branches.forEach((branch, i) => {
    const w0 = items.length;
    const slot = slotWs[i];
    const branchCx = x + slot / 2;
    pushElbow(items, rootCx, rowY.root + NODE_H, branchCx, rowY.branch);

    if (stackLeaves) {
      branch.children.forEach((child, ci) => {
        const cw = leafWs[i][ci];
        const ly = rowY.leaf + ci * (NODE_H + LEAF_GAP);
        pushElbow(items, branchCx, ci === 0 ? rowY.branch + NODE_H : ly - LEAF_GAP, branchCx, ly);
        pushNode(items, child, branchCx, ly, cw, LEAF_FS, null, 'muted');
      });
    } else {
      let lx = branchCx - (leafWs[i].reduce((a, c) => a + c, 0) + Math.max(0, leafWs[i].length - 1) * LEAF_GAP) / 2;
      branch.children.forEach((child, ci) => {
        const cw = leafWs[i][ci];
        const leafCx = lx + cw / 2;
        pushElbow(items, branchCx, rowY.branch + NODE_H, leafCx, rowY.leaf);
        pushNode(items, child, leafCx, rowY.leaf, cw, LEAF_FS, null, 'muted');
        lx += cw + LEAF_GAP;
      });
    }

    pushNode(items, branch.text, branchCx, rowY.branch, branchWs[i], BRANCH_FS, branch.role, DEFAULT_ROLES[i % DEFAULT_ROLES.length]);
    x += slot + BRANCH_GAP;
    tagWalk(items, w0, `m${i}`);
  });

  pushNode(items, rootText, rootCx, rowY.root, rootW, ROOT_FS, rootRole, 'ink');

  // The root box can be wider than the branch row it sits over; widen the
  // reported box (and shift everything right) rather than let it hang out.
  const overhang = Math.max(0, rootW / 2 - rootCx);
  if (overhang > 0) {
    for (const item of items) {
      if ('x' in item && typeof item.x === 'number') item.x = r1(item.x + overhang);
      if ('cx' in item && typeof item.cx === 'number') item.cx = r1(item.cx + overhang);
      if ('d' in item && typeof item.d === 'string') {
        item.d = item.d.replace(/([MH])(-?[\d.]+)/g, (_m, c, n) => `${c}${r1(Number(n) + overhang)}`);
      }
    }
  }

  const width = r1(Math.max(W, rootW));
  // A roadmap ("you are here": one branch highlighted) is not what the teacher
  // is talking through: the light rests on where the lesson is, and the
  // narration does not move it.
  const here = branches.findIndex((b) => b.role === 'highlight');
  // Dashes run down every branch line, from the root out to the leaves.
  const ambient: Record<string, AmbientSlot> = {};
  items.forEach((item, k) => {
    if (item.type === 'path' && item.fill === 'none') {
      item.amb = `f${k}`;
      ambient[`f${k}`] = { kind: 'flow' };
    }
  });
  return {
    width, height: r1(H), items, rightEligible: width <= 300,
    walk: branches.map((b) => [b.text, ...b.children].join(' ')),
    walkFocus: here >= 0 ? here : undefined,
    ambient,
  };
}
