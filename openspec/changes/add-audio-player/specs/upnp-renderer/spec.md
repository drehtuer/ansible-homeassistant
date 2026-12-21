# Spec Delta

## Purpose

Makes the Pi a network media renderer that UPnP/DLNA and OpenHome control apps can send music to, and gives Home Assistant a player for URLs on the same stereo.

## ADDED Requirements

### Requirement: Discoverable UPnP/DLNA renderer
The Pi SHALL announce itself on the home network as a UPnP/DLNA media renderer under a configurable friendly name and SHALL play the streams a control point sends it.

#### Scenario: Phone control app
- **WHEN** a UPnP control app on a phone on the home network lists renderers
- **THEN** the Pi appears under its friendly name, and a track sent to it plays on the stereo

### Requirement: OpenHome playlists
The renderer SHALL also offer the OpenHome services, so control apps that support them can hand over a playlist that keeps playing after the phone disconnects or sleeps.

#### Scenario: Phone goes to sleep
- **GIVEN** an OpenHome-capable app queued several tracks on the Pi
- **WHEN** the phone's screen turns off or the app is closed
- **THEN** playback continues through the queue

### Requirement: Renderer advertises only the renderer
The renderer SHALL NOT offer a media server, music library or streaming-service proxies; it SHALL only render what a control point or Home Assistant sends it.

#### Scenario: Browsing the network
- **WHEN** a control app lists media servers on the network
- **THEN** the Pi is not listed as a media server

### Requirement: Home Assistant can play URLs
Home Assistant SHALL be able to play a URL on the stereo, including text-to-speech output and radio streams, through a player reachable only from the host.

#### Scenario: Announcement
- **WHEN** a Home Assistant automation plays a text-to-speech message on the Pi's player
- **THEN** the message is heard on the stereo

#### Scenario: Player not reachable from the LAN
- **WHEN** a device on the home network connects to the player's control port
- **THEN** the connection is refused

### Requirement: Home Assistant may interrupt UPnP playback
Home Assistant and the UPnP renderer SHALL share one player queue: a sound played by Home Assistant MAY replace the UPnP stream, and the UPnP stream SHALL NOT resume on its own afterwards.

#### Scenario: Announcement during UPnP playback
- **GIVEN** music sent over UPnP is playing
- **WHEN** Home Assistant plays an announcement
- **THEN** the announcement plays, and the music stays stopped until a control point starts it again
