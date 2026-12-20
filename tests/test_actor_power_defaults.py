import unittest
from types import SimpleNamespace
from unittest.mock import patch

from cbpi.api.dataclasses import Actor, NotificationType, Props
from cbpi.controller.actor_controller import ActorController
from cbpi.extension.gpioactor import GPIOActor, GPIOPWMActor


class _FakeActorInstance:
    def __init__(self):
        self.state = False
        self.calls = []

    def get_state(self):
        return self.state

    async def on(self, power, output=None):
        self.state = True
        self.calls.append((power, output))

    async def set_power(self, power):
        self.calls.append(("set_power", power))

    async def set_output(self, output):
        self.calls.append(("set_output", output))


def _make_controller(item):
    ws_sent = []
    pushes = []
    cbpi = SimpleNamespace(
        ws=SimpleNamespace(send=lambda payload, *_a: ws_sent.append(payload)),
        push_update=lambda topic, data, *_a: pushes.append((topic, data)),
    )
    ctrl = object.__new__(ActorController)
    ctrl.cbpi = cbpi
    ctrl.data = [item]
    ctrl.update_key = "actorupdate"
    ctrl.sorting = True
    return ctrl, ws_sent, pushes


def _make_gpio_actor(cls):
    notices = []
    updates = []

    async def actor_update(actor_id, power, output=None, maxoutput=None):
        updates.append((actor_id, power))

    cbpi = SimpleNamespace(
        notify=lambda title, msg, type=NotificationType.INFO: notices.append(
            (title, msg, type)
        ),
        actor=SimpleNamespace(actor_update=actor_update),
    )
    props = Props({"GPIO": 17, "Inverted": "No", "SamplingTime": 2, "Frequency": 0.5})
    actor = cls(cbpi, "heater-1", props)
    actor.gpio = 17
    actor.inverted = False if cls is GPIOActor else "No"
    actor.sampleTime = 2
    actor.frequency = 0.5
    actor.p = None
    actor.state = False
    actor.power = None
    return actor, notices, updates


class ActorPowerDefaultsTest(unittest.IsolatedAsyncioTestCase):
    async def test_controller_on_preserves_zero_power_and_output(self):
        inst = _FakeActorInstance()
        item = Actor(id="a1", name="Heater", power=0, output=0, maxoutput=100, instance=inst)
        ctrl, _, _ = _make_controller(item)

        ok = await ctrl.on("a1")
        self.assertTrue(ok)
        self.assertEqual(inst.calls, [(0, 0)])

    async def test_controller_on_defaults_to_100_only_when_unset(self):
        inst = _FakeActorInstance()
        item = Actor(id="a1", name="Heater", power=None, output=None, maxoutput=100, instance=inst)
        ctrl, _, _ = _make_controller(item)

        ok = await ctrl.on("a1")
        self.assertTrue(ok)
        self.assertEqual(inst.calls, [(100, 100)])

    async def test_actor_update_preserves_zero_output(self):
        item = Actor(id="a1", name="Heater", power=50, output=50, maxoutput=100)
        ctrl, _, _ = _make_controller(item)

        await ctrl.actor_update("a1", power=0, output=0)
        self.assertEqual(item.power, 0)
        self.assertEqual(item.output, 0)

    async def test_gpio_setpower_empty_payload_never_defaults_to_100(self):
        for cls in (GPIOActor, GPIOPWMActor):
            with self.subTest(cls=cls.__name__):
                actor, notices, updates = _make_gpio_actor(cls)
                # Unset power stays safe at 0 (never 100) and warns
                await actor.setpower()
                self.assertEqual(actor.power, 0)
                self.assertEqual(updates[-1], ("heater-1", 0))
                self.assertEqual(len(notices), 1)
                self.assertEqual(notices[0][2], NotificationType.WARNING)

                # Existing power (e.g. 35%) stays unchanged when omitted or wrong-case key
                actor.power = 35
                await actor.setpower(power=80)
                self.assertEqual(actor.power, 35)
                self.assertEqual(updates[-1], ("heater-1", 35))
                self.assertEqual(len(notices), 2)

    async def test_gpio_setpower_clamps_valid_and_rejects_malformed(self):
        for cls in (GPIOActor, GPIOPWMActor):
            with self.subTest(cls=cls.__name__):
                actor, _, _ = _make_gpio_actor(cls)
                await actor.setpower(Power=42)
                self.assertEqual(actor.power, 42)
                await actor.setpower(Power=-10)
                self.assertEqual(actor.power, 0)
                await actor.setpower(Power=150)
                self.assertEqual(actor.power, 100)

                actor.power = 25
                for bad in ("", "abc", "nan", "inf", float("nan"), float("inf")):
                    with self.assertRaises(ValueError):
                        await actor.setpower(Power=bad)
                    self.assertEqual(actor.power, 25)

    async def test_gpio_on_at_zero_power_keeps_pin_low(self):
        actor, _, _ = _make_gpio_actor(GPIOActor)
        with patch("cbpi.extension.gpioactor.GPIO.output") as mock_out:
            await actor.on(power=0)
        self.assertEqual(actor.power, 0)
        self.assertTrue(actor.state)
        mock_out.assert_called_once_with(17, 0)


if __name__ == "__main__":
    unittest.main()
