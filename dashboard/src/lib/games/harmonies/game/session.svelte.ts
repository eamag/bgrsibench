import type { BoardSide } from '../skins/edition.js';
// One game in progress: reactive view of the engine plus what the player is holding.
// The interface and the tutorial both drive the game through this class.
// Offline only: hotseat, local bots and the tutorial all run on this device.

import {
  Act,
  decodeAction,
  HarmoniesEngine,
  type Action,
  type BotKind,
  type Color,
  type GameView,
  type ScoreBreakdown,
  type ScoreExplanation
} from '../engine';

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export interface PlayedAction {
  /** Increases with every action, so effects can react to repeats. */
  seq: number;
  player: number;
  action: Action;
  /** Tokens involved: the 3 taken for a draft, the one placed for a placement. */
  tokens: Color[];
  /** Card id involved in a card or cube action. */
  cardId: number | null;
}

/** Decides whether the player may do something; a string is the reason they may not. */
export type Gate = (action: Action, view: GameView) => true | string;

export class GameSession {
  view = $state.raw<GameView>() as GameView;
  legal = $state.raw<number[]>([]);
  scores = $state.raw<ScoreBreakdown[]>([]);
  explains = $state.raw<ScoreExplanation[]>([]);
  winners = $state.raw<number[]>([]);

  /** Slot of the taken token the player is about to place. */
  heldSlot = $state<number | null>(null);
  /** Spot (0-3) of the animal card the player is placing a cube from. */
  activeCard = $state<number | null>(null);
  botThinking = $state(false);
  /** Why `customBot` failed to move. The game waits; `runBot()` tries again. */
  botError = $state<string | null>(null);
  last = $state.raw<PlayedAction | null>(null);
  undoDepth = $state(0);

  human = $state(0);
  hotseat = false;
  handingOff = $state(false);
  seq = $state(0);
  names = $state<string[] | null>(null);

  bot: BotKind = 'smart';
  /**
   * Optional external bot (e.g. a benchmark Wasm bot such as Helium/Mistral/DeepSeek).
   * When set, `runBot` asks it for each action instead of using the engine's built-in `bot`.
   * Receives the current view, the legal action ids and an engine snapshot; returns an action id.
   */
  customBot: ((view: GameView, legal: number[], snapshot: string) => Promise<number>) | null = null;
  private _customBotDelay: number | null = null;
  private skippedBots = false;

  get botDelay(): number {
    if (this._customBotDelay !== null) return this._customBotDelay;
    const rivals = (this.view?.numPlayers ?? 2) - 1;
    if (rivals >= 3) return 350;
    if (rivals === 2) return 450;
    return 700;
  }

  set botDelay(ms: number) {
    this._customBotDelay = ms;
  }

  skipBots() {
    this.skippedBots = true;
  }

  dismissHandOff() {
    this.handingOff = false;
  }

  get labelSeat(): number | null {
    if (this.hotseat) return null;
    return this.human;
  }

  pinnedRival = $state<number | null>(null);
  private lastBotPlayer = $state<number | null>(null);

  /** The tutorial scripts the opponent itself. */
  autoBot = true;
  allowUndo = true;
  gate: Gate | null = null;
  /** Tutorial: the one central space, card or button that may be used right now. */
  scripted = $state.raw<{
    depot: number | null;
    card: number | null;
    end: boolean;
  } | null>(null);
  /**
   * Limits which spaces light up (tutorial). `color` is the held token's colour, or null
   * when the question is about an animal cube.
   */
  hexFilter = $state.raw<((hex: number, color: Color | null) => boolean) | null>(null);
  onPlayed: ((played: PlayedAction) => void) | null = null;
  onRejected: ((reason: string) => void) | null = null;

  /** Called with a snapshot after every change, so the game survives a reload. */
  onSave: ((snapshot: string) => void) | null = null;

  private history: string[] = [];
  private disposed = false;

  private constructor(readonly engine: HarmoniesEngine) {
    this.refresh();
  }

  static async create(
    options: {
      rivals?: 1 | 2 | 3;
      seed?: number;
      side?: BoardSide;
      bot?: BotKind;
      hotseat?: boolean;
      human?: number;
      names?: string[];
    } = {}
  ) {
    const rivals = options.rivals ?? 1;
    const engine = await HarmoniesEngine.create(
      rivals + 1,
      options.side ?? 0,
      options.seed ?? Date.now()
    );
    const session = new GameSession(engine);
    if (options.bot) session.bot = options.bot;
    if (options.hotseat) {
      session.hotseat = true;
      session.autoBot = false;
    }
    if (typeof options.human === 'number' && options.human >= 0 && options.human < rivals + 1) {
      session.human = options.human;
    }
    if (options.names) session.names = options.names;
    return session;
  }

  dispose() {
    this.disposed = true;
  }

  // ---- What the player can do right now ----

  rivals = $derived.by(() => {
    const count = this.view?.numPlayers ?? 2;
    const list: number[] = [];
    for (let i = 0; i < count; i++) {
      if (i !== this.human) list.push(i);
    }
    return list;
  });

