## Environment & Limits

- **Wall clock:** {{ wall_minutes }} minutes (hard stop — keep `bot.py` working at all times; whatever is in the workspace at the deadline is scored).
- **Resources:** up to {{ max_cores or ncpu }} CPU cores (`BENCH_MAX_CORES`), {{ mem_cap_gb or 16 }} GB RAM (`BENCH_MEM_CAP_GB`), and access to Metal on supported hardware (check installed ML packages before training). Manage compute however you want within these limits.
- **Play-time limits:** `move_time_s = {{ move_time_s }}s`, `init_time_s = {{ init_time_s }}s` (single CPU thread, offline, fresh `Bot` per game).
- **Submission:** `bot.py` plus any code/weights it loads from this directory (up to {{ max_submission_mib }} MiB; keep scratch/training files in `.practice/`).
- Check remaining time with `./time_left.sh`.
