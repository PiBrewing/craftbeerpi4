import asyncio
import unittest
from types import SimpleNamespace

from cbpi.api.dataclasses import NotificationType, Props
from cbpi.extension.mashstep import BoilStep


def _make_boil_step(props):
    notifications = []
    cbpi = SimpleNamespace(
        kettle=SimpleNamespace(
            find_by_id=lambda _id: SimpleNamespace(target_temp=0),
            set_target_temp=lambda *a, **k: asyncio.sleep(0),
        ),
        config=SimpleNamespace(get=lambda key, default=None: "F" if key == "TEMP_UNIT" else default),
        notify=lambda title, message, type=NotificationType.INFO: notifications.append(
            (title, message, type)
        ),
        bus=SimpleNamespace(fire=lambda *a, **k: asyncio.sleep(0)),
    )
    step = BoilStep(cbpi, "boil-1", "Boil", Props(props), on_done=lambda *a, **k: None)
    step.get_sensor_value = lambda _id: {"value": 212}
    step.push_update = lambda: asyncio.sleep(0)
    return step, notifications


class BoilSixthHopTest(unittest.IsolatedAsyncioTestCase):
    async def test_next_hop_timer_includes_hop_6(self):
        step, _ = _make_boil_step(
            {
                "Timer": 60,
                "Temp": 212,
                "Kettle": "kettle-1",
                "Hop_1": 60,
                "Hop_2": 30,
                "Hop_3": 20,
                "Hop_4": 15,
                "Hop_5": 10,
                "Hop_6": 0,
                "Hop_6_text": "Cascade flameout",
            }
        )
        await step.on_start()
        step.remaining_seconds = 300  # 5 minutes left; only Hop_6 (0 min) remains
        self.assertEqual(await step.next_hop_timer(), "00:05:00")

    async def test_run_loop_fires_all_six_hop_alerts(self):
        step, notifications = _make_boil_step(
            {
                "Timer": 60,
                "Temp": 212,
                "Kettle": "kettle-1",
                "Hop_1": 60,
                "Hop_1_text": "Magnum",
                "Hop_2": 30,
                "Hop_2_text": "Centennial",
                "Hop_3": 20,
                "Hop_3_text": "Simcoe",
                "Hop_4": 15,
                "Hop_4_text": "Whirlfloc",
                "Hop_5": 5,
                "Hop_5_text": "Citra",
                "Hop_6": 0,
                "Hop_6_text": "Mosaic flameout",
            }
        )
        await step.on_start()
        # Step through the countdown directly inside BoilStep.run() without real 1 s sleeps
        ticks = iter([3600, 1800, 1200, 900, 300, 0])
        step.timer = SimpleNamespace(is_running=True, start=lambda: None)

        async def fake_sleep(_sec):
            try:
                step.remaining_seconds = next(ticks)
            except StopIteration:
                step.running = False

        step.running = True
        step.remaining_seconds = next(ticks)
        orig_sleep = asyncio.sleep
        asyncio.sleep = fake_sleep
        try:
            await step.run()
        finally:
            asyncio.sleep = orig_sleep

        hop_alerts = [msg for title, msg, _ in notifications if title == "Hop Alert"]
        self.assertEqual(len(hop_alerts), 6)
        self.assertIn("Please add Mosaic flameout (6)", hop_alerts)
        self.assertEqual(step.hops_added, [True, True, True, True, True, True])

    async def test_five_hop_schedule_unaffected(self):
        step, notifications = _make_boil_step(
            {
                "Timer": 60,
                "Temp": 212,
                "Kettle": "kettle-1",
                "Hop_1": 60,
                "Hop_2": 30,
                "Hop_3": 20,
                "Hop_4": 15,
                "Hop_5": 5,
            }
        )
        await step.on_start()
        ticks = iter([3600, 1800, 1200, 900, 300, 0])
        step.timer = SimpleNamespace(is_running=True, start=lambda: None)

        async def fake_sleep(_sec):
            try:
                step.remaining_seconds = next(ticks)
            except StopIteration:
                step.running = False

        step.running = True
        step.remaining_seconds = next(ticks)
        orig_sleep = asyncio.sleep
        asyncio.sleep = fake_sleep
        try:
            await step.run()
        finally:
            asyncio.sleep = orig_sleep

        hop_alerts = [msg for title, msg, _ in notifications if title == "Hop Alert"]
        self.assertEqual(len(hop_alerts), 5)
        self.assertEqual(step.hops_added, [True, True, True, True, True, ""])


if __name__ == "__main__":
    unittest.main()
