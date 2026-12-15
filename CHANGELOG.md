# Changelog

Notable changes per release. Versions follow [SemVer](https://semver.org).

## 1.2.0-smartsw1

Test build on top of 1.2.0. Requires easee-ble 1.0.1.dev1 from `mptei/easee-ble` branch `cursor/smart-charging-command`.

### Added

- **Smart charging** switch. Blue LED strip when on, white when off. Only the strip colour; it does not start or stop charging, and it works without the Easee cloud. While a car is connected the LED mode shows the setting; otherwise the last value is kept.

### Changed

- The LED brightness is written only when the new value differs from the one the charger already has.

## 1.2.0 - 2026-12-12

Requires easee-ble 1.0.0.

### Added

- An action to send a raw command to the charger, with its arguments.

## 1.1.2 - 2026-12-07

Requires easee-ble 1.0.0.

### Changed

- The Marketplace page now shows the install step's heading, so the steps run 1 to 3.

## 1.1.1 - 2026-12-07

Requires easee-ble 1.0.0.

### Changed

- Easee's new app icon.
- Listed under **Energy → EV charging** with **Bluetooth** connectivity in the Home Assistant Marketplace.

## 1.1.0 - 2026-11-29

Requires easee-ble 1.0.0.

### Added

- An action to set the dynamic circuit current for each phase separately.
- Dynamic circuit current L1/L2/L3 readings, disabled by default.

## 1.0.0 - 2026-09-12

Requires easee-ble 1.0.0.

### Added

- Brand icon and logo

## 0.2.0 - 2026-09-12

Requires easee-ble 0.2.0.

### Added

- **Dynamic circuit current**, **Idle current**, **Require authorisation** and **Fallback circuit current** controls.
- **Reboot** and **Identify** buttons.
- Actions to list, add and remove the charger's offline RFID keys.
- Line-to-line voltage, last-hour energy, lifetime hours, LED mode and OCPP readings, disabled by default.

### Fixed

- **Circuit max current** now shows the circuit limit instead of the offline fallback current.

### Removed

- The `confirmed` attribute on **Charging blocked by**.

## 0.1.1 - 2026-09-09

### Fixed

- The connection is no longer retired once an hour. Dropping a working link
  handed the charger's only connection slot away, and getting it back took
  minutes of failed connects when something else claimed it first.
- A reconnect now waits for the previous teardown to finish. Connecting into
  that window failed with GATT error 133 after 20 seconds per attempt.
- A poll that goes unanswered on a link the proxy still reports as up is now
  cut short after 30 seconds instead of running into the 4-minute backstop.

### Changed

- Requires easee-ble 0.1.1. A poll interrupted by a link drop now fails
  immediately instead of waiting out the reply timeout and blaming the CCCD
  subscription, which pointed at the wrong cause.
