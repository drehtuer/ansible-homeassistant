"""Set Home Assistant up through its own API, as its first-start pages do.

Runs inside the Home Assistant container (role home_assistant), which has
aiohttp. Reads the settings as JSON on stdin and prints one JSON object:
``changes``, what was (or in check mode would be) changed; ``notes``; and
``failed``, an error message, when it stopped early. It never prints a
credential.
"""

import asyncio
import contextlib
import json
import sys

import aiohttp

URL = "http://127.0.0.1:8123"
CLIENT_ID = f"{URL}/"
START_TIMEOUT = 300
# First-start pages after the owner account.
LATER_STEPS = ("core_config", "analytics", "integration")
BLUETOOTH_TIMEOUT = 30
# Seen on the Pi: the FRITZ!Box did not answer right after the first start,
# and did a minute later. A refused login is not retried.
CONNECT_ATTEMPTS = 3
CONNECT_DELAY = 10
# After a restart was asked for, the old process still answers for a moment.
RESTART_DELAY = 20
# In a dashboard: what the entity IDs of its device start with.
PLACEHOLDER = "@PRINTER@"


class SetupError(Exception):
    """Home Assistant refused something."""


class NoConnection(SetupError):
    """An integration could not reach its device."""


class HomeAssistant:
    """The HTTP and WebSocket APIs."""

    def __init__(self, session, settings):
        self.session = session
        self.settings = settings
        self.check = settings["check"]
        self.token = None
        self.refresh_token = None
        self.socket = None
        self.message_id = 0
        self.changes = []
        self.notes = []
        self.restart_needed = False

    async def request(self, method, path, *, what, **kwargs):
        """Call the HTTP API and return its JSON."""
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        async with self.session.request(method, URL + path, headers=headers, **kwargs) as response:
            if response.status >= 400:
                # Form errors name the field at fault, not its value.
                try:
                    errors = (await response.json()).get("errors", "")
                except (aiohttp.ClientError, ValueError, AttributeError):
                    errors = ""
                raise SetupError(f"{what}: HTTP {response.status} {errors}".strip())
            return await response.json()

    async def command(self, kind, **fields):
        """Send one WebSocket command and return its result."""
        self.message_id += 1
        await self.socket.send_json({"id": self.message_id, "type": kind, **fields})
        while True:
            answer = await self.socket.receive_json(timeout=60)
            if answer.get("id") == self.message_id and answer["type"] == "result":
                break
        if not answer["success"]:
            raise SetupError(f"{kind}: {answer['error'].get('message')}")
        return answer["result"]

    async def wait_until_started(self):
        """Return the finished onboarding steps once the API answers."""
        for _ in range(START_TIMEOUT // 2):
            try:
                async with self.session.get(f"{URL}/api/onboarding") as response:
                    # Once everything is done, the next start leaves this
                    # address out. The server only listens when it is decided.
                    if response.status == 404:
                        return {"user", *LATER_STEPS}
                    if response.status == 200:
                        return {step["step"] for step in await response.json() if step["done"]}
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(2)
        raise SetupError(f"no answer within {START_TIMEOUT} seconds")

    async def create_owner(self):
        """Create the owner account and return an authorization code."""
        owner = self.settings["owner"]
        result = await self.request(
            "POST",
            "/api/onboarding/users",
            what="creating the owner account",
            json={
                **owner,
                "client_id": CLIENT_ID,
                "language": self.settings["core"]["language"],
            },
        )
        self.changes.append("owner account created")
        return result["auth_code"]

    async def log_in(self):
        """Log in with the owner's password and return an authorization code."""
        flow = await self.request(
            "POST",
            "/auth/login_flow",
            what="starting a login",
            json={
                "client_id": CLIENT_ID,
                "handler": ["homeassistant", None],
                "redirect_uri": CLIENT_ID,
            },
        )
        owner = self.settings["owner"]
        result = await self.request(
            "POST",
            f"/auth/login_flow/{flow['flow_id']}",
            what="logging in",
            json={
                "client_id": CLIENT_ID,
                "username": owner["username"],
                "password": owner["password"],
            },
        )
        if result["type"] == "create_entry":
            return result["result"]
        if result.get("step_id") == "mfa":
            raise SetupError("the owner account asks for a second factor")
        raise SetupError(
            "login refused: home_assistant_owner_username and"
            " home_assistant_owner_password do not match the account"
        )

    async def connect(self, code):
        """Turn an authorization code into a session."""
        tokens = await self.request(
            "POST",
            "/auth/token",
            what="getting a token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": CLIENT_ID,
            },
        )
        self.token = tokens["access_token"]
        self.refresh_token = tokens["refresh_token"]
        self.socket = await self.session.ws_connect(f"{URL}/api/websocket", max_msg_size=0)
        await self.socket.receive_json()
        await self.socket.send_json({"type": "auth", "access_token": self.token})
        if (await self.socket.receive_json())["type"] != "auth_ok":
            raise SetupError("the WebSocket API refused the token")

    async def wait_until_running(self):
        """Wait until every integration had its chance to load.

        The API answers earlier. On the Pi a new container needs more than a
        minute from there, because it installs integrations' packages again.
        """
        for _ in range(START_TIMEOUT // 2):
            if (await self.command("get_config"))["state"] == "RUNNING":
                return
            await asyncio.sleep(2)
        raise SetupError(f"still starting after {START_TIMEOUT} seconds")

    async def disconnect(self):
        """Log out, so runs do not pile up sessions in the user's profile."""
        if self.socket:
            await self.socket.close()
            self.socket = None
        if self.refresh_token:
            async with self.session.post(f"{URL}/auth/revoke", data={"token": self.refresh_token}):
                pass
            self.refresh_token = self.token = None

    async def configure_core(self):
        """Set location, units, language and so on where they differ."""
        current = await self.command("get_config")
        metric = current["unit_system"]["length"] == "km"
        current["unit_system"] = "metric" if metric else "us_customary"
        wanted = {
            key: value
            for key, value in self.settings["core"].items()
            if value is not None and current.get(key) != value
        }
        if not wanted:
            return
        if not self.check:
            await self.command("config/core/update", **wanted)
        # Names only: the location is private.
        self.changes.append(f"core settings: {', '.join(sorted(wanted))}")

    async def finish_onboarding(self, done):
        """Mark the remaining first-start pages as done. Analytics stay off."""
        for step in LATER_STEPS:
            if step in done:
                continue
            if not self.check:
                body = (
                    {"client_id": CLIENT_ID, "redirect_uri": CLIENT_ID}
                    if step == "integration"
                    else {}
                )
                await self.request(
                    "POST",
                    f"/api/onboarding/{step}",
                    what=f"onboarding step {step}",
                    json=body,
                )
            self.changes.append(f"onboarding step {step} finished")

    async def entries(self, domain):
        """Return the configured entries of one integration."""
        return [
            entry
            for entry in await self.command("config_entries/get")
            if entry["domain"] == domain and entry["source"] != "ignore"
        ]

    async def fill_in_form(self, domain, answers):
        """Run an integration's one-page setup dialog."""
        flows = "/api/config/config_entries/flow"
        what = f"adding {domain}"
        flow = await self.request("POST", flows, what=what, json={"handler": domain})
        path = f"{flows}/{flow.get('flow_id')}"
        finished = flow["type"] != "form"
        try:
            if not finished:
                flow = await self.request("POST", path, what=what, json=answers)
                finished = flow["type"] in ("create_entry", "abort")
        finally:
            if not finished:
                await self.request("DELETE", path, what=f"cancelling {domain}")
        if flow["type"] != "create_entry":
            reason = flow.get("reason") or flow.get("errors") or flow["type"]
            unreachable = any(
                word in str(reason) for word in ("cannot_connect", "no_devices_found")
            )
            raise (NoConnection if unreachable else SetupError)(f"{what}: {reason}")

    async def add_integration(self, domain, answers):
        """Add an integration by filling in its form, unless it is there."""
        if await self.entries(domain):
            return
        if not self.check:
            for attempt in range(1, CONNECT_ATTEMPTS + 1):
                try:
                    await self.fill_in_form(domain, answers)
                    break
                except NoConnection:
                    if attempt == CONNECT_ATTEMPTS:
                        raise
                    await asyncio.sleep(CONNECT_DELAY)
        self.changes.append(f"integration {domain} added")

    async def marketplace_accepted(self):
        """Return whether the owner accepted the Marketplace's warning."""
        return (await self.command("marketplace/info"))["warning_accepted"]

    async def install_from_marketplace(self, names, first_start):
        """Install integrations from the Marketplace, unless they are there.

        Updates are left to Home Assistant's own update page.
        """
        if not names:
            return
        # Whoever uses the Marketplace has to read its warning, once; on a
        # first start nobody can have.
        if first_start or not await self.marketplace_accepted():
            self.notes.append(
                "Marketplace integrations not installed: open the Marketplace in"
                " Home Assistant, accept its warning and run this again"
            )
            return
        catalog = {
            item["full_name"].lower(): item
            for item in await self.command("marketplace/repositories/list")
        }
        missing = []
        for name in names:
            item = catalog.get(name.lower())
            if item is None:
                raise SetupError(f"{name} is not in the Marketplace")
            if not item["installed"]:
                missing.append(item)
        if not missing:
            return
        for item in missing:
            if not self.check:
                await self.command("marketplace/repository/install", repository=item["id"])
            self.changes.append(f"{item['full_name']} installed")
        self.restart_needed = not self.check

    async def entity_prefixes(self, device):
        """Return what the entity IDs of each matching device start with."""
        devices = {
            item["id"]
            for item in await self.command("config/device_registry/list")
            if item["model"] == device["model"]
        }
        before, after = device["entity"].split(PLACEHOLDER)
        return [
            entity["entity_id"].removeprefix(before).removesuffix(after)
            for entity in await self.command("config/entity_registry/list")
            if entity["platform"] == device["integration"]
            and entity["device_id"] in devices
            and entity["entity_id"].startswith(before)
            and entity["entity_id"].endswith(after)
        ]

    async def add_dashboards(self, dashboards):
        """Add the dashboards that are missing. One that is there stays."""
        if not dashboards:
            return
        present = {item["url_path"] for item in await self.command("lovelace/dashboards/list")}
        for dashboard in dashboards:
            path = dashboard["url_path"]
            if path in present:
                continue
            config = dashboard["config"]
            if "device" in dashboard:
                device = dashboard["device"]
                prefixes = await self.entity_prefixes(device)
                if len(prefixes) != 1:
                    self.notes.append(
                        f"dashboard {path} not created: it needs one {device['model']} of the"
                        f" integration {device['integration']}, found {len(prefixes)}"
                    )
                    continue
                config = json.loads(json.dumps(config).replace(PLACEHOLDER, prefixes[0]))
            if not self.check:
                created = await self.command(
                    "lovelace/dashboards/create",
                    url_path=path,
                    title=dashboard["title"],
                    icon=dashboard["icon"],
                    show_in_sidebar=True,
                    require_admin=False,
                )
                try:
                    await self.command("lovelace/config/save", url_path=path, config=config)
                except SetupError:
                    # Left empty, the next run would take it for finished.
                    await self.command("lovelace/dashboards/delete", dashboard_id=created["id"])
                    raise
            self.changes.append(f"dashboard {path} added")

    async def restart(self):
        """Restart Home Assistant, which loads newly installed integrations."""
        # It is often gone before it answers.
        with contextlib.suppress(TypeError, aiohttp.ClientError):
            await self.command("call_service", domain="homeassistant", service="restart")
        await self.socket.close()
        await asyncio.sleep(RESTART_DELAY)
        await self.wait_until_started()
        self.changes.append("Home Assistant restarted")

    async def disable_bluetooth(self, wait):
        """Disable Bluetooth, which Home Assistant adds on its own."""
        entries = await self.entries("bluetooth")
        # On a first start it may still be on its way.
        for _ in range(BLUETOOTH_TIMEOUT if wait else 0):
            if entries:
                break
            await asyncio.sleep(1)
            entries = await self.entries("bluetooth")
        for entry in entries:
            if entry["disabled_by"]:
                continue
            if not self.check:
                result = await self.command(
                    "config_entries/disable",
                    entry_id=entry["entry_id"],
                    disabled_by="user",
                )
                if result["require_restart"]:
                    self.notes.append("Bluetooth is off after the next restart")
            self.changes.append("integration bluetooth disabled")

    async def run(self):
        """Do everything that is still to do."""
        done = await self.wait_until_started()
        first_start = "user" not in done
        if first_start and self.check:
            self.changes.append("first-start setup")
            return
        try:
            code = await (self.create_owner() if first_start else self.log_in())
            await self.connect(code)
            await self.wait_until_running()
            await self.configure_core()
            await self.finish_onboarding(done)
            for domain, answers in self.settings["integrations"].items():
                await self.add_integration(domain, answers)
            if self.settings["disable_bluetooth"]:
                await self.disable_bluetooth(wait=first_start)
            await self.add_dashboards(self.settings["dashboards"])
            await self.install_from_marketplace(self.settings["marketplace"], first_start)
            if self.restart_needed:
                await self.restart()
        finally:
            await self.disconnect()


async def main():
    """Run the setup and print the result."""
    failed = None
    async with aiohttp.ClientSession() as session:
        setup = HomeAssistant(session, json.load(sys.stdin))
        try:
            await setup.run()
        except SetupError as error:
            failed = str(error)
        except (aiohttp.ClientError, TimeoutError, TypeError) as error:
            failed = f"connection to Home Assistant failed: {type(error).__name__}"
    print(json.dumps({"changes": setup.changes, "notes": setup.notes, "failed": failed}))


asyncio.run(main())
