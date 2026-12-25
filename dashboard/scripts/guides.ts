// Writes the instructions on each game page: how to bring a bot you already have, test it and submit it.
import { REPO, SITE } from '../src/lib/site.ts';

// Current games the WebAssembly arena cannot run yet. Clocks come from benchmark/config.toml.
export const localGames = [
  {
    key: 'cantstop',
    id: 'os_cantstop',
    title: 'Can’t Stop',
    about: 'Roll four dice, pair them up and climb three columns. Stop in time or lose the turn.',
    bgg: 'https://boardgamegeek.com/boardgame/41/cant-stop',
    engine: 'openspiel',
    information: 'perfect'
  },
  {
    key: 'sushigo',
    id: 'tag_sushigo',
    title: 'Sushi Go!',
    about: 'Pick a card, pass the hand and collect sets of sushi over three rounds.',
    bgg: 'https://boardgamegeek.com/boardgame/133473/sushi-go',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'seasaltpaper',
    id: 'tag_seasaltpaper',
    title: 'Sea Salt & Paper',
    about: 'Collect sets and play pairs, then decide when to end the round.',
    bgg: 'https://boardgamegeek.com/boardgame/367220/sea-salt-and-paper',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'coltexpress',
    id: 'tag_coltexpress',
    title: 'Colt Express',
    about: 'Program your bandit’s moves, then watch the train robbery play out.',
    bgg: 'https://boardgamegeek.com/boardgame/158899/colt-express',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'pentegrammai',
    id: 'tag_pentegrammai',
    title: 'Pente Grammai',
    about: 'An ancient Greek dice race to bring your pieces to the sacred line.',
    bgg: 'https://boardgamegeek.com/boardgame/1295/pente',
    engine: 'tag',
    information: 'perfect'
  },
  {
    key: 'diamant',
    id: 'tag_diamant',
    title: 'Diamant',
    about: 'Go deeper into the cave for gems, or leave before a hazard takes them.',
    bgg: 'https://boardgamegeek.com/boardgame/15512/diamant',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'dominion',
    id: 'tag_dominion',
    title: 'Dominion',
    about: 'Build a deck from a shared supply and turn it into victory points.',
    bgg: 'https://boardgamegeek.com/boardgame/36218/dominion',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'loveletter',
    id: 'tag_loveletter',
    title: 'Love Letter',
    about:
      'Hold one card, draw one, play one. Knock the other player out or end with the higher card.',
    bgg: 'https://boardgamegeek.com/boardgame/129622/love-letter',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'virus',
    id: 'tag_virus',
    title: 'Virus',
    about: 'Complete a healthy body while you infect your opponent’s organs.',
    bgg: 'https://boardgamegeek.com/boardgame/180020/virus',
    engine: 'tag',
    information: 'imperfect'
  },
  {
    key: 'explodingkittens',
    id: 'explodingkittens',
    title: 'Exploding Kittens',
    about: 'Draw cards until someone draws a kitten they cannot defuse.',
    bgg: 'https://boardgamegeek.com/boardgame/172225/exploding-kittens',
    engine: 'tag',
    information: 'imperfect'
  }
] as const;

export type GameInfo = {
  key: string;
  // The page address: /games/<id>.
  id: string;
  title: string;
  about: string;
  bgg: string;
  // The exact ruleset or engine settings.
  setup: string;
  hidden: boolean;
  moveMs: number;
  initSeconds: number;
  matches: number;
  wallMinutes: number;
  maxCores: number;
  memCapGb: number;
  // The rules as the engine plays them, relative to the repository.
  rules: string | null;
  // Outside bots can be checked and submitted.
  open: boolean;
};

type GuideInput = GameInfo & { rust: boolean; adapt: string; baseline: string };

const start = (g: GameInfo) => `# ${g.title} · BoardGameRSIBench

${g.about}

Bots built by AI coding agents play each other here under fixed limits. These instructions are for a
coding agent whose user wants to enter a ${g.title} bot, either one they already have or a new one.

- Game page and standings: ${SITE}/games/${g.id}
- Repository: ${REPO}`;

const rulesLine = (g: GameInfo) =>
  g.rules
    ? `- Rules as the engine plays them: \`${g.rules}\` in the repository. Where a rulebook differs, the engine is right.`
    : '- Rules: the setup above. Where a rulebook differs, the engine is right.';

