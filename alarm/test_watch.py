import datetime as dt
import unittest

from watch import EXPECTED, iso, step

NOW = dt.datetime(2026, 12, 29, 12, 0, tzinfo=dt.timezone.utc)      # a Tuesday


def beat(now, **kw):
    hb = {"v": 1, "utc": iso(now), "connected": True, "algo": True, "account_ok": True,
          "eas": list(EXPECTED) + ["TradeFeed_EA"], "stops": []}
    return {**hb, **kw}


def later(minutes):
    return NOW + dt.timedelta(minutes=minutes)


class Watch(unittest.TestCase):
    def test_quiet_fortnight_never_alarms(self):
        state = {}
        for i in range(0, 14 * 24 * 60, 15):
            msg, state = step(beat(later(i - 9)), state, later(i))
            self.assertIsNone(msg)

    def test_server_down_alarms_once_then_reminds_then_recovers(self):
        hb, state, sent = beat(NOW), {}, []
        for i in range(0, 13 * 60, 15):
            msg, state = step(hb, state, later(i))
            if msg:
                sent.append((i, msg))
        self.assertEqual([i for i, _ in sent], [45, 45 + 720])
        self.assertIn("No signal", sent[0][1])
        msg, state = step(beat(later(800)), state, later(801))
        self.assertIn("All fixed", msg)
        self.assertIsNone(step(beat(later(810)), state, later(811))[0])

    def test_each_reported_problem(self):
        eas = [e for e in EXPECTED if e != "Prop_WeekBreak"]
        for kw, text in [({"algo": False}, "Algo Trading"), ({"account_ok": False}, "expired"),
                         ({"eas": eas}, "Weekly Breakout"), ({"stops": ["TNB"]}, "Tag and Bag")]:
            msg, state = step(beat(NOW, **kw), {}, NOW)
            self.assertIn(text, msg)
            self.assertIsNone(step(beat(later(15), **kw), state, later(15))[0])

    def test_short_broker_drop_is_ignored_long_one_is_not(self):
        state = {}
        got = []
        for i in range(0, 61, 15):
            msg, state = step(beat(later(i), connected=False, account_ok=False), state, later(i))
            got.append(bool(msg))
        self.assertEqual(got, [False, False, False, True, False])

    def test_weekend_broker_drop_is_ignored_but_dead_server_is_not(self):
        sat = dt.datetime(2026, 12, 26, 12, 0, tzinfo=dt.timezone.utc)
        off = beat(sat, connected=False)
        self.assertIsNone(step(off, {"offline_since": "2026-12-26T01:00:00Z"}, sat)[0])
        self.assertIn("No signal", step(off, {}, sat + dt.timedelta(hours=2))[0])

    def test_second_problem_sends_again(self):
        _, state = step(beat(NOW, algo=False), {}, NOW)
        self.assertIn("Safety stop", step(beat(NOW, algo=False, stops=["KT"]), state, NOW)[0])


if __name__ == "__main__":
    unittest.main()
