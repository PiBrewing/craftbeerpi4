import logging

from cbpi.api.dataclasses import Actor
from cbpi.controller.basic_controller2 import BasicController
from tabulate import tabulate


class ActorController(BasicController):

    def __init__(self, cbpi):
        super(ActorController, self).__init__(cbpi, Actor, "actor.json")
        self.update_key = "actorupdate"
        self.sorting = True

    async def shutdown(self, app=None):
        """Switch every actor off before the process exits.

        The base implementation only cancels each actor's asyncio task. For a GPIO
        actor that task is the PWM duty loop in gpioactor.run(), which sets the pin
        HIGH and then awaits; cancelling it mid-cycle leaves the pin latched HIGH.
        Nothing calls GPIO.cleanup() either, and RPi.GPIO does not reset pins when
        the process exits - so stopping the service with a heater on left a
        kilowatt element energized indefinitely with nothing supervising it.

        Actors are switched off first, so the duty loop stops driving the pin, and
        again afterwards so a loop that was mid-cycle cannot leave the output on.
        """
        for item in self.data:
            try:
                if item.instance is not None:
                    await item.instance.off()
            except Exception as e:
                logging.error("Failed to switch off actor %s during shutdown: %s", item.id, e)

        try:
            await super().shutdown(app)
        finally:
            # Always re-confirm, even if task cancellation raised: leaving an
            # element energized is worse than a noisy shutdown.
            for item in self.data:
                try:
                    if item.instance is not None:
                        await item.instance.off()
                except Exception as e:
                    logging.error("Failed to confirm actor %s off during shutdown: %s", item.id, e)

    async def stop(self, id):
        # Called before an actor is edited or deleted: stopping only ended its
        # loop, so an actor deleted or re-pointed (e.g. to another GPIO) while
        # on kept its output energized with nothing left to switch it off.
        item = self.find_by_id(id)
        try:
            if item is not None and item.instance is not None:
                await item.instance.off()
        except Exception as e:
            logging.error("Failed to switch off actor {} before stopping it: {}".format(id, e))
        await super().stop(id)

    async def on(self, id, power=None, output=None):
        try:
            item = self.find_by_id(id)
            if power is None:
                logging.info("Power is none")
                if item.power is not None:
                    power = item.power
                else:
                    power = 100

            if output is None:
                logging.info("Output is none")
                if item.output is not None:
                    output = item.output
                else:
                    output = 100
            if item.instance.state is False:
                try:
                    await item.instance.on(power, output)
                except:
                    await item.instance.on(power)
                # await self.push_udpate()
                self.cbpi.ws.send(
                    dict(
                        topic=self.update_key,
                        data=list(map(lambda item: item.to_dict(), self.data)),
                    ),
                    self.sorting,
                )
                self.cbpi.push_update(
                    "cbpi/actorupdate/{}".format(id), item.to_dict(), True
                )
            else:
                await self.set_power(id, power)
                await self.set_output(id, output)
            return True
        except Exception as e:
            logging.error("Failed to switch on Actor {} {}".format(id, e))
            return False

    async def off(self, id):
        try:
            item = self.find_by_id(id)
            if item.instance.state is True:
                await item.instance.off()
                # await self.push_udpate()
                self.cbpi.ws.send(
                    dict(
                        topic=self.update_key,
                        data=list(map(lambda item: item.to_dict(), self.data)),
                    ),
                    self.sorting,
                )
                self.cbpi.push_update("cbpi/actorupdate/{}".format(id), item.to_dict())
            return True
        except Exception as e:
            logging.error("Failed to switch off Actor {} {}".format(id, e))
            return False

    async def toogle(self, id):
        try:
            item = self.find_by_id(id)
            instance = item.get("instance")
            await instance.toggle()
            self.cbpi.ws.send(
                dict(
                    topic=self.update_key,
                    data=list(map(lambda item: item.to_dict(), self.data)),
                ),
                self.sorting,
            )
            self.cbpi.push_update("cbpi/actorupdate/{}".format(id), item.to_dict())
        except Exception as e:
            logging.error("Failed to toggle Actor {} {}".format(id, e))

    async def set_power(self, id, power):
        try:
            item = self.find_by_id(id)
            await item.instance.set_power(power)
            output = round(item.maxoutput * power / 100)
            if item.output != output:
                item.output = output

        except Exception as e:
            logging.error("Failed to set power {} {}".format(id, e))

    async def set_output(self, id, output):
        try:
            item = self.find_by_id(id)
            await item.instance.set_output(output)
            if item.output != output:
                item.output = output
                power = round(output / item.maxoutput * 100)
                if item.power != power:
                    await item.instance.set_power(power)
        except Exception as e:
            logging.error("Failed to set output {} {}".format(id, e))

    async def actor_update(self, id, power, output=None, maxoutput=None):
        try:
            item = self.find_by_id(id)
            if maxoutput is not None:
                item.maxoutput = maxoutput
            item.power = round(power)
            if output is not None:
                item.output = round(output)

            # await self.push_udpate()
            self.cbpi.ws.send(
                dict(
                    topic=self.update_key,
                    data=list(map(lambda item: item.to_dict(), self.data)),
                ),
                self.sorting,
            )
            self.cbpi.push_update("cbpi/actorupdate/{}".format(id), item.to_dict())
        except Exception as e:
            logging.error("Failed to update Actor {} {}".format(id, e))

    async def timeractor_update(self, id, timer):
        try:
            item = self.find_by_id(id)
            item.timer = round(timer)
            # await self.push_udpate()
            self.cbpi.ws.send(
                dict(
                    topic=self.update_key,
                    data=list(map(lambda item: item.to_dict(), self.data)),
                )
            )
            self.cbpi.push_update("cbpi/actorupdate/{}".format(id), item.to_dict())
        except Exception as e:
            logging.error("Failed to update Actor {} {}".format(id, e))

    async def ws_actor_update(self):
        try:
            self.cbpi.ws.send(
                dict(
                    topic=self.update_key,
                    data=list(map(lambda x: x.to_dict(), self.data)),
                ),
                self.sorting,
            )
            return True
        except Exception as e:
            logging.error("Failed to update Actors {}".format(e))
            return False
