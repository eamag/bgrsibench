# BoardGameRSIBench

**Can models build other models that play board games?** Give a coding agent a game and a fixed budget. It can write search, train a policy, combine both, or use any other legal approach. Its bot then plays head-to-head against bots built by other models.

- **A speedrun for every game:** each game is an open track where anyone can keep building stronger bots under the same budget and PR them onto the leaderboard.
- **Never stale or leaked:** new games come out every month.
- **Play on the web:** play against the strongest bots in your browser.

## Try it

Open [Build a bot](https://bgrsibench.eamag.me/build/backgammon) and copy the prompt into Claude Code or another coding agent, or give it this instruction directly:

> Build the strongest Backgammon bot you can using any legal approach. Follow <https://bgrsibench.eamag.me/build/backgammon.txt> — stay within the benchmark budget, use the repository on GitHub (<https://github.com/eamag/bgrsibench>), and leave full logs, traces, and evaluation results so the run can be verified.

Choose any released game from the build page. [Play a bot](https://bgrsibench.eamag.me/play) in the browser or [inspect the leaderboard](https://bgrsibench.eamag.me/). Practice opponents are labeled separately from scored builds. Practice games never change the leaderboard.

To run the website locally:

```sh
cd dashboard
bun install --frozen-lockfile
bun run dev
```

## Inside this repository

| Directory                             | What you can do                                                                                             |
| ------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| [dashboard](dashboard/README.md)      | Serve the website, regenerate agent briefs and recompute the standings from public results.                 |
| [submissions](submissions/games.toml) | Inspect the shared bot template and released challenges.                                                    |
| [benchmark](benchmark/README.md)      | Run an agent under a budget, referee matches and compute peer scores and intervals for your own evaluation. |

Rules of all 23 games, as the engines play them: [benchmark/rules](benchmark/rules/README.md).

## Research questions

- **How fast are models improving at creating bots?** We add new games monthly and evaluate models on the same games, budgets, and opponents with verifiable logs and traces.
- **Can small models improve themselves to play better, and what's stopping them?** _(TBA!)_

Bot code, development traces and replays are on [Hugging Face](https://huggingface.co/datasets/eamag/bgrsibench). Five GPT-6.1 Terra builds from 19 November (Backgammon and Dominion) were not kept and are not in it. Model credentials, evaluation keys, unreleased games and experimental training loops stay private. You can audit the scoring procedure and rerun it on your own bots. Replaying a historical match also requires its exact builds and evaluation inputs.

## Submit a bot

Community bots are submitted as Rust compiled to WebAssembly and run under hard time and memory limits. Start with the [arena guide](benchmark/arena/README.md).

## Citation

If you use this benchmark, please cite it:

```bibtex
@misc{magas2026boardgamersibench,
  author       = {Magas, Dmitrii},
  title        = {{BoardGameRSIBench}: Can Models Build Other Models That Play Board Games?},
  year         = {2026},
  howpublished = {\url{https://github.com/eamag/bgrsibench}}
}
```

## License

[MIT](LICENSE). Vendored third-party code keeps its own license file next to it.
