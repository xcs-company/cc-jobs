#!/usr/bin/env python3
"""MCP server (stdio) over the cc-jobs command: Claude Code starts, watches and stops its long-running jobs
on this machine or on other machines reachable over ssh, through these tools instead of nohup / pkill.

    claude mcp add -s user cc-jobs -- python3 ~/.local/opt/cc-jobs/mcp.py

Other machines: one ssh host per line in ~/.config/cc-jobs/hosts (cc-jobs must be installed there too).

Standard library only. The jobs themselves are systemd user units (see cc-jobs), so they keep running
when this server or the Claude Code session ends.
"""
import json
import os
import subprocess
import sys

CC = os.path.join(os.path.dirname(os.path.realpath(__file__)), "cc-jobs")


def hosts():
    """local plus the ssh hosts listed in ~/.config/cc-jobs/hosts ("name  # comment" per line)."""
    out, notes = ["local"], ["local = this machine"]
    try:
        for line in open(os.path.expanduser("~/.config/cc-jobs/hosts")):
            name, _, note = line.partition("#")
            if name.strip():
                out.append(name.strip())
                notes.append(f"{name.strip()} = {note.strip()}" if note.strip() else name.strip())
    except OSError:
        pass
    return out, "; ".join(notes)


HOSTS, HOST_NOTES = hosts()
HOST = {"type": "string", "enum": HOSTS, "default": "local", "description": "where to run: " + HOST_NOTES}
ID = {"type": "string", "description": "job id (cc-<name>-<YYYYmmdd-HHMMSS>) or a unique part of it, e.g. the name or start time"}
TOOLS = [
    {"name": "job_start",
     "description": "Start a long-running job that survives the session (systemd user unit cc-<name>-<time>). "
                    "Returns its id. Use instead of nohup/setsid/&, and job_stop instead of kill/pkill.",
     "inputSchema": {"type": "object", "required": ["name", "command"], "properties": {
         "name": {"type": "string", "description": "short name, e.g. ko-ocr"},
         "command": {"type": "string", "description": "shell command line (run with bash -lc)"},
         "cwd": {"type": "string", "description": "working directory (default: home)"},
         "note": {"type": "string", "description": "what the job is for"},
         "app": {"type": "boolean", "default": False,
                 "description": "set for desktop (GUI) apps such as Electron: job_stop then signals only the main process "
                                "first, so the app can shut down cleanly. Give a single command, not a script"},
         "restart_on_boot": {"type": "boolean", "default": False,
                             "description": "run the same command again after a reboot that cut the job off. It starts the command "
                                            "over, so use it only for jobs that save their progress and continue from it. Not with app"},
         "host": HOST}}},
    {"name": "job_list",
     "description": "List jobs started through cc-jobs with state (running / finished / exit N / failed), pid, start time and command.",
     "inputSchema": {"type": "object", "properties": {
         "all": {"type": "boolean", "default": False, "description": "include removed jobs"}, "host": HOST}}},
    {"name": "job_status", "description": "Details of one job.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": ID, "host": HOST}}},
    {"name": "job_logs", "description": "Last lines of a job's output (stdout and stderr, from the journal).",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {
         "id": ID, "lines": {"type": "integer", "default": 50}, "grep": {"type": "string"}, "host": HOST}}},
    {"name": "job_stop", "description": "Stop exactly this job and every process it started.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": ID, "host": HOST}}},
    {"name": "job_clean", "description": "Remove finished/failed jobs from the list (their logs stay in the journal).",
     "inputSchema": {"type": "object", "properties": {"host": HOST}}},
]


def cc(host, *args):
    cmd = [CC] + (["--host", host] if host and host != "local" else []) + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    out = (r.stdout + (("\n" + r.stderr) if r.stderr.strip() else "")).strip()
    return r.returncode == 0, out or "(no output)"


def call(name, a):
    h = a.get("host", "local")
    if h not in HOSTS:
        return False, f"unknown host {h}"
    if name == "job_start":
        args = ["start", a["name"]]
        if a.get("cwd"):
            args += ["--cwd", a["cwd"]]
        if a.get("note"):
            args += ["--note", a["note"]]
        if a.get("app"):
            args.append("--app")
        if a.get("restart_on_boot"):
            args.append("--restart-on-boot")
        return cc(h, *args, "--", "bash", "-c", a["command"])
    if name == "job_list":
        return cc(h, "list", *(["--all"] if a.get("all") else []))
    if name == "job_status":
        return cc(h, "status", a["id"])
    if name == "job_logs":
        return cc(h, "logs", a["id"], "-n", str(int(a.get("lines", 50))), *(["--grep", a["grep"]] if a.get("grep") else []))
    if name == "job_stop":
        return cc(h, "stop", a["id"])
    if name == "job_clean":
        return cc(h, "clean")
    return False, f"unknown tool {name}"


def reply(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    msg["error" if error else "result"] = error or result
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        meth, id_ = m.get("method"), m.get("id")
        if id_ is None:  # notification (e.g. notifications/initialized)
            continue
        if meth == "initialize":
            reply(id_, {"protocolVersion": m.get("params", {}).get("protocolVersion", "2025-06-18"),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "cc-jobs", "version": "1.0"}})
        elif meth == "tools/list":
            reply(id_, {"tools": TOOLS})
        elif meth == "tools/call":
            p = m.get("params", {})
            try:
                ok, text = call(p.get("name"), p.get("arguments") or {})
            except Exception as e:  # report, never crash the server
                ok, text = False, f"{type(e).__name__}: {e}"
            reply(id_, {"content": [{"type": "text", "text": text}], "isError": not ok})
        elif meth == "ping":
            reply(id_, {})
        else:
            reply(id_, error={"code": -32601, "message": f"method not found: {meth}"})


if __name__ == "__main__":
    main()
