# Test data

`pw-dump-*.json` follow the structure of `pw-dump` (PipeWire 1.x): a JSON
array of objects with `id`, `type`, `info.state` and `info.props`. They
were written by hand, from the format, before the audio stack ran on the
Pi; the node properties are the ones PipeWire's bluez5 plugin and mpd's
PipeWire output set. When the Pi plays from a phone or over UPnP, replace
them with real recordings (`pw-dump > pw-dump-bluetooth.json`, as user
`player`) and keep the tests passing (task 4.5 of `add-audio-player`).

Bluetooth addresses here are made up.
