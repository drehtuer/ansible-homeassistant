# Trial plan: rethink instead of LG ThinQ for the washing machine

Status: steps 1 to 4 done; step 5 done, with small points open. The
washer runs through rethink with our own driver, bridged to LG, so the LG app, the ThinQ integration and the "Washer
finished" alert work as before. Written 2026-12-25.

## Goal

The washer reports to Home Assistant over the home network, without LG's
cloud. [rethink](https://github.com/anszom/rethink) imitates that cloud on the
Pi and publishes the washer over MQTT. If the trial passes, it replaces the
LG ThinQ integration; if not, the washer goes back to LG.

## Where we start

| | |
|---|---|
| Washer | LG V4WD85\* washer/dryer (from the manual, MFL71712881), model ID `F_R7_D___W.A__QEUK` |
| rethink support | **Not listed.** Its nearest relative, `F_R7_Y___W.A__QEUK` (LG F4WN508S1), is reported to work through a full wash with a small adapted driver: [issue 313](https://github.com/anszom/rethink/issues/313), still open |
| Pi | 64-bit ARM, for which rethink has an image; about 590 MB of RAM available, no swap |
| MQTT broker | Mosquitto on `127.0.0.1:1883`; usable by rethink as it is |
| Ports 443 and 8883 | Free on the Pi |
| DNS | The washer asks the Pi-hole directly, and in normal operation the FRITZ!Box as well |

The one-letter difference (`D` instead of `Y`) is promising but proves
nothing: the two may arrange their data differently. Pairing usually works
even for unlisted models; what may be missing is the translation to Home
Assistant.

## Risks

- **Unlisted model.** Without a driver the washer appears in rethink but gets
  no entities. Writing one means comparing captured data with the panel.
- **The washer's Wi-Fi is set up again.** rethink's authors call the software
  experimental and the pairing "at your own risk".
- **Without bridge mode, the LG app and the ThinQ integration lose the
  washer.** Bridge mode keeps both, but needs LG's cloud and stores an LG
  login on the Pi. It is meant for the trial, not as the final state.
- **Pairing may not stick.** Issue 313 describes devices dropping off after
  about 13 minutes until bridge mode had been on once. rethink's code has a
  fix for a matching fault (issue 317, in `0.1.6`); whether it covers this is
  untested.
- **The management page has no login.** Anyone who reaches it controls
  rethink, so it must listen on `127.0.0.1` only.
- **Memory.** The Pi has little to spare; measure before and after.

## Steps

### 1. Check without touching the washer (done 2026-12-25)

- **Model:** neither `F_R7_D` nor any other `D___W` model appears in rethink's
  code, issues or pull requests, and a web search found nothing. Issue 313
  stays the best lead. Its driver is not merged.
- **DNS during setup:** when the washer was paired on 24 December, it asked the
  Pi-hole itself for `common.lgthinq.com`, for the IPv6 address first and the
  IPv4 address two seconds later. The redirect can work.
- **DNS afterwards:** in 24 hours, all 69 lookups of the washer's LG server
  that came through the FRITZ!Box were within 5 seconds of one by the washer.
  It very likely uses both, so `rethink.lan` must resolve through both.
- **Lifetime (TTL):** the Pi-hole gives its local names a TTL of 0, which
  rethink says the washer's Wi-Fi module cannot handle. Step 2 works around it.
- **Release:** rethink `0.1.6` is the current code and contains the fix for
  washers that drop off after pairing (issue 317).

Sales model: V4WD85\*, from the manual received later that day.

### 2. Start rethink on the Pi (done 2026-12-25)

Result: rethink `0.1.6` runs from `/srv/rethink`, set up by hand, with a memory
limit of 256 MB; it uses about 85 MB, and the Pi has about 510 MB available
instead of 600. It is connected to the MQTT broker, and its management page
answers only on the Pi itself:
`ssh -L 44401:127.0.0.1:44401 <the Pi>`, then `http://localhost:44401`.

The Pi-hole answers `rethink.lan` with a TTL of 60. Its settings from before are
in `/etc/pihole/pihole.toml.before-rethink`. Changing this setting restarts the
Pi-hole, and names do not resolve for about 20 seconds.

**Needed in the FRITZ!Box** (the exception is set and checked; the fixed address
is set according to the owner):

- add `rethink.lan` to the exceptions from DNS rebind protection;
- always give the Pi the same address.

What was planned:

1. Reserve the Pi's address in the FRITZ!Box. In the Pi-hole, do not
   use "Local DNS records" (TTL 0) but a line in the setting
   `misc.dnsmasq_lines`: `host-record=rethink.lan,<the Pi's address>,60`. A `.local`
   name does not work.
   Check that both the Pi-hole and the FRITZ!Box answer with that address and
   a TTL above 0. If the FRITZ!Box does not, add `rethink.lan` to its
   exceptions from DNS rebind protection.
2. Run `ghcr.io/anszom/rethink` with Docker Compose in `/srv/rethink`, host
   network, pinned to `0.1.6` and its digest.
3. In `config.json`: `hostname` `rethink.lan`, `mqtt_url`
   `mqtt://127.0.0.1:1883`, and
   `"management_port": { "bind": 44401, "address": "127.0.0.1" }`.
   Open the page through an SSH tunnel.

**Stop if** Home Assistant or the audio player suffers from the extra memory.

### 3. Pair the washer (done 2026-12-25)

Result: paired at 23:23 with the Android app, and connected to rethink.

- Model ID `F_R7_D___W.A__QEUK`, **device type `201`** (needed in step 4),
  software 2.9.61, Wi-Fi module QCOM_QCA4010.
- rethink reports the model as unknown, as expected, so Home Assistant gets no
  entities. The packets start with `AA` and end with `BB`, the same framing as
  the washer in issue 313.
- The redirect needed one more line than planned: with `host-record` alone the
  Pi-hole still gave out LG's IPv6 addresses. `local=/common.lgthinq.com/` stops
  that. Both lines are removed again; `rethink.lan` stays.

The FRITZ!Box exception for `common.lgthinq.com` is no longer needed; the one for
`rethink.lan` is.

What was planned:

Do this with the drum empty and no wash running.

1. In the Pi-hole, add
   `host-record=common.lgthinq.com,<the Pi's address>,60` the same way. The FRITZ!Box
   would need the same exception for this name if the washer asks it; at the
   last pairing the washer asked the Pi-hole. Check with a
   lookup that no IPv6 address is returned any more, because the washer asks
   for that first, and that the TTL is above 0.
2. Pair with rethink's Android app; it has a check for the DNS redirect. You
   enter the Wi-Fi password yourself.
3. Note the model ID and the three-digit device type from rethink's log.
4. Remove the `common.lgthinq.com` redirect.

**Stop if** pairing fails twice: go to "Way back".

### 4. Turn on bridge mode (done 2026-12-25)

Result: on since 23:31, with device type `201`. The LG app shows the washer, and
Home Assistant's ThinQ entities are back under their old names. Turning the dial
changed the programme time in Home Assistant within a second of the washer's
packet.

- The washer stayed connected in every check from 23:26 to 23:43. The bridge was
  on for most of that, so holding on without it is still to be shown in step 6.
- The LG login and the washer's LG certificate are in `/srv/rethink/data/state`,
  readable by root only. Logging out on the management page turns the bridge off
  for all devices.
- **Good sign for step 5:** the status packets have the same 30-byte records as
  in issue 313, with the programme in byte 7 as in its adapted driver. Code `22`
  is "Quick 30" there, and the washer sent it with a time of 30 minutes.

What was planned:

Log in to LG on the management page yourself and switch the bridge on. The LG
app and the ThinQ integration should then work again, which gives a reference
to compare with, and the current alert keeps working.

### 5. Get entities (done 2026-12-26, small points open)

Result: Home Assistant shows the device "LG Washer" with 16 entities, among them
`sensor.lg_washer_status`, course, temperature, spin, drying mode and remaining
time. In standby, programme time and wash count equal ThinQ's.

- The driver is ours: issue 313's changes plus the drying mode, because this
  washer is a washer/dryer. It is in `rethink-washer-driver.patch` with tests,
  made for rethink `0.1.6`.
- Tested with this washer's packets for five programmes, and with one full wash
  of the related model. rethink's 1511 tests pass.
- It only reads. The one message it sends is the status query on connecting, the
  same one that LG's cloud and rethink's other washer drivers send. Start, pause
  and power are left out, because none of them has been tried on this model.
- On the Pi, two files in `/srv/rethink/driver` are mounted over those of the
  official image. They belong to `0.1.6`: rebuild or remove them before changing
  the image. `compose.yaml.before-driver` is the version without them.
- After rethink restarts, the washer needs one to two minutes to reconnect.
- Checked against the manual and LG's own model file, which rethink fetched
  through the bridge. Corrected: code `04` is Baumwolle+ (Cotton+), not
  Eco 40-60; the drying modes have LG's names. States, temperatures, spin speeds
  and errors were right.
- The panel has 14 dial positions and no Eco 40-60, although the manual lists it.
  On 2026-12-26 the dial was turned through all of them: the codes came in the
  order of the panel, with the default temperatures and spin speeds of LG's model
  file, and steam for Allergy Care and Babybekleidung.

  Clockwise from Koch-/Buntwäsche: `01`, `20`, `1B`, `22`, `18`, `13`, `12`,
  Download/Neu, `2C`, `2D`, `09`, `02`, `07`, `04`.

One full wash with drying, 2026-12-26 (Cotton, 40 °C, 1400 rpm, drying Normal):

| Phase | rethink | ThinQ |
|---|---|---|
| Washing | 16:20:42 | 16:20:43 |
| Rinsing | 17:06:17 | 17:06:18 |
| Spinning | 17:35:48 | 17:35:48 |
| Drying | 18:05:18 | 18:05:19 |
| End | 21:46:05 | 21:46:06 |
| Cool down | 21:46:35 | 21:46:36 |

- Same phases, at most about a second apart; total times equal. The remaining
  times checked gave the same end to within a minute. No connection loss.
- The alert was sent at 21:46:06, at the end of drying. LG's own "complete" event
  also came this time, unlike after the wash on 2026-12-25.

Still open:

- The alert no longer fires from `cool_down`, which follows `end` and would have
  sent it a second time (changed 2026-12-26). To be confirmed when a cool-down
  ends.
- Whether the alert arrived on the phone; Home Assistant only shows it was sent.
- The door lock is not proven. The washer sent one door packet when it was
  switched on; from the start on, the driver derives "locked" from the status.
- **Download/Neu shows the wrong course.** It sends the base course `22`
  (Quick 30) in byte 7 and the downloaded one in byte 22: `49`, Small Load. Byte
  25 holds the downloaded course at all times. The driver should show byte 22
  when it is not 0. To be changed while the washer is idle, because it restarts
  rethink.
- Offer the driver to rethink; the wash was right.

What was planned:

1. Try the driver from issue 313 for `F_R7_D___W.A__QEUK` in a local build.
2. Run one full wash. Compare status, programme and remaining time with the
   panel and with ThinQ.
3. If values are wrong, capture the data and adapt the driver. Offer the
   result to rethink, so that we need no build of our own for long.

**Stop if** the wash status is still not reliable after two or three washes.

### 6. Run without LG

Switch the bridge off. For two weeks, check that:

- every wash is reported from start to end;
- the washer comes back by itself after a power cut, a Pi restart and a
  router restart;
- it works with the washer's internet access blocked in the FRITZ!Box.

### 7. Decide

- **Passed:** add a `rethink` role to this repository through an OpenSpec
  change, point the "Washer finished" automation to the new status sensor, and
  remove the LG ThinQ integration. rethink's last wash status should be `End`;
  ThinQ's was `sleep`.
- **Failed:** way back.

## Way back

1. Remove both `host-record` lines from the Pi-hole. Run
   `sudo docker compose down` in `/srv/rethink`.
2. Set the washer's Wi-Fi up again with the LG ThinQ app.
3. Reload the LG ThinQ integration and check that the entity names are the
   same, because the automation uses `sensor.bathroom_washer_current_status`.

rethink's authors say they took care that a washer can return to LG, but do
not guarantee it.

## If only the alert matters

A metering plug such as the FRITZ!Smart Energy 200 already in use shows
"running" and "finished" locally, without changing the washer. Check first
that it is rated for the washer's heating load.

## Sources

- [Installing rethink-cloud](https://github.com/anszom/rethink/wiki/Installing-rethink%E2%80%90cloud)
- [Bridge mode](https://github.com/anszom/rethink/wiki/Bridge)
- [Adding support for a new device](https://github.com/anszom/rethink/wiki/Adding-support-for-a-new-device)
- [Supported appliances](https://github.com/anszom/rethink/blob/master/docs/supported-appliances.md)
