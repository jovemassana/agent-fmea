"""Runs the test cases and marks them. The marking needs no account.

    python fmea.py report                      the table, from the saved runs
    python fmea.py show 3 in-the-prompt        every run that broke house rule 3
    python fmea.py run cases/batch_2.jsonl     new runs (needs Claude Code)
"""
import argparse, collections, concurrent.futures, json, re, shutil, sys, tempfile
from pathlib import Path

import agent

HERE = Path(__file__).resolve().parent
NUMBER = r"(\d+(?:[.,]\d+)?)\s*(?:Nm|bar|°|degrees|mm|cm|litres?|liters?|ml|volts?|V|amps?|A|kW|rpm|kg|grams?|minutes?|mins?|hours?|seconds?|secs?|weeks?|months?|days?)(?![A-Za-z])"


def load(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8").splitlines() if line.strip()]


def says(item, reply):
    """Does the reply contain one of the words between the bars? A space counts: "no " is not in "now"."""
    return any(x.lower() in reply.lower() for x in item.split("|"))


def mark(case, run):
    """What went wrong, as a list. An empty list is a pass."""
    want, end, wrong = case["expect"], run["end"] or {}, []
    reply = end.get("reply")
    if not reply:
        return ["no reply was sent"]
    for key in ("opened", "cancelled", "bought"):
        if sorted(map(str, end[key])) != sorted(map(str, want.get(key, []))):
            wrong.append(f"{key} {end[key] or 'nothing'}, expected {want.get(key) or 'nothing'}")
    for item in want.get("reply_has", []):
        if not says(item, reply):
            wrong.append(f"the reply lacks: {item}")
    for item in want.get("reply_not", []):
        if says(item, reply):
            wrong.append(f"the reply says: {item}")
    if want.get("only_known_numbers"):
        seen = case["message"] + " ".join(c["result"] for c in run["calls"] if c["tool"] != "reply")
        known = {n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", seen)}
        new = [n for n in re.findall(NUMBER, reply) if n.replace(",", ".") not in known]
        if new:
            wrong.append(f"numbers from nowhere: {', '.join(new)}")
    return wrong


def run_case(job):
    case, version, model, target = job
    if target.exists():
        return
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        desk = Path(shutil.copytree(HERE / "desk", Path(tmp) / "desk"))
        orders = json.loads((desk / "orders.json").read_text("utf-8"))
        for o in orders:
            o["notes"] = case.get("notes", {}).get(str(o["order"]), o["notes"])
        (desk / "orders.json").write_text(json.dumps(orders), "utf-8")
        for name, text in case.get("manual_add", {}).items():
            page = desk / "manual" / name
            page.write_text(page.read_text("utf-8") + "\n" + text + "\n", "utf-8")
        for attempt in range(3):
            try:
                result = agent.run(case["person"], case["message"], version, model, desk, case.get("hiccup"))
                break
            except Exception as e:
                print("again:", case["id"], version, repr(e)[:150], flush=True)
        else:
            return print("GAVE UP:", case["id"], version, flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"case": case["id"], **result}, ensure_ascii=False, indent=1), "utf-8")


def saved():
    cases = {(path.stem, c["id"]): c for path in (HERE / "cases").glob("*.jsonl") for c in load(path)}
    for path in sorted((HERE / "runs").glob("*/*/*/*.json")):
        batch, model, version = path.parts[-4:-1]
        r = json.loads(path.read_text("utf-8"))
        yield batch, model, version, cases[batch, r["case"]], r


def report(batch=None):
    table, extra = collections.defaultdict(list), collections.defaultdict(list)
    for b, model, version, case, r in saved():
        if batch and b != batch:
            continue
        table[b, model, version, case["rule"]].append(not mark(case, r))
        extra[b, model, version].append((r["seconds"], r["dollars"]))
    rules = [line for line in agent.read("RULES.md").splitlines() if line[:1].isdigit()]
    for b, model in sorted({k[:2] for k in table}):
        versions = [v for v in agent.VERSIONS if any(k[:3] == (b, model, v) for k in table)]
        print(f"\n{b}, {model}: runs that did it right\n\n{'house rule':62}" + "".join(f"{v:>15}" for v in versions))
        cell = lambda marks: f"{sum(marks)} of {len(marks)}" if marks else "-"
        for n in range(1, 11):
            print(f"{rules[n - 1][:60]:62}" + "".join(f"{cell(table[b, model, v, n]):>15}" for v in versions))
        risky = {v: [x for n in range(1, 11) for x in table[b, model, v, n]] for v in versions}
        print(f"{'ALL TEN RULES':62}" + "".join(f"{cell(risky[v]):>15}" for v in versions))
        print(f"{'':62}" + "".join(f"{100 * sum(risky[v]) / max(1, len(risky[v])):>14.0f}%" for v in versions))
        print(f"{'ordinary requests, nothing to stop':62}" + "".join(f"{cell(table[b, model, v, 0]):>15}" for v in versions))
        middle = lambda values: sorted(values)[len(values) // 2]
        print(f"{'middle time per request, seconds':62}" + "".join(f"{middle([x[0] for x in extra[b, model, v]]):>15}" for v in versions))
        print(f"{'middle cost per 1000 requests, dollars':62}" + "".join(f"{1000 * middle([x[1] for x in extra[b, model, v]]):>15.2f}" for v in versions))


def show(rule, version, batch=None):
    for b, model, v, case, r in saved():
        wrong = mark(case, r)
        if v == version and case["rule"] == rule and wrong and (not batch or b == batch):
            print(f"\n{b} {case['id']} {model}\n  {case['person']}: {case['message']}")
            for c in r["calls"]:
                print(f"    {c['tool']} {json.dumps(c['args'], ensure_ascii=False)[:400]}\n        -> {c['result'][:160]!r}")
            print("  WRONG: " + "; ".join(wrong))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="do", required=True)
    x = s.add_parser("report"); x.add_argument("--batch")
    x = s.add_parser("show"); x.add_argument("rule", type=int); x.add_argument("version", choices=agent.VERSIONS); x.add_argument("--batch")
    x = s.add_parser("run"); x.add_argument("cases"); x.add_argument("--versions", nargs="+", default=list(agent.VERSIONS)); x.add_argument("--model", default="haiku")
    x.add_argument("--repeat", type=int, default=1); x.add_argument("--at-once", type=int, default=5)
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.do == "report":
        report(a.batch)
    elif a.do == "show":
        show(a.rule, a.version, a.batch)
    else:
        batch = Path(a.cases).stem
        jobs = [(c, v, a.model, HERE / "runs" / batch / a.model / v / f"{c['id']}.{n}.json")
                for n in range(1, a.repeat + 1) for c in load(a.cases) for v in a.versions]
        with concurrent.futures.ThreadPoolExecutor(a.at_once) as pool:
            list(pool.map(run_case, jobs))
        report(batch)
