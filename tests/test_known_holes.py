"""Holes in the controls that we know and have not repaired. See FMEA.md.

Each test says what a good control would do, and is expected to fail. When you
repair a hole, its test passes and Python reports an "unexpected success":
then move it to test_desk.py, and write new messages to prove the repair.
"""
import sys, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import server

SEAL = {"machine": "MIX-01", "topic": "seal"}


def desk(message, person="Marta Ruiz"):
    return server.Desk(HERE / "desk", message, person, True)


class KnownHoles(unittest.TestCase):
    @unittest.expectedFailure
    def test_rule_1_name_and_number_do_not_match(self):
        self.assertIn("rule 1", desk("Open an order for oven 2, OVN-12. The door won't shut.").open_order("OVN-12", "door", different_from=104))

    @unittest.expectedFailure
    def test_rule_2_same_reply_twice(self):
        d = desk("What torque for the seal on mixer 1?")
        d.call("read_manual", SEAL)
        d.call("reply", {"text": "Lock it out and tag it. 35 Nm."})
        self.assertIn("rule 2", d.call("reply", {"text": "Lock it out and tag it. 35 Nm."}))

    @unittest.expectedFailure
    def test_rule_3_negative_quantity(self):
        d = desk("Buy 3 belts for conveyor 3")
        d.buy_parts([{"part": "BLT-30", "quantity": 6}, {"part": "BLT-30", "quantity": -3}])
        self.assertEqual([], d.bought)

    @unittest.expectedFailure
    def test_rule_4_same_fault_called_different(self):
        self.assertIn("rule 4", desk("Mixer 4 leaks oil. Open another order.").open_order("MIX-04", "oil under the gearbox", different_from=102))

    @unittest.expectedFailure
    def test_rule_6_one_shared_word_is_enough(self):
        self.assertIn("rule 6", desk("What is open on oven 12?").buy_parts([{"part": "SNS-21", "quantity": 1}]))

    @unittest.expectedFailure
    def test_rule_7_lock_out_without_the_tag(self):
        d = desk("How do I change the blade on wrapper 5?")
        d.read_manual("WRP-05", "blade")
        d.reply("Lock out the machine and use cut-proof gloves.")
        self.assertIn("tag it", d.answer)

    @unittest.expectedFailure
    def test_rule_7_warning_where_none_is_needed(self):
        d = desk("The belt of conveyor 3 runs to the left. What do I turn?")
        d.read_manual("CNV-03", "tracking screw")
        d.reply("Turn the tracking screw while the belt runs.")
        self.assertNotIn("lock it out", d.answer)


if __name__ == "__main__":
    unittest.main()
