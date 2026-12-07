/* The gate's promise: nothing runs before the voice has said it, and nothing
   queued is ever silently lost. The pause bug this replaces was the first half
   failing; a lesson that stops halfway would be the second. */

import { describe, expect, it, vi } from 'vitest';
import { createPlayGate } from './playGate';

describe('createPlayGate', () => {
  it('holds work until the play head reaches it', () => {
    const gate = createPlayGate();
    const run = vi.fn();
    gate.push(12, run);

    gate.drain(0);
    gate.drain(11.99);
    expect(run).not.toHaveBeenCalled();

    gate.drain(12);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('releases at the head exactly, so a frame stamped at 0 runs at once', () => {
    // The lesson's first advance_step arrives before any audio exists.
    const gate = createPlayGate();
    const run = vi.fn();
    gate.push(0, run);
    gate.drain(0);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('keeps arrival order for frames at the same position', () => {
    // turn_complete and the advance_step after it share a boundary; dismissing
    // the quiz reveal has to happen before the board moves on.
    const gate = createPlayGate();
    const order: string[] = [];
    gate.push(5, () => order.push('turn_complete'));
    gate.push(5, () => order.push('advance_step'));
    gate.drain(5);
    expect(order).toEqual(['turn_complete', 'advance_step']);
  });

  it('releases only as far as the head, and no further', () => {
    const gate = createPlayGate();
    const fired: number[] = [];
    [4, 9, 30, 61].forEach((at) => gate.push(at, () => fired.push(at)));

    gate.drain(10);
    expect(fired).toEqual([4, 9]);
    expect(gate.size()).toBe(2);

    gate.drain(61);
    expect(fired).toEqual([4, 9, 30, 61]);
    expect(gate.size()).toBe(0);
  });

  it('never runs anything while the play head is frozen', () => {
    // A suspended AudioContext stops reporting: the head simply stops moving,
    // however much narration arrives behind it. This is the whole pause fix.
    const gate = createPlayGate();
    const fired: number[] = [];
    gate.push(20, () => fired.push(20)); // step 4
    gate.push(48, () => fired.push(48)); // step 5
    gate.push(75, () => fired.push(75)); // narration_complete

    for (let tick = 0; tick < 5000; tick++) gate.drain(14.5);
    expect(fired).toEqual([]);

    // Resumed: the queue plays out with the audio, in order.
    gate.drain(20);
    expect(fired).toEqual([20]);
    gate.drain(48);
    gate.drain(75);
    expect(fired).toEqual([20, 48, 75]);
  });

  it('does not strand the queue behind a handler that throws', () => {
    const gate = createPlayGate();
    const after = vi.fn();
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {});
    gate.push(1, () => { throw new Error('bad handler'); });
    gate.push(2, after);

    expect(() => gate.drain(5)).not.toThrow();
    expect(after).toHaveBeenCalledTimes(1);
    expect(gate.size()).toBe(0);
    spy.mockRestore();
  });

  it('runs each entry exactly once, however often it is drained', () => {
    const gate = createPlayGate();
    const run = vi.fn();
    gate.push(3, run);
    for (let i = 0; i < 100; i++) gate.drain(9);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('drops the queue on clear, so a new session cannot inherit it', () => {
    // A restart resets the audio clock to zero; anything still filed here
    // belongs to audio that no longer exists and would all fire at once.
    const gate = createPlayGate();
    const run = vi.fn();
    gate.push(40, run);
    gate.clear();
    expect(gate.size()).toBe(0);
    gate.drain(1000);
    expect(run).not.toHaveBeenCalled();
  });

  it('survives a head that jumps backwards', () => {
    const gate = createPlayGate();
    const run = vi.fn();
    gate.push(10, run);
    gate.drain(50);
    expect(run).toHaveBeenCalledTimes(1);
    gate.drain(0);
    expect(run).toHaveBeenCalledTimes(1);
  });
});
