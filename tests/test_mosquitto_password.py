"""Mosquitto password hashes (roles/mqtt_broker/filter_plugins/mosquitto.py)."""

import base64

import mosquitto

# Written by `mosquitto_passwd -H sha512-pbkdf2` 2.1.4 for the password "pw".
REFERENCE = (
    "$7$20000$apoTz25/QBE1t7iBox2bqTfnpwMY4qWf8krwaovdD8Ca6gzVx8NgV7xrTK4upuQvxSGDMDEd6DsDouj3BMYLLg=="
    "$B3S6KtFVgOQcb+H6DvHzHqe48ItEXEaQQjgYzMBgGv+CMJZXRnYJ9+mYLCdJgTt0pfTVu0/edvT3DwgUUKW4cA=="
)


def test_same_hash_as_mosquitto_passwd():
    salt = base64.b64decode(REFERENCE.split("$")[3])
    assert mosquitto.hash_password("pw", salt) == REFERENCE


def test_stable_and_salted_by_seed():
    first = mosquitto.mosquitto_password("pw", "host:a")
    assert first == mosquitto.mosquitto_password("pw", "host:a")
    assert first != mosquitto.mosquitto_password("pw", "host:b")
    assert first != mosquitto.mosquitto_password("other", "host:a")
