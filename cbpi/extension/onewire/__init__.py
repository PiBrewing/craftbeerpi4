# -*- coding: utf-8 -*-
import asyncio
import logging
import os
import threading
import time
from subprocess import call

from aiohttp import web
from cbpi.api import *
from cbpi.api.dataclasses import NotificationAction, NotificationType


def getSensors():
    try:
        arr = []
        for dirname in os.listdir("/sys/bus/w1/devices"):
            if dirname.startswith("28") or dirname.startswith("10"):
                arr.append(dirname)
        return arr
    except:
        return []


def _scratchpad_is_empty(crc_line):
    """True when the DS18B20 returned nine zero bytes.

    An unpowered or unresponsive part answers with an all-zero scratchpad.
    The driver computes CRC-8 over nine zero bytes, gets 0x00, matches the
    stored 0x00 CRC byte, and reports YES with t=0 (0 C / 32 F). Left
    unchecked, that refreshes ReadThread.timestamp and defeats stale_after,
    feeding a fresh 0 C reading to kettle control.

    A genuine 0 C ice-water reading still carries non-zero alarm, config, and
    reserved bytes in positions 2 through 7 (e.g. 00 00 4b 46 7f ff 0c 10 ...),
    so it is accepted normally.
    """
    fields = crc_line.split(" ")
    if len(fields) < 9:
        return False
    try:
        return all(int(b, 16) == 0 for b in fields[:9])
    except ValueError:
        return False


class ReadThread(threading.Thread):

    value = 0

    def __init__(self, sensor_name):
        threading.Thread.__init__(self)
        self.value = 0
        # monotonic time of the last successful read, None until the first one
        self.timestamp = None
        self.sensor_name = sensor_name
        self.runnig = True
        self._empty_scratchpad_logged = False

    def shutdown(self):
        pass

    def stop(self):
        self.runnig = False

    def run(self):

        while self.runnig:
            try:
                if self.sensor_name is None:
                    return
                with open(
                    "/sys/bus/w1/devices/%s/w1_slave" % self.sensor_name, "r"
                ) as content_file:
                    content = content_file.read()
                    crc_line = content.split("\n")[0]
                    if crc_line.split(" ")[11] == "YES":
                        if _scratchpad_is_empty(crc_line):
                            if not self._empty_scratchpad_logged:
                                self._empty_scratchpad_logged = True
                                logging.warning(
                                    "OneWire %s: ignoring all-zero scratchpad "
                                    "(passes CRC as 0 C); further occurrences "
                                    "suppressed until a valid read recovers",
                                    self.sensor_name,
                                )
                        else:
                            temp = float(content.split("=")[-1]) / 1000  # temp in Celcius
                            self.value = temp
                            self.timestamp = time.monotonic()
                            self._empty_scratchpad_logged = False
            except:
                pass

            time.sleep(1)


