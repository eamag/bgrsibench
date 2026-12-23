/**
 * Lets an arena WASM bot (leaderboard ABI) play the web game. The bot sees what the referee sends for OpenSpiel
 * backgammon, so a shadow OpenSpiel state records every roll and move. You are seat 0 (X), the bot seat 1 (O).
 */

import { ArenaBot, type ArenaObservation } from '../../../arena/arenaBot';
import { switchSides } from './boardUtils';
import type { MoveStep } from './movePaths';
import { BAR, CHANCE_DICE, O, PASS, SpielBackgammon, X } from './spielBackgammon';

const HUMAN = X;
const BOT = O;
const MOVE_TIME_MS = 100; // benchmark/config.toml [limits.backgammon]
/** Only a bot that never returns gets here; the referee's own limits are far shorter. */
const GIVE_UP_MS = 10_000;

/** The web board: points 1..24 (positive: you), 25 your bar, 0 the bot's bar (negative). */
export function webBoard({ points, bar }: SpielBackgammon): number[] {
  const board: number[] = Array(26).fill(0);
  for (let point = 1; point <= 24; point++) {
    board[point] = points[X][24 - point] - points[O][24 - point];
  }
  board[25] = bar[X];
  board[0] = 0 - bar[O];
  return board;
}

/** The action (two for a double) that takes the side to move to `board`, or null. */
export function findActions(state: SpielBackgammon, board: readonly number[]): number[] | null {
  const seat = state.player;
  const reached = (end: SpielBackgammon) => webBoard(end).every((v, i) => v === board[i]);
  for (const first of state.legalActions()) {
    const after = state.clone();
    after.apply(first);
    if (after.player !== seat || after.isTerminal()) {
      if (reached(after)) return [first];
      continue;
    }
    for (const second of after.legalActions()) {
      const end = after.clone();
      end.apply(second);
      if (reached(end)) return [first, second];
    }
  }
  return null;
}

export class ArenaGame {
  state = new SpielBackgammon();

  /** OpenSpiel, like the tabletop rules, never opens with a double. */
  rollDice(roll: () => [number, number]): [number, number] {
    let dice = roll();
    while (this.state.turns < 0 && dice[0] === dice[1]) dice = roll();
    return dice;
  }

  /** OpenSpiel's id for this roll, or -1. The opening id also picks the starter: even for seat 0. */
  chanceAction(seat: number, [a, b]: [number, number]): number {
    if (this.state.turns >= 0) return CHANCE_DICE.findIndex(([x, y]) => x === a && y === b);
    return CHANCE_DICE.findIndex(
      ([x, y], id) =>
        x !== y && id % 2 === seat && Math.min(x, y) === Math.min(a, b) && x + y === a + b
    );
  }

  private chance(seat: number, dice: [number, number]) {
    const action = this.chanceAction(seat, dice);
    if (action >= 0) this.state.apply(action);
    if (action < 0 || this.state.player !== seat) {
      throw new Error('The game is out of step with OpenSpiel.');
    }
  }

  /** Your turn: the roll, and the board you left. */
  recordTurn(dice: [number, number], board: readonly number[]) {
    this.chance(HUMAN, dice);
    const actions = findActions(this.state, board);
    if (!actions) throw new Error('Your move could not be translated to OpenSpiel.');
    for (const action of actions) this.state.apply(action);
  }

  /** The referee's observation for the side to move. */
  observation(): ArenaObservation {
    const legal = this.state.legalActions();
    const text = this.state.toString();
    return {
      player: this.state.player,
      game: 'backgammon',
      state: text,
      info: text,
      history: [...this.state.history],
      legal,
      names: legal.map((action) => this.state.actionName(action))
    };
  }

  /** The bot's turn. `play` and `position` are numbered from the bot's side, as WildBG's candidates are. */
  async playBot(
    dice: [number, number],
    decide: (obs: ArenaObservation) => Promise<number>
  ): Promise<{ play: MoveStep[]; position: number[] }> {
    this.chance(BOT, dice);
    const play: MoveStep[] = [];
    // A double is two decisions.
    while (this.state.player === BOT && !this.state.isTerminal()) {
      const obs = this.observation();
      const action = await decide(obs);
      if (!obs.legal.includes(action)) throw new Error('It chose an illegal action.');
      for (const { from, die } of this.state.decode(action)) {
        if (from === PASS) continue;
        const point = from === BAR ? 25 : from + 1;
        play.push({ from: point, to: Math.max(0, point - die) });
      }
      this.state.apply(action);
    }
    return { play, position: switchSides(webBoard(this.state)) };
  }
}

export function createArenaPlayer(name: string, url: string) {
  let bot: ArenaBot | undefined;
  let game = new ArenaGame();

  function destroy() {
    bot?.dispose();
    bot = undefined;
  }

  async function guard<T>(task: (bot: ArenaBot) => Promise<T>): Promise<T> {
    bot ??= new ArenaBot(url, MOVE_TIME_MS);
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<never>((_, reject) => {
      timer = setTimeout(() => reject(new Error('It did not answer in time.')), GIVE_UP_MS);
    });
    try {
      return await Promise.race([task(bot), late]);
    } catch (error) {
      destroy();
      const reason = error instanceof Error ? error.message : String(error);
      throw new Error(`${name} could not play. ${reason}`, { cause: error });
    } finally {
      clearTimeout(timer);
    }
  }

  return {
    destroy,
    /** Loads the bot if needed and gives it a fresh game. */
    async newGame() {
      game = new ArenaGame();
      await guard((bot) => bot.newGame());
    },
    rollDice: (roll: () => [number, number]) => game.rollDice(roll),
    recordTurn: (dice: [number, number], board: readonly number[]) => game.recordTurn(dice, board),
    playBot: (dice: [number, number]) =>
      game.playBot(dice, (obs) => guard((bot) => bot.decide(obs)))
  };
}
