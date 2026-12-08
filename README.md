# cc-jobs

Run long jobs from Claude Code (or any agent) so that they **survive the session** and can be **listed,
read and stopped precisely**, on this machine or on others over ssh.

Agents usually start background work with `nohup ... &` and stop it with `pkill -f pattern`. That breaks
in two ways. First, the job can die when the session or ssh connection ends. Second, a `pkill` pattern
also matches the agent's own shell, or other processes that happen to have the same words in their
command line.

cc-jobs runs every job as a transient **systemd user unit** named `cc-<name>-<YYYYmmdd-HHMMSS>`. That gives
you four things:

- **The job is detached from the session.** It keeps running when Claude Code, the terminal or the ssh
  connection goes away. With lingering on, it even keeps running after you log out.
- **Stop is exact.** systemd tracks every process the job started, through its cgroup. `stop` kills that
  tree and nothing else.
- **Output goes to the journal.** You can read it while the job runs and after it ends.
- **Jobs are easy to find.** The `cc-` prefix and start time show what an agent started and when, so
  "stop the OCR job started at 11:48" is one command.

It is two small files that use only the Python standard library: a command (`cc-jobs`) and an MCP
server over it (`mcp.py`).

## Install

Linux with systemd is required (`systemd-run --user`).

```bash
git clone https://github.com/xcs-company/cc-jobs.git
cd cc-jobs
./install.sh --register      # installs ~/.local/bin/cc-jobs and registers the MCP server with Claude Code
sudo loginctl enable-linger $USER   # optional: keep jobs running after logout
```

To run jobs on other machines, do two things:

1. Run `./install.sh` on each of them.
2. List them in `~/.config/cc-jobs/hosts` on the machine where Claude Code runs.

Every host must be reachable with `ssh <host>` without a password prompt.

```
# ~/.config/cc-jobs/hosts: one ssh host per line, the comment is shown to the agent
gpu-box   # the machine with the big GPU
```

## Command line

```bash
cc-jobs start ocr --cwd ~/data --note "OCR the corpus" -- python -u ocr.py --all
cc-jobs list                 # running and finished jobs; --all includes removed ones
cc-jobs logs ocr -n 20       # last lines of output; --grep TEXT to filter
cc-jobs status ocr
cc-jobs stop ocr             # this job and every process it started
cc-jobs start viewer --app -- ./my-electron-app   # a desktop app, see below
cc-jobs clean                # remove finished jobs from the list; logs stay in the journal
cc-jobs --host gpu-box list  # the same on another machine
```

### Desktop apps: `--app`

By default `stop` sends SIGTERM to every process of the job at once. That suits scripts, training and
downloads, but multi-process desktop apps such as Electron can crash when their helper processes die before
the main one. With `--app`, `stop` sends SIGTERM to the main process only, and kills whatever is left after
it has exited (systemd `KillMode=mixed`).

Give the app itself as the command. If you wrap it in a script, end the script with `exec`, otherwise the
shell is the main process and the app does not get the signal.

### After a reboot: `--restart-on-boot`

```bash
cc-jobs start train --restart-on-boot -- python train.py --resume
```

If a reboot, a power cut or a logout ends the job, cc-jobs runs the **same command again** at the next boot,
under the same id. Jobs that finished, failed or were stopped with `cc-jobs stop` are not started again.

This restarts the command, it does not restore the process. Use it only for jobs that save their own progress
and continue from it. Other jobs start over from the beginning.

- `install.sh` enables `cc-jobs-boot.service`, which does the restarting. Turn lingering on to have it run at
  boot rather than at your next login.
- The network may not be up yet when the job starts. A job that needs it should wait or retry by itself.
- It cannot be combined with `--app`.

A job id is the unit name. Any unique part of it also works, such as the name or the start time. If a part
matches more than one job, cc-jobs refuses and lists the matches.

The state is one of:

- `running`
- `finished`
- `exit N`
- `failed (...)`
- `interrupted`: a `--restart-on-boot` job that was cut off and will start again at the next boot (`stop` cancels that)
- `removed, was ...`, after `stop` or `clean`

## MCP tools

| tool | what it does |
|---|---|
| `job_start(name, command, cwd?, note?, app?, restart_on_boot?, host?)` | start a job, return its id |
| `job_list(all?, host?)` | jobs with state, pid, start time, command |
| `job_status(id, host?)` | details of one job |
| `job_logs(id, lines?, grep?, host?)` | last lines of its output |
| `job_stop(id, host?)` | stop exactly that job |
| `job_clean(host?)` | remove finished jobs from the list |

`host` is `local` or one of the names in `~/.config/cc-jobs/hosts`.

You can tell your agent to use cc-jobs in `CLAUDE.md`, for example:

```markdown
Long-running work goes through the cc-jobs MCP tools (job_start / job_logs / job_stop), never nohup or
pkill. Starting jobs this way means they keep running when the session ends.
```

## Notes

- Commands run with `bash -lc`, so they get the PATH of a login shell, in the given working directory.
- Each start is recorded in `~/.local/state/cc-jobs/jobs.jsonl`. A finished unit is kept, with
  `RemainAfterExit`, until `clean` or `stop` removes it.
- cc-jobs can only stop jobs it started. It never searches for processes by name.

## License

MIT
