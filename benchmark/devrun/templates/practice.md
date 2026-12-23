## Practice & Self-Play

Test your bot against itself (2 games, alternating seats, exact match limits):

```bash
{{ python_bin }} {{ repo_root }}/devrun/spar.py . .
```

Compare against saved checkpoints in `.practice/v1/` (each with its own `bot.py` and files):

```bash
{{ python_bin }} {{ repo_root }}/devrun/spar.py . .practice/v1 --games 4 --seed 123
{{ python_bin }} {{ repo_root }}/devrun/spar.py league . .practice/v* --games-per-pair 4 --seed 7 --keep-best
```

Add `--json` for scripting. Keep scratch/training data in `.practice/`; put everything the final bot needs in the workspace root (outside hidden paths).
