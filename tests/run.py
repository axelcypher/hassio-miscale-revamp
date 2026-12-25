"""Runs the add-on's script unchanged. Only its surroundings are the test's: the options file, the address of Home
Assistant and the waits (10 s before the next attempt become 0.05 s)."""
import asyncio
import builtins
import os
import runpy
import sys
import time
from pathlib import Path

import aiohttp

original_open, original_connect = builtins.open, aiohttp.ClientSession.ws_connect
builtins.open = lambda file, *args, **options: original_open(
    os.environ["TEST_OPTIONS"] if file == "/data/options.json" else file, *args, **options)
aiohttp.ClientSession.ws_connect = lambda self, url, **options: original_connect(
    self, url.replace("ws://supervisor/", os.environ["TEST_SUPERVISOR"]), **options)
for module in (asyncio, time):
    module.sleep = lambda seconds, sleep=module.sleep: sleep(min(seconds, 0.05))

sys.path[0] = str(Path(__file__).parents[1] / "mi-scale/src")
runpy.run_path(sys.path[0] + "/Xiaomi_Scale.py", run_name="__main__")
