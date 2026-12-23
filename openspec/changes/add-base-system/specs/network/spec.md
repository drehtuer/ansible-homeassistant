# Spec Delta

## Purpose

Keeps the host reachable: Wi-Fi on the 5 GHz band as the primary link, and an Ethernet rescue port that works with a direct cable and no network infrastructure.

## ADDED Requirements

### Requirement: Wi-Fi restricted to 5 GHz
The Wi-Fi connection created at first boot SHALL be restricted to the 5 GHz band, because Bluetooth audio shares the 2.4 GHz radio and USB3 traffic interferes with 2.4 GHz.

#### Scenario: Dual-band network
- **GIVEN** the configured network is broadcast on 2.4 GHz and 5 GHz
- **WHEN** the host connects
- **THEN** it associates on 5 GHz

#### Scenario: 5 GHz unavailable
- **GIVEN** the configured network is not reachable on 5 GHz
- **WHEN** the host tries to connect
- **THEN** Wi-Fi stays down and the host remains reachable through the rescue port

### Requirement: Wi-Fi power saving off
Wi-Fi power saving SHALL be disabled and SHALL stay disabled across reboots, because it causes dropped connections on the Pi's Wi-Fi chip.

#### Scenario: After reboot
- **WHEN** the host has rebooted
- **THEN** `iw dev wlan0 get power_save` reports `off`

### Requirement: Ethernet rescue port
The Ethernet interface SHALL be configured with IPv4 and IPv6 link-local addressing only: no DHCP client, no DHCP server, no gateway and no DNS. It SHALL come up whenever a cable is connected.

#### Scenario: Laptop connected directly
- **WHEN** a laptop with default network settings is connected to the Pi by cable
- **THEN** both get link-local addresses and the laptop reaches the Pi by `<hostname>.local`

#### Scenario: Port plugged into the home LAN
- **WHEN** the Ethernet port is connected to a switch on the home network
- **THEN** no other device on the LAN receives an address or route from the Pi

### Requirement: Rescue port is independent of Wi-Fi changes
The rescue port SHALL be configured before any task changes the Wi-Fi connection, and tasks that change the Wi-Fi connection SHALL NOT modify the rescue port's configuration.

#### Scenario: Broken Wi-Fi change
- **WHEN** a playbook run leaves the Wi-Fi link unusable
- **THEN** the operator can still log in through the rescue port and repair it

### Requirement: No routing between interfaces
The host SHALL NOT forward packets between the Ethernet and Wi-Fi interfaces.

#### Scenario: Laptop on the rescue port
- **WHEN** a laptop is connected to the rescue port
- **THEN** it cannot reach the home LAN or the internet through the Pi

### Requirement: SSH and mDNS on both links
SSH SHALL accept connections on the Wi-Fi and Ethernet interfaces, and the host name SHALL be announced over mDNS on both.

#### Scenario: Name resolution on Wi-Fi
- **WHEN** a device on the home LAN resolves `<hostname>.local`
- **THEN** it gets the Pi's Wi-Fi address and can open an SSH session

#### Scenario: Name lost to a conflict
- **GIVEN** avahi renamed the host to `<hostname>-2.local` and no other device holds `<hostname>.local`
- **WHEN** a few minutes have passed
- **THEN** the host is announced as `<hostname>.local` again
