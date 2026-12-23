// Guided game controller: walks the script, lets through only the action the current step
// asks for, plays the rival's scripted turns, and tells the coach overlay what to show.

import type { Action, Color, GameView } from '../engine';
import type { GameSession, PlayedAction } from '../game/session.svelte';
import { applyPosition } from './position';
import { CHAPTERS, STEPS, type Anchor, type Step } from './script';

const AUTO_NEXT = 650;
const RIVAL_DELAY = 800;
const DEFAULT_STORAGE_KEY = 'harmonies.tutorial';

export interface TutorialProgress {
  /** Furthest chapter index reached. */
  chapter: number;
  done: boolean;
}

export function loadProgress(storageKey = DEFAULT_STORAGE_KEY): TutorialProgress {
  try {
    return {
      chapter: 0,
      done: false,
      ...JSON.parse(localStorage.getItem(storageKey) ?? '{}')
    };
  } catch {
    return { chapter: 0, done: false };
  }
}

function saveProgress(update: Partial<TutorialProgress>, storageKey = DEFAULT_STORAGE_KEY) {
  try {
    const current = loadProgress(storageKey);
    const next = {
      ...current,
      ...update,
      chapter: Math.max(current.chapter, update.chapter ?? 0)
    };
    localStorage.setItem(storageKey, JSON.stringify(next));
  } catch {
    // Private browsing: progress simply is not remembered.
  }
}

export class Guide {
  index = $state(0);
  /**
   * 'doing': waiting for the learner; 'playing': the rival's scripted turn is running;
   * 'done': the step is finished and waits for Next.
   */
  phase = $state<'doing' | 'playing' | 'done'>('doing');
  hint = $state<string | null>(null);
  /** Incremented on every refused click, to shake the coach card. */
  shake = $state(0);
  /** Token placements of the current step that are still to be made. */
  remaining = $state.raw<{ color: Color; hex: number }[]>([]);

  private timers: ReturnType<typeof setTimeout>[] = [];
  private alive = true;
  private storageKey: string;

  constructor(
    readonly session: GameSession,
    start = 0,
    readonly script: { chapters: typeof CHAPTERS; steps: Step[] } = {
      chapters: CHAPTERS,
      steps: STEPS
    },
    storageKey = DEFAULT_STORAGE_KEY
  ) {
    this.storageKey = storageKey;
    session.autoBot = false;
    session.allowUndo = false;
    session.botDelay = RIVAL_DELAY;
    session.gate = (action, view) => this.judge(action, view);
    session.onRejected = (reason) => {
      this.hint = reason;
      this.shake++;
    };
    session.onPlayed = (played) => this.played(played);
    this.goto(start);
  }

  destroy() {
    this.alive = false;
    this.clearTimers();
    const s = this.session;
    s.gate = null;
    s.onRejected = null;
    s.onPlayed = null;
    s.hexFilter = null;
    s.scripted = null;
  }

  get step(): Step {
    return this.script.steps[this.index];
  }

  get total(): number {
    return this.script.steps.length;
  }

  get chapterIndex(): number {
    return this.script.chapters.findIndex((c) => c.id === this.step.chapter);
  }

  get isLast(): boolean {
    return this.index === this.script.steps.length - 1;
  }

  /** Next is offered on explanations and once an action or the rival's turn is finished. */
  get canNext(): boolean {
    if (this.isLast) return false;
    const kind = this.step.kind;
    if (kind === 'explain') return true;
    return this.phase === 'done';
  }

  /** What the coach card says: the praise once the step is done, otherwise the instruction. */
  get body(): string {
    const step = this.step;
    if (this.phase === 'done' && 'praise' in step && step.praise) return step.praise;
    return step.body;
  }

  /** What the coach points at; while placing tokens, the spaces still to fill. */
  get anchors(): Anchor[] {
    const step = this.step;
    if (this.phase === 'done' && step.doneAnchors) return step.doneAnchors;
    if (step.kind === 'place' && this.phase === 'doing') {
      const held = this.heldColor();
      const wanted = step.ordered ? this.remaining.slice(0, 1) : this.remaining;
      const hexes = new Set(wanted.filter((p) => !held || p.color === held).map((p) => p.hex));
      return hexes.size > 0 ? [...hexes].map((hex) => ({ hex })) : ['tray'];
    }
    if (step.kind === 'cube' && this.phase === 'doing') {
      return this.session.activeCard === step.spot ? [{ hex: step.hex }] : [`my-card-${step.spot}`];
    }
    return step.anchors ?? [];
  }

  /** Highlights the coach asks the table for (where a kind of points comes from). */
  get scoreFocus() {
    const step = this.step;
    if (!step.scoreFocus) return null;
    const acting = step.kind !== 'explain' && this.phase !== 'done';
    return acting ? null : step.scoreFocus;
  }