  watchedRival = $derived.by(() => {
    const list = this.rivals;
    if (this.pinnedRival !== null && list.includes(this.pinnedRival)) {
      return this.pinnedRival;
    }
    if (this.view.currentPlayer !== this.human && list.includes(this.view.currentPlayer)) {
      return this.view.currentPlayer;
    }
    if (this.last && list.includes(this.last.player)) {
      return this.last.player;
    }
    if (this.lastBotPlayer !== null && list.includes(this.lastBotPlayer)) {
      return this.lastBotPlayer;
    }
    return list[0] ?? 1;
  });

  me = $derived(this.view.players[this.human] ?? this.view.players[0]);
  opponent = $derived(this.view.players[this.rivals[0] ?? 1] ?? this.view.players[0]);
  myTurn = $derived(
    !this.view.gameOver &&
      !this.handingOff &&
      this.view.currentPlayer === this.human &&
      !this.botThinking
  );
  canDraft = $derived([0, 1, 2, 3, 4].some((slot) => this.canDraftSlot(slot)));
  canTakeCard = $derived([0, 1, 2, 3, 4].some((slot) => this.canTakeSlot(slot)));
  canEnd = $derived(this.myTurn && this.legal.includes(Act.end) && (this.scripted?.end ?? true));
  pendingCount = $derived(this.view.pending.filter(Boolean).length);

  canDraftSlot(slot: number) {
    const scripted = this.scripted;
    return (
      this.myTurn && this.legal.includes(Act.draft(slot)) && (!scripted || scripted.depot === slot)
    );
  }

  canTakeSlot(slot: number) {
    const scripted = this.scripted;
    return (
      this.myTurn && this.legal.includes(Act.card(slot)) && (!scripted || scripted.card === slot)
    );
  }

  /** Spaces where the held token may go. */
  placeable = $derived.by(() => {
    const slot = this.canonicalSlot(this.heldSlot);
    if (!this.myTurn || slot === null) return [] as number[];
    const color = this.view.pending[slot];
    const filter = this.hexFilter;
    return this.legal
      .filter((id) => id >= 5 && id < 95 && Math.floor((id - 5) / 30) === slot)
      .map((id) => (id - 5) % 30)
      .filter((hex) => !filter || filter(hex, color));
  });

  /** For each of the 4 card spots, the spaces where one of its cubes may go. */
  cubeTargets = $derived.by(() => {
    const targets: number[][] = [[], [], [], []];
    if (!this.myTurn) return targets;
    const filter = this.hexFilter;
    for (const id of this.legal) {
      if (id < 100 || id >= 220) continue;
      const hex = (id - 100) % 30;
      if (!filter || filter(hex, null)) targets[Math.floor((id - 100) / 30)].push(hex);
    }
    return targets;
  });

  /**
   * The engine offers same-coloured tokens only through their first slot (they are
   * interchangeable), so map whichever one the player picked up to that slot.
   */
  private canonicalSlot(slot: number | null): number | null {
    if (slot === null) return null;
    const color = this.view.pending[slot];
    if (!color) return null;
    return this.view.pending.indexOf(color);
  }

  // ---- Player actions ----

  draft(slot: number) {
    return this.perform(Act.draft(slot));
  }

  hold(slot: number | null) {
    if (slot !== null && !this.view.pending[slot]) return;
    this.heldSlot = slot;
    if (slot !== null) this.activeCard = null;
  }

  /** Chooses (or with null, puts back) the card to place a cube from. */
  chooseCard(spot: number | null) {
    if (spot !== null && this.cubeTargets[spot].length === 0) return;
    this.activeCard = spot;
    if (spot !== null) this.heldSlot = null;
    else this.holdNext();
  }

  /** A click on a space of the player's board. */
  clickHex(hex: number) {
    if (this.activeCard !== null) return this.perform(Act.cube(this.activeCard, hex));
    const slot = this.canonicalSlot(this.heldSlot);
    if (slot !== null) return this.perform(Act.place(slot, hex));
    return false;
  }

  takeCard(slot: number) {
    return this.perform(Act.card(slot));
  }

  endTurn() {
    return this.perform(Act.end);
  }

  undo() {
    if (!this.allowUndo || !this.myTurn) return;
    const snapshot = this.history.pop();
    if (!snapshot) return;
    this.engine.restore(snapshot);
    this.undoDepth = this.history.length;
    this.activeCard = null;
    this.heldSlot = null;
    this.refresh();
    this.holdNext();
  }

