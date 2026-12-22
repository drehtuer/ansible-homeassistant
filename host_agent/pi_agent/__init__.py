"""pi-agent: the bridge between this host and Home Assistant over MQTT.

It runs as the audio user's systemd user service and

* announces its entities through Home Assistant's MQTT discovery,
* is BlueZ's pairing agent and opens the pairing window on request,
* publishes Bluetooth devices, the active audio stream, the Pi's health
  and recent journal errors.

Its only runtime dependencies are the standard library and the Ubuntu
packages python3-paho-mqtt, python3-dbus-next, python3-mpd and
python3-systemd, so it is deployed as plain files without a virtualenv.
The modules that talk to those libraries (``bluez``, ``mqtt``,
``sources``, ``journal``) are kept apart from the logic, which is pure and
unit-tested.
"""

__version__ = "0.1.0"