  /** The placements allowed right now: all that remain, or only the next when ordered. */
  private wanted() {
    const step = this.step;
    return step.kind === 'place' && step.ordered ? this.remaining.slice(0, 1) : this.remaining;
  }

  /** In an ordered step, put the right token in the learner's hand. */
  private holdWanted() {
    const step = this.step;
    if (step.kind !== 'place' || !step.ordered || this.remaining.length === 0) return;
    const slot = this.session.view.pending.indexOf(this.remaining[0].color);
    if (slot >= 0) this.session.hold(slot);
  }

  private heldColor(): Color | null {
    const slot = this.session.heldSlot;
    return slot === null ? null : this.session.view.pending[slot];
  }

  private clearTimers() {
    for (const timer of this.timers) clearTimeout(timer);
    this.timers = [];
  }

  private later(ms: number, fn: () => void) {
    this.timers.push(
      setTimeout(() => {
        if (this.alive) fn();
      }, ms)
    );
  }

  goto(index: number) {
    this.clearTimers();
    this.index = Math.max(0, Math.min(index, this.script.steps.length - 1));
    const step = this.step;
    const session = this.session;
    if (step.position) {
      applyPosition(session.engine, step.position);
      session.clearHistory();
      session.activeCard = null;
      session.heldSlot = null;
      session.refresh();
    }
    this.hint = null;
    this.phase = 'doing';
    this.remaining = step.kind === 'place' ? [...step.tokens] : [];
    this.syncFilter();
    saveProgress({ chapter: this.chapterIndex }, this.storageKey);
    if (step.kind === 'rival') void this.playRival(step.actions);
    if (step.kind === 'finish')
      saveProgress({ done: true, chapter: this.script.chapters.length - 1 }, this.storageKey);
  }

  next() {
    if (this.index < this.script.steps.length - 1) this.goto(this.index + 1);
  }

  /** Start of the given chapter (chapters begin with a full position, so any can be replayed). */
  gotoChapter(chapter: number) {
    const index = this.script.steps.findIndex(
      (s) => s.chapter === this.script.chapters[chapter].id
    );
    if (index >= 0) this.goto(index);
  }

  /** Only the spaces the script asks for light up on the board. */
  private syncFilter() {
    const step = this.step;
    const session = this.session;
    if (step.kind === 'place') {
      session.hexFilter = (hex, color) =>
        this.wanted().some((p) => p.hex === hex && p.color === color);
      this.holdWanted();
    } else if (step.kind === 'cube') {
      session.hexFilter = (hex) => hex === step.hex;
    } else {
      session.hexFilter = () => false;
    }
    session.scripted = {
      depot: step.kind === 'draft' ? step.slot : null,
      card: step.kind === 'card' ? step.slot : null,
      end: step.kind === 'end'
    };
  }

  private async playRival(actions: number[]) {
    this.phase = 'playing';
    try {
      for (const id of actions) {
        await this.session.playFor(1, id);
        if (!this.alive) return;
      }
    } catch (error) {
      console.error(error);
    }
    this.later(400, () => (this.phase = 'done'));
  }

  /** May the learner do this now? Returns true or the hint to show. */
  private judge(action: Action, view: GameView): true | string {
    const step = this.step;
    if (this.phase !== 'doing') return 'Press Next to continue.';
    switch (step.kind) {
      case 'draft':
        return action.type === 'draft' && action.slot === step.slot ? true : step.hint;
      case 'place': {
        if (action.type !== 'place') return step.hint;
        const color = view.pending[action.slot];
        return this.wanted().some((p) => p.color === color && p.hex === action.hex)
          ? true
          : step.hint;
      }
      case 'card':
        return action.type === 'card' && action.slot === step.slot ? true : step.hint;
      case 'cube':
        return action.type === 'cube' && action.cardSlot === step.spot && action.hex === step.hex
          ? true
          : step.hint;
      case 'end':
        return action.type === 'end' ? true : step.hint;
      default:
        return 'Press Next to continue.';
    }
  }

  private played(played: PlayedAction) {
    if (played.player !== this.session.human) return;
    const step = this.step;
    this.hint = null;
    if (step.kind === 'place' && played.action.type === 'place') {
      const { hex } = played.action;
      const color = played.tokens[0];
      const at = this.remaining.findIndex((p) => p.hex === hex && p.color === color);
      this.remaining = this.remaining.filter((_, i) => i !== at);
      if (this.remaining.length > 0) {
        this.holdWanted();
        return;
      }
    }
    this.finishStep();
  }

  private finishStep() {
    const step = this.step;
    this.session.hexFilter = () => false;
    this.session.scripted = { depot: null, card: null, end: false };
    if ('praise' in step && step.praise) {
      this.phase = 'done';
    } else {
      this.phase = 'playing';
      this.later(AUTO_NEXT, () => this.next());
    }
  }
}
