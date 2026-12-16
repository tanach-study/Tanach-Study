"""Datadog Agent check: how old the last good content dump is.

This file does not run in the app. `tanach-deploy` copies it out of the image into
the Datadog Agent container, which runs it every minute (see
`tanach_content_export.yaml`, copied beside it). It reads the state file that
`manage.py export_content` writes (`tssite/content_export.py`) from a directory the
deploy mounts into the Agent read-only, so the Agent needs no AWS access. It must
only import what the Agent has: the standard library and `datadog_checks`.
"""

import json
import os
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # The Agent's base class is not installed here; this is the part we use.
    class AgentCheck:
        def gauge(
            self, name: str, value: float, tags: list[str] | None = None
        ) -> None: ...
else:
    from datadog_checks.base import AgentCheck

# Where the deploy mounts the host's state directory, and the file in it (the same
# as `STATE_DIR_ENV`'s target and `STATE_FILE` in tssite/content_export.py; a test
# keeps them in step). `installed` is made by the deploy: until the first good
# dump, the age counts from it.
STATE_DIR = "/var/lib/tanach-export"
STATE_FILE = "state.json"
INSTALLED_MARKER = "installed"
PREFIX = "tanach_study.content_export"


class TanachContentExportCheck(AgentCheck):
    def check(self, instance: dict[str, str]) -> None:
        folder = instance.get("state_dir", STATE_DIR)
        last_success: float | None = None
        status: str | None = None
        duration: float | None = None
        try:
            with open(os.path.join(folder, STATE_FILE)) as f:
                state = json.load(f)
            last_success = state.get("last_success")
            status = state.get("status")
            duration = state.get("duration_seconds")
        except (OSError, ValueError):
            pass
        if last_success is None:
            try:
                last_success = os.stat(os.path.join(folder, INSTALLED_MARKER)).st_mtime
            except OSError:
                return
        tags = ["service:tanach-study-app"]
        self.gauge(f"{PREFIX}.age_seconds", max(0, time.time() - last_success), tags)
        if status is not None:
            self.gauge(f"{PREFIX}.last_status", 1 if status == "success" else 0, tags)
        if duration is not None:
            self.gauge(f"{PREFIX}.duration_seconds", duration, tags)
