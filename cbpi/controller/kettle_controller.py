import asyncio
import logging

from cbpi.api.dataclasses import Kettle, Props
from cbpi.controller.basic_controller2 import BasicController
from tabulate import tabulate


class KettleController(BasicController):

    def __init__(self, cbpi):
        super(KettleController, self).__init__(cbpi, Kettle, "kettle.json")
        self.update_key = "kettleupdate"
        self.autostart = False

    def create(self, data):
        return Kettle(
            data.get("id"),
            data.get("name"),
            type=data.get("type"),
            props=Props(data.get("props", {})),
            sensor=data.get("sensor"),
            heater=data.get("heater"),
            agitator=data.get("agitator"),
        )

    @staticmethod
    def _is_running(instance):
        if instance is None:
            return False
        task = getattr(instance, "task", None)
        if task is not None and task.done():
            return False
        return bool(getattr(instance, "state", False))

    async def start(self, id):
        try:
            await self._stop_shared_heaters(id)
        except Exception as e:
            logging.debug("Shared-heater handoff skipped for %s: %s", id, e)
        await super().start(id)

    async def _stop_shared_heaters(self, id):
        item = self.find_by_id(id)
        heater = getattr(item, "heater", None)
        if not heater:
            return
        clashes = [
            other
            for other in self.data
            if other.id != item.id
            and getattr(other, "heater", None) == heater
            and self._is_running(getattr(other, "instance", None))
        ]
        if not clashes:
            return

        stopped, failed = [], []
        for other in clashes:
            try:
                await self.stop(other.id)
            except Exception as e:
                logging.error(
                    "Kettle: could not stop '%s' on shared heater: %s",
                    getattr(other, "name", other.id),
                    e,
                )
            if self._is_running(getattr(other, "instance", None)):
                failed.append(other)
            else:
                stopped.append(other)

        starting = getattr(item, "name", id)
        if stopped:
            names = ", ".join(
                "'{}'".format(getattr(k, "name", k.id)) for k in stopped
            )
            verb = "was" if len(stopped) == 1 else "were"
            message = (
                "{} AUTO {} stopped because '{}' shares the same heater.".format(
                    names, verb, starting
                )
            )
            logging.info("Kettle: %s", message)
            try:
                from cbpi.api.dataclasses import NotificationType

                self.cbpi.notify("Shared heater", message, NotificationType.INFO)
            except Exception:
                self.cbpi.notify("Shared heater", message)

        if failed:
            names = ", ".join(
                "'{}'".format(getattr(k, "name", k.id)) for k in failed
            )
            message = (
                "Could not stop {} AUTO before starting '{}' on the same "
                "heater. Stop whichever one you do not want controlling it.".format(
                    names, starting
                )
            )
            logging.warning("Kettle: %s", message)
            try:
                from cbpi.api.dataclasses import NotificationType

                self.cbpi.notify("Shared heater", message, NotificationType.WARNING)
            except Exception:
                self.cbpi.notify("Shared heater", message)

    async def toggle(self, id):

        try:
            item = self.find_by_id(id)

            if item.instance is None or item.instance.state == False:
                await self.start(id)
            else:
                await item.instance.stop()
                item.instance.running = False
            await self.push_udpate()
        except Exception as e:
            logging.error("Failed to switch on KettleLogic {} {}".format(id, e))

    async def set_target_temp(self, id, target_temp):
        try:
            item = self.find_by_id(id)
            item.target_temp = target_temp
            await self.save()
        except Exception as e:
            logging.error("Failed to set Target Temp {} {}".format(id, e))

    async def stop(self, id):
        try:
            logging.info("Stop Kettle {}".format(id))
            item = self.find_by_id(id)
            if item.instance:
                try:
                    await item.instance.stop()
                except asyncio.CancelledError:
                    task = getattr(item.instance, "task", None)
                    if task is None or not task.cancelled():
                        raise
                    item.instance.state = False
                item.instance.running = False
            await self.push_udpate()
        except Exception as e:
            logging.error("Failed to switch off KettleLogic {} {}".format(id, e))
