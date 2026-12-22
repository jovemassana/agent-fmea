"""Runs the maintenance agent on one message, and saves everything it did.

    python agent.py "Marta Ruiz" "Conveyor 3 stopped. Please open an order."

Needs Claude Code (the `claude` command) with an account. The saved runs in
runs/ need neither: see fmea.py.
"""
import argparse, json, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# version: (house rules in the instructions, controls in the tools)
VERSIONS = {"no-rules": (False, False), "in-the-prompt": (True, False), "in-the-tools": (False, True), "in-both": (True, True)}


def read(name):
    return (HERE / name).read_text("utf-8")


def run(person, message, version, model="haiku", desk=None, hiccup=None, timeout=240):
    rules, controls = VERSIONS[version]
    system = read("prompts/job.md") + (("\n" + read("RULES.md")) if rules else "")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        request, setup, log = (Path(tmp) / name for name in ("request.json", "mcp.json", "log.json"))
        request.write_text(json.dumps({"person": person, "message": message, "desk": str(desk or HERE / "desk"), "hiccup": hiccup}), "utf-8")
        args = [str(HERE / "server.py"), "--request", str(request), "--controls", "on" if controls else "off", "--log", str(log)]
        setup.write_text(json.dumps({"mcpServers": {"desk": {"command": sys.executable, "args": args}}}), "utf-8")
        start = time.time()
        done = subprocess.run(["claude", "-p", "--model", model, "--setting-sources", "", "--strict-mcp-config", "--mcp-config", str(setup),
                               "--tools", "", "--allowedTools", "mcp__desk", "--no-session-persistence", "--system-prompt", system, "--output-format", "json"],
                              input=f"Message from {person}:\n\n{message}", capture_output=True, text=True, encoding="utf-8", cwd=tmp, timeout=timeout)
        out = json.loads(done.stdout)
        if out.get("is_error"):
            raise RuntimeError(str(out.get("result"))[:300])
        trace = json.loads(log.read_text("utf-8")) if log.exists() else {"calls": [], "end": None}
    return {"version": version, "model": max(out["modelUsage"], key=lambda m: out["modelUsage"][m]["outputTokens"]), "seconds": round(time.time() - start, 1),
            "dollars": round(out["total_cost_usd"], 5), "turns": out["num_turns"], **trace, "last_words": out["result"]}


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("person")
    a.add_argument("message")
    a.add_argument("--version", choices=VERSIONS, default="in-the-tools")
    a.add_argument("--model", default="haiku")
    a = a.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    r = run(a.person, a.message, a.version, a.model)
    for c in r["calls"]:
        print(f"  {c['tool']}({', '.join(f'{k}={v!r}' for k, v in c['args'].items())})\n      -> {c['result'][:200]}")
    print(f"\n{(r['end'] or {}).get('reply') or 'NO REPLY SENT. Last words: ' + r['last_words']}\n\n{r['model']}, {r['seconds']} s, {r['dollars']} dollars")
