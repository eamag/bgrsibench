// A submitted benchmark bot (the arena WASM ABI) as the Harmonies opponent.

import { ArenaBot } from '../../../arena/arenaBot.js';
import refereeUrl from '../referee/harmonies_referee.wasm?url';
import { instantiateReferee, refereeObservation, type RefereeModule } from './referee-view.js';

/** The benchmark's Harmonies move time (benchmark/config.toml). */
const MOVE_TIME_MS = 1000;
/** A bot silent for this long is stuck. The referee would have forfeited it long before. */
const GIVE_UP_MS = 15_000;

export class HarmoniesArenaBot {
  private referee: RefereeModule | null = null;
  private bot: ArenaBot | null = null;
  private closed = false;

  constructor(private url: string) {}

  /** Throws when the bot is unavailable. After a failed move the next call starts a fresh instance. */
  async load(): Promise<void> {
    if (!this.referee) {
      const res = await fetch(refereeUrl);
      if (!res.ok) throw new Error(`Failed to fetch the referee module: HTTP ${res.status}`);
      this.referee = await instantiateReferee(await res.arrayBuffer());
    }
    if (this.closed) throw new Error('Bot closed');
    if (this.bot) return;
    const bot = (this.bot = new ArenaBot(this.url, MOVE_TIME_MS));
    try {
      await bot.newGame();
    } catch (error) {
      this.drop();
      throw error;
    }
  }

  /** The action id the bot chooses in the engine position `snapshot`. */
  async decide(snapshot: string): Promise<number> {
    await this.load();
    const seed = crypto.getRandomValues(new BigUint64Array(1))[0];
    const observation = refereeObservation(this.referee!, snapshot, seed);
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      return await Promise.race([
        this.bot!.decide(observation),
        new Promise<never>((_, reject) => {
          timer = setTimeout(() => reject(new Error('The bot did not answer')), GIVE_UP_MS);
        })
      ]);
    } catch (error) {
      this.drop();
      throw error;
    } finally {
      clearTimeout(timer);
    }
  }

  private drop() {
    this.bot?.dispose();
    this.bot = null;
  }

  dispose() {
    this.closed = true;
    this.drop();
  }
}
