import dataclasses
import inspect
import unittest

import cbpi.api.dataclasses as cbpi_dc
from cbpi.api.dataclasses import Actor, Fermenter, FermenterStep, Kettle, Props, Sensor, Step


def _dataclasses_with_props():
    found = []
    for _, cls in inspect.getmembers(cbpi_dc, inspect.isclass):
        if cls.__module__ != cbpi_dc.__name__ or not dataclasses.is_dataclass(cls):
            continue
        if any(f.name == "props" for f in dataclasses.fields(cls)):
            found.append(cls)
    return found


class SharedPropsDefaultTest(unittest.TestCase):
    def test_every_props_dataclass_uses_default_factory(self):
        classes = _dataclasses_with_props()
        self.assertGreaterEqual(len(classes), 6)
        for cls in classes:
            with self.subTest(cls=cls.__name__):
                fld = next(f for f in dataclasses.fields(cls) if f.name == "props")
                self.assertIs(fld.default, dataclasses.MISSING)
                self.assertIsNot(fld.default_factory, dataclasses.MISSING)

    def test_instances_do_not_share_props(self):
        for cls in _dataclasses_with_props():
            with self.subTest(cls=cls.__name__):
                first, second = cls(), cls()
                self.assertIsNot(first.props, second.props)
                first.props.GPIO = 17
                self.assertIsNone(second.props.GPIO)
                self.assertEqual(second.props.to_dict(), {})

    def test_explicit_props_preserved(self):
        for cls in (Actor, Sensor, Kettle, Step, Fermenter, FermenterStep):
            with self.subTest(cls=cls.__name__):
                given = Props({"GPIO": 22})
                obj = cls(props=given)
                self.assertIs(obj.props, given)
                self.assertEqual(obj.props.GPIO, 22)


if __name__ == "__main__":
    unittest.main()
