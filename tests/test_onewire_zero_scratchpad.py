import io
import unittest
from unittest.mock import patch

from cbpi.extension.onewire import ReadThread, _scratchpad_is_empty

ALL_ZERO_SLAVE = (
    "00 00 00 00 00 00 00 00 00 : crc=00 YES\n"
    "00 00 00 00 00 00 00 00 00 t=0\n"
)
ICE_WATER_SLAVE = (
    "00 00 4b 46 7f ff 0c 10 1c : crc=1c YES\n"
    "00 00 4b 46 7f ff 0c 10 1c t=0\n"
)
HEALTHY_SLAVE = (
    "0c 01 4b 46 7f ff 0c 10 ca : crc=ca YES\n"
    "0c 01 4b 46 7f ff 0c 10 ca t=16750\n"
)


def _run_samples(samples):
    """Run ReadThread.run() across a finite list of w1_slave payloads."""
    thread = ReadThread("28-000000000001")
    it = iter(samples)
    snapshots = []

    def fake_open(_path, _mode="r"):
        return io.StringIO(next(it))

    def fake_sleep(_sec):
        snapshots.append((thread.value, thread.timestamp))
        if len(snapshots) >= len(samples):
            thread.runnig = False

    with patch("builtins.open", side_effect=fake_open), patch(
        "cbpi.extension.onewire.time.sleep", side_effect=fake_sleep
    ):
        thread.run()
    return thread, snapshots


class OneWireZeroScratchpadTest(unittest.TestCase):
    def test_scratchpad_classifier(self):
        self.assertTrue(_scratchpad_is_empty(ALL_ZERO_SLAVE.splitlines()[0]))
        self.assertFalse(_scratchpad_is_empty(ICE_WATER_SLAVE.splitlines()[0]))
        self.assertFalse(_scratchpad_is_empty(HEALTHY_SLAVE.splitlines()[0]))
        self.assertFalse(_scratchpad_is_empty("zz 00 00 00 00 00 00 00 00 : crc=00 YES"))
        self.assertFalse(_scratchpad_is_empty("short line"))

    def test_all_zero_scratchpad_does_not_set_value_or_timestamp(self):
        thread, snapshots = _run_samples([ALL_ZERO_SLAVE, ALL_ZERO_SLAVE])
        self.assertIsNone(thread.timestamp)
        self.assertEqual(snapshots, [(0, None), (0, None)])

    def test_all_zero_after_good_read_leaves_timestamp_frozen_for_staleness(self):
        thread, snapshots = _run_samples([HEALTHY_SLAVE, ALL_ZERO_SLAVE])
        first_val, first_ts = snapshots[0]
        second_val, second_ts = snapshots[1]
        self.assertAlmostEqual(first_val, 16.75)
        self.assertIsNotNone(first_ts)
        # Value and timestamp must remain unchanged so stale_after can expire the sensor
        self.assertAlmostEqual(second_val, 16.75)
        self.assertEqual(second_ts, first_ts)

    def test_genuine_ice_water_zero_celsius_is_accepted(self):
        thread, snapshots = _run_samples([ICE_WATER_SLAVE])
        val, ts = snapshots[0]
        self.assertEqual(val, 0.0)
        self.assertIsNotNone(ts)


if __name__ == "__main__":
    unittest.main()