  private perform(id: number): boolean {
    if (!this.myTurn || !this.legal.includes(id)) return false;
    const action = decodeAction(id);
    if (this.gate) {
      const verdict = this.gate(action, this.view);
      if (verdict !== true) {
        this.onRejected?.(verdict);
        return false;
      }
    }
    this.history.push(this.engine.snapshot());
    this.apply(id, this.human);
    if (action.type === 'end') {
      this.history = [];
      this.heldSlot = null;
      this.activeCard = null;
      if (this.hotseat) {
        this.human = this.view.currentPlayer;
        this.pinnedRival = null;
        if (!this.view.gameOver) {
          this.handingOff = true;
        }
      } else if (this.autoBot) {
        void this.runBot();
      }
    } else {
      if (this.activeCard !== null && this.cubeTargets[this.activeCard].length === 0) {
        this.activeCard = null;
      }
      if (this.activeCard === null) this.holdNext();
    }
    this.undoDepth = this.history.length;
    return true;
  }

  private holdNext() {
    const held = this.heldSlot !== null && this.view.pending[this.heldSlot];
    if (!held) {
      const next = this.view.pending.findIndex(Boolean);
      this.heldSlot = next === -1 ? null : next;
    }
  }

  /** Applies an already-validated action for `player` and publishes what happened. */
  private apply(id: number, player: number) {
    const action = decodeAction(id);
    const before = this.view;
    let tokens: Color[] = [];
    let cardId: number | null = null;
    if (action.type === 'draft') tokens = before.depots[action.slot].filter((t) => t !== null);
    if (action.type === 'place') tokens = [before.pending[action.slot]!];
    if (action.type === 'card') cardId = before.market[action.slot];
    if (action.type === 'cube')
      cardId = before.players[player].cards[action.cardSlot]?.cardId ?? null;
    this.engine.step(id);
    this.refresh();
    const played: PlayedAction = {
      seq: ++this.seq,
      player,
      action,
      tokens,
      cardId
    };
    this.last = played;
    if (player !== this.human) this.lastBotPlayer = player;
    this.onPlayed?.(played);
  }

  // ---- The opponent ----

  /** Plays the bot's whole turn, one visible action at a time. */
  async runBot() {
    if (this.botThinking) return;
    this.botThinking = true;
    this.botError = null;
    try {
      while (!this.disposed && !this.view.gameOver && this.view.currentPlayer !== this.human) {
        if (!this.skippedBots) {
          const delay = this.botDelay;
          const start = Date.now();
          while (Date.now() - start < delay) {
            if (this.skippedBots || this.disposed) break;
            await wait(Math.min(50, delay - (Date.now() - start)));
          }
        }
        if (this.disposed) return;
        const before = this.view;
        const player = before.currentPlayer;
        let id: number;
        if (this.customBot) {
          const legal = this.engine.legalActions();
          try {
            id = await this.customBot(before, legal, this.engine.snapshot());
            if (!legal.includes(id)) throw new Error(`The bot chose an illegal move (${id})`);
          } catch (error) {
            if (!this.disposed) {
              this.botError = error instanceof Error ? error.message : String(error);
            }
            return;
          }
          if (this.disposed) return;
          this.engine.step(id);
        } else {
          id = this.engine.botStep(this.bot);
        }
        // The engine already stepped; rebuild the event from the state before it.
        const action = decodeAction(id);
        let tokens: Color[] = [];
        let cardId: number | null = null;
        if (action.type === 'draft') tokens = before.depots[action.slot].filter((t) => t !== null);
        if (action.type === 'place') tokens = [before.pending[action.slot]!];
        if (action.type === 'card') cardId = before.market[action.slot];
        if (action.type === 'cube')
          cardId = before.players[player].cards[action.cardSlot]?.cardId ?? null;
        this.refresh();
        const played: PlayedAction = {
          seq: ++this.seq,
          player,
          action,
          tokens,
          cardId
        };
        this.last = played;
        this.lastBotPlayer = player;
        this.onPlayed?.(played);
      }
      if (!this.skippedBots && !this.disposed) {
        await wait(250);
      }
    } finally {
      this.skippedBots = false;
      this.botThinking = false;
    }
  }

  /** Plays one scripted action for the opponent (tutorial). */
  async playFor(player: number, id: number, delay = this.botDelay) {
    await wait(delay);
    if (this.disposed) return;
    if (!this.engine.legalActions().includes(id)) {
      throw new Error(`Scripted action ${id} is not legal`);
    }
    this.apply(id, player);
  }

  /** Re-reads everything from the engine (also after the tutorial patches the state). */
  refresh() {
    this.view = this.engine.view();
    this.legal = this.engine.legalActions();
    this.scores = this.engine.scores();
    this.explains = this.view.players.map((_, i) => this.engine.explain(i));
    this.winners = this.view.gameOver ? this.engine.winners() : [];
    if (this.heldSlot !== null && !this.view.pending[this.heldSlot]) this.heldSlot = null;
    this.onSave?.(this.engine.snapshot());
  }

  /** Continues a saved game. */
  resume(snapshot: string) {
    this.engine.restore(snapshot);
    this.clearHistory();
    this.refresh();
    if (this.hotseat) {
      this.human = this.view.currentPlayer;
    }
    this.holdNext();
    if (this.autoBot && !this.myTurn) void this.runBot();
  }

  /** Forgets the undo history (after the tutorial rewrites the position). */
  clearHistory() {
    this.history = [];
    this.undoDepth = 0;
  }
}