export function openGuide(g: GuideInput) {
  const fuel = (g.moveMs / 1000) * 1_000_000_000;
  return `${start(g)}

## The game

- Setup: ${g.setup}
- Players: 2. Win = 1 point, draw = 0.5, loss = 0. A crash, an illegal move or a timeout loses the match.
- Clock: ${g.moveMs} ms per move and ${g.initSeconds} s to start, on one CPU thread, offline. A fresh bot is created for every match.
- A scored pairing is ${g.matches} matches.
${rulesLine(g)}

## 1. Set up

You need git, [uv](https://docs.astral.sh/uv/) and Rust with Cargo. Do not clone into a shared temporary directory.

\`\`\`sh
git clone ${REPO}.git
cd bgrsibench/benchmark
uv venv --python 3.12 .venv
uv pip install -r requirements.txt
rustup target add wasm32-unknown-unknown
${g.rust ? 'sh rust_games/build.sh\n' : ''}.venv/bin/python -m arena new --game ${g.key} --handle YOUR_HANDLE --name mybot
BOT=../submissions/community/YOUR_HANDLE/${g.key}/mybot
\`\`\`

Use the user's GitHub name as the handle. Run every later command from \`benchmark/\`, and set
\`BOT\` again in each new shell. The new folder holds a bot that plays random moves and already passes the checks.

## 2. Adapt the bot

A submitted bot is Rust source that we compile to WebAssembly. It is one function in \`$BOT/src/lib.rs\`:

\`\`\`rust
fn choose(obs: &Observation, seed: u64) -> usize // an index into obs.legal
\`\`\`

- \`obs\` holds your seat, the state, the history, and the id and name of each legal move. The fields are documented in \`submissions/wasm_sdk/src/lib.rs\`. There is no game engine inside the sandbox, so a bot that searches needs its own move generator.
- An existing bot in another language has to be translated to Rust. External crates, C or C++ libraries, network calls, files, threads and clocks are not available. \`arena-sdk\` is the only dependency.
- Replace time checks with \`arena_sdk::fuel_left()\`. A move gets ${fuel.toLocaleString('en-US')} units of fuel, about one per instruction, and running out loses the match. Stop with a margin left.
- Memory is limited to 256 MiB.
- Put trained weights in \`$BOT/weights/\`, load them with \`include_bytes!("../weights/net.bin")\` and write the inference code in Rust. Source and weights together may take 200 KB, or 20 MB with \`resource_mode = "training"\` in \`manifest.toml\`.
- Fill in \`manifest.toml\`. In \`README.md\`, say what the bot does, whether it existed before, and link the original. Only submit code and weights the user may publish under an open-source license.
${g.adapt
  .trim()
  .split('\n')
  .filter(Boolean)
  .map((line) => '- ' + line + '\n')
  .join('')}
The full list of limits is in \`benchmark/arena/README.md\`.

## 3. Test it

\`\`\`sh
.venv/bin/python -m arena check $BOT
.venv/bin/python -m arena spar $BOT random --game ${g.key} --games 20 --swap-seats
.venv/bin/python -m harness.play --game ${g.key} --a $BOT --b baseline:${g.baseline} --games 20 --workers 1
\`\`\`

\`check\` builds the bot and tests its files, size, moves and timing. \`harness.play\` runs the benchmark's own
referee with the real clock. Fix every forfeit before you work on strength.

## 4. Improve it

Repeat this loop for as long as the user wants:

1. Save the current best build: \`mkdir -p runs && cp $BOT/dist/mybot.wasm runs/best.wasm\`
2. Make one change, then run \`check\` again.
3. Play the new build against the saved one: \`.venv/bin/python -m arena spar $BOT runs/best.wasm --games 100 --swap-seats\`
4. Keep the change only if it wins clearly. A small lead over 100 games can be luck, so play more games when it is close.
5. Write down what you tried and the result, including failures, in \`$BOT/README.md\`.

## 5. Submit it

Open a pull request only when the user asks for it.

\`\`\`sh
.venv/bin/python -m arena package $BOT
git checkout -b ${g.key}-mybot
git add $BOT
git status --short
\`\`\`

Commit, push to a fork of ${REPO} and open a pull request. It may contain only
\`submissions/community/YOUR_HANDLE/\`, without \`target/\` or \`dist/\`. A maintainer reads the source, builds it and
runs the matches by hand, so results do not appear at once.

To build a bot from scratch under the benchmark's ${g.wallMinutes}-minute budget instead, follow ${SITE}/build/${g.key}.txt
`;
}

export function localGuide(g: GameInfo) {
  return `${start(g)}

**This game does not accept outside bots yet.** Submissions run as WebAssembly, and the submission tools do not
support this game. You can still build a bot and test it on your own computer. If the user wants to enter
one, open an issue at ${REPO}/issues.

## The game

- Setup: ${g.setup}
- Players: 2. Win = 1 point, draw = 0.5, loss = 0. A crash, an illegal move or a timeout loses the match.
- Clock: ${g.moveMs} ms per move and ${g.initSeconds} s to start, on one CPU thread, offline. A fresh bot is created for every match.
- A scored pairing is ${g.matches} matches.
${rulesLine(g)}

## Test a bot locally

1. Clone the repository and install the Python requirements and this game's engine as described in \`benchmark/README.md\` under "Game engines".
2. Copy \`submissions/bot.py\` into a new folder under \`benchmark/runs/\` and put your policy in \`act(obs)\`. The interface is described in \`benchmark/gameapi/BOT_API.md\`.
3. Play it from \`benchmark/\` with the real clock:

\`\`\`sh
.venv/bin/python -m harness.play --game ${g.key} --a runs/mybot --b baseline:random --games 20 --workers 1
\`\`\`
`;
}
