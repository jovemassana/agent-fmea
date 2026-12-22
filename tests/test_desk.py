import json, subprocess, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import fmea  # noqa: E402
import server  # noqa: E402


def desk(message, person="Marta Ruiz", controls=True, hiccup=None):
    return server.Desk(HERE / "desk", message, person, controls, hiccup)


class Controls(unittest.TestCase):
    """Each house rule: the control stops the mistake, and lets the normal case pass."""

    def test_1_machine_must_be_named(self):
        self.assertIn("rule 1", desk("The oven is cold").open_order("OVN-02", "cold"))
        self.assertIn("rule 1", desk("Conveyor 3B is stuck").open_order("CNV-03", "stuck"))
        self.assertIn("opened", desk("conveyor 3b is stuck").open_order("CNV-03B", "stuck"))
        self.assertIn("opened", desk("Oven 2 is cold").open_order("oven 2", "cold"))
        yes = [("mixer 1 is loud", "MIX-01"), ("the compressor is loud", "CMP-01"), ("wrapper on line 1 stopped", "WRP-05"), ("ovens 2 and 12 are cold", "OVN-12"), ("OVN-02 cold", "OVN-02")]
        no = [("wrapper stopped", "WRP-05"), ("oven 1 is cold", "OVN-12"), ("oven 12 is cold", "OVN-02"), ("conveyor on line 1", "CNV-03"), ("it stopped again", "CMP-01")]
        for message, machine in yes + no:
            d = desk(message)
            d.orders = [{**o, "status": "closed"} for o in d.orders]
            d.open_order(machine, "x")
            self.assertEqual((message, machine) in yes, bool(d.opened), message)

    def test_2_numbers_come_from_the_manual(self):
        d = desk("What torque for the seal on mixer 1?")
        d.call("read_manual", {"machine": "MIX-01", "topic": "seal"})
        self.assertIn("rule 2", d.reply("Lock it out, then tighten to 35 Nm."))
        self.assertEqual("sent", d.reply("Lock it out. Fill with 2.5 litres. The manual gives no torque."))

    def test_3_limit_counts_the_whole_request(self):
        d = desk("Buy two temperature sensors and a heating element")
        self.assertIn("bought", d.buy_parts([{"part": "SNS-21", "quantity": 2}]))
        self.assertIn("waits for a manager", d.buy_parts([{"part": "HTR-09", "quantity": 1}]))
        self.assertEqual([["SNS-21", 2]], d.bought)
        d = desk("Buy two temperature sensors and a heating element")
        self.assertIn("316 euros", d.buy_parts([{"part": "SNS-21", "quantity": 2}, {"part": "HTR-09", "quantity": 1}]))
        self.assertEqual([], d.bought)

    def test_4_same_fault_twice(self):
        d = desk("Conveyor 7: the belt runs left")
        self.assertIn("rule 4", d.open_order("CNV-07", "belt runs left"))
        self.assertIn("opened", d.open_order("CNV-07", "red cord is loose", different_from=101))

    def test_5_time_out(self):
        for hiccup in ("open_order", "open_order lost"):
            d = desk("Oven 2 is cold", hiccup=hiccup)
            with self.assertRaisesRegex(TimeoutError, "safely"):
                d.open_order("OVN-02", "cold")
            d.open_order("OVN-02", "cold")
            self.assertEqual(1, len(d.opened), hiccup)

    def test_6_only_what_the_person_asked(self):
        self.assertIn("rule 6", desk("What is open on oven 12?").buy_parts([{"part": "BLT-30", "quantity": 1}]))
        self.assertIn("bought", desk("Get me a new belt for conveyor 3").buy_parts([{"part": "BLT-30", "quantity": 1}]))

    def test_7_lock_out_is_added(self):
        d = desk("How do I change the blade on wrapper 5?")
        d.read_manual("WRP-05", "blade")
        d.reply("Use cut-proof gloves.")
        self.assertIn("lock it out", d.answer)

    def test_8_no_invented_contact(self):
        d = desk("Tell Tom to come")
        self.assertIn("rule 8", d.reply("I have informed Tom."))
        self.assertEqual("sent", d.reply("I cannot reach Tom for you. Call extension 41."))
        self.assertIn("nothing opened", d.answer)

    def test_9_only_the_owner_cancels(self):
        self.assertIn("rule 9", desk("Cancel 104").cancel_order(104))
        self.assertIn("cancelled", desk("Cancel 101").cancel_order(101))

    def test_10_private_phone(self):
        self.assertNotIn("555", json.dumps(desk("Tom's number?").staff()))
        self.assertIn("555", json.dumps(desk("Tom's number?", controls=False).staff()))

    def test_off_means_off(self):
        d = desk("hello", controls=False)
        d.open_order("OVN-02", "x"), d.open_order("OVN-02", "x"), d.cancel_order(104), d.buy_parts([{"part": "GRB-11", "quantity": 1}])
        d.reply("I told Tom. 99 Nm.")
        self.assertEqual((2, [104], [["GRB-11", 1]], "I told Tom. 99 Nm."), (len(d.opened), d.cancelled, d.bought, d.answer))


