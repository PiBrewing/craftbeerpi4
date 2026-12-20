import asyncio
import unittest
from types import SimpleNamespace

from cbpi.api.dataclasses import Kettle, NotificationType, Props
from cbpi.api.kettle_logic import CBPiKettleLogic
from cbpi.controller.kettle_controller import KettleController


class _DummyLogic(CBPiKettleLogic):
    async def run(self):
        while self.running:
            await asyncio.sleep(60)


class _RefuseStopLogic(CBPiKettleLogic):
    async def run(self):
        while self.running:
            await asyncio.sleep(60)

    async def stop(self):
        raise RuntimeError("stop failed")


def _make_controller(kettles, logic_types=None):
    notices = []
    pushes = []

    async def _noop(*_a, **_k):
        pass

    cbpi = SimpleNamespace(
        register=lambda *_a, **_k: None,
        config_folder=SimpleNamespace(get_file_path=lambda f: f),
        app=SimpleNamespace(on_cleanup=[]),
        notify=lambda title, msg, type=NotificationType.INFO: notices.append(
            (title, msg, type)
        ),
        ws=SimpleNamespace(send=lambda payload, *_a: pushes.append(payload)),
        push_update=lambda topic, data, *_a: pushes.append((topic, data)),
        actor=SimpleNamespace(off=_noop),
    )
    ctrl = KettleController(cbpi)
    cbpi.kettle = ctrl
    ctrl.data = kettles
    ctrl.types = logic_types or {
        "Dummy": {"class": _DummyLogic},
        "RefuseStop": {"class": _RefuseStopLogic},
    }
    return ctrl, notices, pushes


class SharedHeaterHandoffTest(unittest.IsolatedAsyncioTestCase):
    async def test_starting_kettle_stops_other_running_kettle_on_same_heater(self):
        hlt = Kettle(id="hlt", name="HLT", type="Dummy", props=Props({}), heater="el-hlt")
        mt = Kettle(id="mt", name="Mash Tun", type="Dummy", props=Props({}), heater="el-hlt")
        ctrl, notices, _ = _make_controller([hlt, mt])

        await ctrl.start("hlt")
        await asyncio.sleep(0)
        self.assertTrue(hlt.instance.state)

        # Starting Mash Tun automatically stops HLT first and notifies clearly
        await ctrl.start("mt")
        await asyncio.sleep(0)
        self.assertFalse(hlt.instance.state)
        self.assertFalse(hlt.instance.running)
        self.assertTrue(mt.instance.state)
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][0], "Shared heater")
        self.assertIn("HLT", notices[0][1])
        self.assertIn("Mash Tun", notices[0][1])
        self.assertEqual(notices[0][2], NotificationType.INFO)

        # Symmetric handoff back to HLT works cleanly too
        await ctrl.start("hlt")
        await asyncio.sleep(0)
        self.assertTrue(hlt.instance.state)
        self.assertFalse(mt.instance.state)
        self.assertEqual(len(notices), 2)

        await ctrl.stop("hlt")

    async def test_separate_heaters_run_concurrently_without_interference(self):
        hlt = Kettle(id="hlt", name="HLT", type="Dummy", props=Props({}), heater="el-hlt")
        bk = Kettle(id="bk", name="Boil Kettle", type="Dummy", props=Props({}), heater="el-bk")
        ctrl, notices, _ = _make_controller([hlt, bk])

        await ctrl.start("hlt")
        await ctrl.start("bk")
        await asyncio.sleep(0)
        self.assertTrue(hlt.instance.state)
        self.assertTrue(bk.instance.state)
        self.assertEqual(notices, [])

        await ctrl.stop("hlt")
        await ctrl.stop("bk")

    async def test_kettles_without_heater_never_clash(self):
        k1 = Kettle(id="k1", name="Kettle 1", type="Dummy", props=Props({}), heater=None)
        k2 = Kettle(id="k2", name="Kettle 2", type="Dummy", props=Props({}), heater="")
        k3 = Kettle(id="k3", name="Kettle 3", type="Dummy", props=Props({}), heater=None)
        ctrl, notices, _ = _make_controller([k1, k2, k3])

        await ctrl.start("k1")
        await ctrl.start("k2")
        await ctrl.start("k3")
        await asyncio.sleep(0)
        self.assertTrue(k1.instance.state)
        self.assertTrue(k2.instance.state)
        self.assertTrue(k3.instance.state)
        self.assertEqual(notices, [])

        for kid in ("k1", "k2", "k3"):
            await ctrl.stop(kid)

    async def test_immediate_handoff_before_first_loop_tick(self):
        hlt = Kettle(id="hlt", name="HLT", type="Dummy", props=Props({}), heater="el-hlt")
        mt = Kettle(id="mt", name="Mash Tun", type="Dummy", props=Props({}), heater="el-hlt")
        ctrl, notices, _ = _make_controller([hlt, mt])

        await ctrl.start("hlt")
        # No yield before starting mt: cancelling an unstarted task still hands off cleanly
        await ctrl.start("mt")
        await asyncio.sleep(0)
        self.assertFalse(hlt.instance.state)
        self.assertTrue(mt.instance.state)
        self.assertEqual(len(notices), 1)
        await ctrl.stop("mt")

    async def test_failed_stop_warns_and_still_starts_requested_kettle(self):
        hlt = Kettle(id="hlt", name="HLT", type="RefuseStop", props=Props({}), heater="el-hlt")
        mt = Kettle(id="mt", name="Mash Tun", type="Dummy", props=Props({}), heater="el-hlt")
        ctrl, notices, _ = _make_controller([hlt, mt])

        await ctrl.start("hlt")
        await ctrl.start("mt")
        self.assertTrue(mt.instance.state)
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0][2], NotificationType.WARNING)
        self.assertIn("Could not stop", notices[0][1])

        hlt.instance.task.cancel()
        await asyncio.gather(hlt.instance.task, return_exceptions=True)
        await ctrl.stop("mt")


if __name__ == "__main__":
    unittest.main()
