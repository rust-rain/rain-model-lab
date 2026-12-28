#!/usr/bin/env python3
"""Read one Anker smart plug and write its latest value to a small JSON file.

Read only: this program asks for the plug's status and never switches it.
power_logger.py stores the values. It runs separately so that the third-party
library and the cloud login stay away from the root service.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

INTERVAL = 30
MAX_SILENCE = 600     # give up after 10 minutes without a value; systemd restarts
OUT = Path(os.environ.get("RUNTIME_DIRECTORY", ".")) / "latest.json"
PLUG_NAME = os.environ.get("PLUG_NAME", "")


def choose_plug(devices, name):
    """Serial of the plug with this name. Never guess between several plugs."""
    plugs = {sn: d for sn, d in devices.items() if d.get("device_pn") == "A17X8"}
    match = [sn for sn, d in plugs.items()
             if name and name.lower() in str(d.get("alias") or d.get("name") or "").lower()]
    if len(match) == 1:
        return match[0]
    names = [d.get("alias") or d.get("name") for d in plugs.values()]
    raise SystemExit(f"{len(match)} plugs match {name!r}; plugs in the account: {names}")


def reading(data):
    """Reduce the plug's message to what is stored; None when it has no power value."""
    if data.get("power") is None:
        return None
    return {"watts": round(float(data["power"]), 1),
            "volts": data.get("voltage"), "kwh": data.get("output_energy")}


async def main():
    from aiohttp import ClientSession
    from anker_solix_api.api import AnkerSolixApi

    secret = Path(os.environ["CREDENTIALS_DIRECTORY"])
    email, password = ((secret / n).read_text().strip() for n in ("anker-email", "anker-password"))
    async with ClientSession() as web:
        api = AnkerSolixApi(email, password, os.environ.get("ANKER_COUNTRY", "DE"), web)
        await api.update_sites()
        await api.get_bind_devices()
        sn = choose_plug(api.devices, PLUG_NAME)
        mqtt = await api.startMqttSession()
        if not mqtt:
            raise SystemExit("no connection to the Anker message server")
        latest = {}

        # The library calls this for every message, with the decoded values of that message.
        def on_message(session, topic, message, data, model, device_sn, values, *_):
            value = reading(values or {}) if device_sn == sn else None
            if value:
                latest.update(value, ts=int(time.time()))

        mqtt.message_callback(func=on_message)
        mqtt.subscribe(f"{mqtt.get_topic_prefix(deviceDict=api.devices[sn])}#")
        print("connected, reading the plug", flush=True)
        last = time.monotonic()
        while time.monotonic() - last < MAX_SILENCE:
            latest.clear()
            await asyncio.to_thread(mqtt.status_request, api.devices[sn], 5)
            await asyncio.sleep(5)
            if latest:
                last = time.monotonic()
                tmp = OUT.with_suffix(".tmp")
                tmp.write_text(json.dumps(latest))
                tmp.replace(OUT)
            await asyncio.sleep(INTERVAL - 5)
        sys.exit("the plug has not answered for 10 minutes")


if __name__ == "__main__":
    asyncio.run(main())