@parameters(
    [
        Property.Select(label="Sensor", options=getSensors()),
        Property.Number(
            label="offset",
            configurable=True,
            default_value=0,
            description="Sensor Offset (Default is 0)",
        ),
        Property.Select(
            label="Interval",
            options=[1, 5, 10, 30, 60],
            default_value=1,
            description="Interval in Seconds",
        ),
        Property.Kettle(
            label="Kettle",
            description="Reduced logging if Kettle is inactive / range warning in dashboard(only Kettle or Fermenter to be selected)",
        ),
        Property.Fermenter(
            label="Fermenter",
            description="Reduced logging in seconds if Fermenter is inactive / range warning in dashboard (only Kettle or Fermenter to be selected)",
        ),
        Property.Number(
            label="ReducedLogging",
            configurable=True,
            default_value=60,
            description="Reduced logging frequency in seconds if selected Kettle or Fermenter is inactive (default: 60 sec | disabled: 0)",
        ),
        Property.Number(
            label="TempRange",
            configurable=True,
            default_value=0,
            unit="degree",
            description="Temp range in degree between reading and target temp of fermenter/kettle. Larger difference shows different color in dashboard (default:0 | deactivated: 0)",
        ),
    ]
)
class OneWire(CBPiSensor):

    def __init__(self, cbpi, id, props):
        super(OneWire, self).__init__(cbpi, id, props)
        self.value = 200

    async def start(self):
        await super().start()
        self.name = self.props.get("Sensor")
        self.interval = int(self.props.get("Interval", 60))
        # a missing or failing probe keeps the last (or initial) value: it must
        # not drive control once no read succeeded for a few intervals
        self.stale_after = 2 * self.interval + 30
        self.offset = float(self.props.get("offset", 0))

        self.reducedfrequency = float(self.props.get("ReducedLogging", 60))
        if self.reducedfrequency < 0:
            self.reducedfrequency = 0
        self.lastlog = 0
        self.temprange = float(self.props.get("TempRange", 0))
        self.sensor = self.get_sensor(self.id)
        self.kettleid = self.props.get("Kettle", None)
        self.fermenterid = self.props.get("Fermenter", None)
        self.reducedlogging = True if self.kettleid or self.fermenterid else False

        if self.kettleid is not None and self.fermenterid is not None:
            self.reducedlogging = False
            self.cbpi.notify(
                "OneWire Sensor",
                "Sensor '"
                + str(self.sensor.name)
                + "' cant't have Fermenter and Kettle defined for reduced logging / range warning.",
                NotificationType.WARNING,
                action=[NotificationAction("OK", self.Confirm)],
            )
        if (self.reducedfrequency != 0) and (self.interval >= self.reducedfrequency):
            self.reducedlogging = False
            self.cbpi.notify(
                "OneWire Sensor",
                "Sensor '"
                + str(self.sensor.name)
                + "' has shorter or equal 'reduced logging' compared to regular interval.",
                NotificationType.WARNING,
                action=[NotificationAction("OK", self.Confirm)],
            )

        self.t = ReadThread(self.name)
        self.t.daemon = True

        def shutdown():
            shutdown.cb.shutdown()

        shutdown.cb = self.t
        self.t.start()

    async def Confirm(self, **kwargs):
        pass

    async def stop(self):
        try:
            self.t.stop()
            self.running = False
        except:
            pass

    async def run(self):

        self.kettle = (
            self.get_kettle(self.kettleid) if self.kettleid is not None else None
        )
        self.fermenter = (
            self.get_fermenter(self.fermenterid)
            if self.fermenterid is not None
            else None
        )

        while self.running == True:
            self.TEMP_UNIT = self.get_config_value("TEMP_UNIT", "C")
            if self.t.timestamp is None:
                # nothing read yet: 0 is not a temperature
                await asyncio.sleep(1)
                continue
            if (
                self.TEMP_UNIT == "C"
            ):  # Report temp in C if nothing else is selected in settings
                self.value = round((self.t.value + self.offset), 2)
            else:  # Report temp in F if unit selected in settings
                self.value = round((9.0 / 5.0 * self.t.value + 32 + self.offset), 2)
            self.push_update(self.value)
            self.value_time = self.t.timestamp
            if self.reducedlogging:
                await self.logvalue()
            else:
                logging.debug("OneWire {} regular logging".format(self.sensor.name))
                self.log_data(self.value)
                self.lastlog = time.time()
            await asyncio.sleep(self.interval)

    async def logvalue(self):
        now = time.time()
        logging.info("OneWire {} logging subroutine".format(self.sensor.name))
        if self.kettle is not None:
            try:
                kettlestatus = self.kettle.instance.state
            except:
                kettlestatus = False
            if kettlestatus:
                self.log_data(self.value)
                logging.info("OneWire {} Kettle Active".format(self.sensor.name))
                self.lastlog = time.time()
            else:
                logging.info("OneWire {} Kettle Inactive".format(self.sensor.name))
                if self.reducedfrequency != 0:
                    if now >= self.lastlog + self.reducedfrequency:
                        self.log_data(self.value)
                        self.lastlog = time.time()
                        logging.info("Logged with reduced freqency")
                        pass

        if self.fermenter is not None:
            try:
                fermenterstatus = self.fermenter.instance.state
            except:
                fermenterstatus = False
            if fermenterstatus:
                self.log_data(self.value)
                logging.info("OneWire {} Fermenter Active".format(self.sensor.name))
                self.lastlog = time.time()
            else:
                logging.info("OneWire {} Fermenter Inactive".format(self.sensor.name))
                if self.reducedfrequency != 0:
                    if now >= self.lastlog + self.reducedfrequency:
                        self.log_data(self.value)
                        self.lastlog = time.time()
                        logging.info("Logged with reduced freqency")
                        pass

    def get_state(self):
        return dict(value=self.value)


def setup(cbpi):
    cbpi.plugin.register("OneWire", OneWire)
    try:
        # Global Init
        call(["sudo", "modprobe", "w1-gpio"])
        call(["sudo", "modprobe", "w1-therm"])
    except Exception as e:
        pass