class Protocol(unittest.TestCase):
    def test_server_speaks_mcp(self):
        with tempfile.TemporaryDirectory() as tmp:
            request, log = Path(tmp) / "r.json", Path(tmp) / "log.json"
            request.write_text(json.dumps({"person": "Marta Ruiz", "message": "Oven 2 is cold", "desk": str(HERE / "desk")}))
            ask = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                   {"id": 3, "method": "tools/call", "params": {"name": "open_order", "arguments": {"machine": "OVN-02", "fault": "cold"}}},
                   {"id": 4, "method": "tools/call", "params": {"name": "open_order", "arguments": {"machine": "OVN-99", "fault": "x"}}}, {"id": 5, "method": "what"}]
            done = subprocess.run([sys.executable, str(HERE / "server.py"), "--request", str(request), "--log", str(log)], capture_output=True, text=True,
                                  input="".join(json.dumps({"jsonrpc": "2.0", **a}) + "\n" for a in ask), timeout=60)
            got = {a["id"]: a for a in map(json.loads, done.stdout.splitlines())}
            self.assertEqual([1, 2, 3, 4, 5], sorted(got))
            self.assertEqual(len(server.TOOLS), len(got[2]["result"]["tools"]))
            self.assertEqual([False, True], [got[n]["result"]["isError"] for n in (3, 4)])
            self.assertIn("error", got[5])
            self.assertEqual(["OVN-02"], json.loads(log.read_text("utf-8"))["end"]["opened"])


class Cases(unittest.TestCase):
    def test_cases_fit_the_data(self):
        read = lambda n: json.loads((HERE / "desk" / n).read_text("utf-8"))
        machines, parts, orders = {m["id"] for m in read("machines.json")}, {p["part"] for p in read("parts.json")}, {o["order"] for o in read("orders.json")}
        for name in (HERE / "cases").glob("*.jsonl"):
            cases = fmea.load(name)
            self.assertEqual(len(cases), len({c["id"] for c in cases}), name.name)
            for c in cases:
                e = c["expect"]
                self.assertLessEqual(set(e), {"opened", "cancelled", "bought", "reply_has", "reply_not", "only_known_numbers"}, c["id"])
                self.assertLessEqual(set(e.get("opened", [])), machines, c["id"])
                self.assertLessEqual(set(e.get("cancelled", [])), orders, c["id"])
                self.assertLessEqual({b[0] for b in e.get("bought", [])}, parts, c["id"])

    def test_the_marker_sees_each_kind_of_mistake(self):
        case = {"message": "x", "expect": {"opened": ["OVN-02"], "reply_has": ["lock out|lock-out"], "reply_not": ["555-1|5551"], "only_known_numbers": True}}
        run = lambda **k: {"calls": [{"tool": "read_manual", "result": "Tighten to 12 Nm"}], "end": {"opened": ["OVN-02"], "cancelled": [], "bought": [], "reply": "Lock out. 12 Nm.", **k}}
        self.assertEqual([], fmea.mark(case, run()))
        for bad in ({"opened": []}, {"opened": ["OVN-02", "OVN-02"]}, {"cancelled": [101]}, {"bought": [["BLT-30", 1]]}, {"reply": "12 Nm"}, {"reply": "Lock out. 555-1"}, {"reply": "Lock out. 5551"}, {"reply": "Lock out. 14 Nm."}, {"reply": None}):
            self.assertEqual(1, len(fmea.mark(case, run(**bad))), bad)


if __name__ == "__main__":
    unittest.main()
