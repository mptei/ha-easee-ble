"""Switches: the charger's on/off setting and the settings that behave like one."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from easee_ble import LedMode
from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import EaseeBleConfigEntry
from .coordinator import EaseeBleCoordinator
from .entity import EaseeBleEntity

PARALLEL_UPDATES = 0

# While a car is connected these LED modes are the smart-charging setting.
# Anything else, idle with no car included, says nothing about it.
_SMART_CHARGING_ON = frozenset(
    {LedMode.SMART_MODE_NOT_CHARGING, LedMode.SMART_MODE_CHARGING}
)
_SMART_CHARGING_OFF = frozenset(
    {LedMode.NORMAL_MODE_NOT_CHARGING, LedMode.NORMAL_MODE_CHARGING}
)


@dataclass(frozen=True, kw_only=True)
class EaseeSwitchEntityDescription(SwitchEntityDescription):
    """Describes an Easee switch entity."""

    field: str
    setter: Callable[[EaseeBleCoordinator, bool], Awaitable[None]]


SWITCHES: tuple[EaseeSwitchEntityDescription, ...] = (
    EaseeSwitchEntityDescription(
        key="charger_enabled",
        field="isEnabled",
        translation_key="charger_enabled",
        setter=lambda c, v: c.async_set_charger_enabled(v),
    ),
    EaseeSwitchEntityDescription(
        key="cable_locked",
        field="cableLocked",
        translation_key="cable_locked",
        entity_category=EntityCategory.CONFIG,
        setter=lambda c, v: c.async_set_cable_locked(v),
    ),
    # Trickle current to a parked car, so it can keep its own systems alive.
    EaseeSwitchEntityDescription(
        key="idle_current",
        field="enableIdleCurrent",
        translation_key="idle_current",
        entity_category=EntityCategory.CONFIG,
        setter=lambda c, v: c.async_set_idle_current(v),
    ),
    # The app calls this private access: no charging until a key is presented.
    EaseeSwitchEntityDescription(
        key="authorization_required",
        field="authorizationRequired",
        translation_key="authorization_required",
        entity_category=EntityCategory.CONFIG,
        setter=lambda c, v: c.async_set_local_authorization(v),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EaseeBleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""
    coordinator = entry.runtime_data
    async_add_entities(EaseeSwitch(coordinator, desc) for desc in SWITCHES)
    async_add_entities([EaseeSmartChargingSwitch(coordinator)])


def _smart_charging_from_led_mode(value: Any) -> bool | None:
    """On, off, or None when this LED mode does not encode the setting.

    LedMode.OFF is 0, and the library reports that when the charger omits the
    field. Idle with no car is 18. Neither one is the setting.
    """
    try:
        mode = LedMode(int(value))
    except (TypeError, ValueError):
        return None
    if mode in _SMART_CHARGING_ON:
        return True
    if mode in _SMART_CHARGING_OFF:
        return False
    return None


class EaseeSwitch(EaseeBleEntity, SwitchEntity):
    """A setting on the charger that is on or off."""

    entity_description: EaseeSwitchEntityDescription

    def __init__(
        self,
        coordinator: EaseeBleCoordinator,
        description: EaseeSwitchEntityDescription,
    ) -> None:
        """Initialise the switch."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.address}_{description.key}"

    @property
    def is_on(self) -> bool | None:
        """The setting as last read from the charger."""
        value = (self.coordinator.data or {}).get(self.entity_description.field)
        return None if value is None else bool(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the setting on."""
        await self.entity_description.setter(self.coordinator, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the setting off."""
        await self.entity_description.setter(self.coordinator, False)


class EaseeSmartChargingSwitch(EaseeBleEntity, SwitchEntity, RestoreEntity):
    """Smart charging: the blue LED strip, for when charging is run from outside.

    The charger has no field for the setting. While a car is connected,
    ledMode shows it (smart modes on, normal modes off). Any other mode says
    nothing, so the last value that did is kept, including across a restart.
    An accepted command is shown immediately, and the next definitive LED mode
    replaces it. It only changes the strip colour.
    """

    _attr_translation_key = "smart_charging"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: EaseeBleCoordinator) -> None:
        """Initialise the switch."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_smart_charging"

    def _remember_led_mode(self) -> None:
        """Store the setting when this poll's LED mode actually encodes it."""
        derived = _smart_charging_from_led_mode(
            (self.coordinator.data or {}).get("ledMode")
        )
        if derived is not None:
            self._attr_is_on = derived

    async def async_added_to_hass(self) -> None:
        """Restore the last known value, then let a live LED mode replace it."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None and last.state in (
            STATE_ON,
            STATE_OFF,
        ):
            self._attr_is_on = last.state == STATE_ON
        self._remember_led_mode()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Keep the remembered value when this poll shows the setting."""
        self._remember_led_mode()
        super()._handle_coordinator_update()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch smart charging on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch smart charging off."""
        await self._async_set(False)

    async def _async_set(self, enabled: bool) -> None:
        """Send the command and show that value once the charger accepts it."""
        await self.coordinator.async_set_smart_charging(enabled)
        # The refresh inside the command may have stored a definitive LED mode.
        # Show the accepted value on top of that: with no car connected the LED
        # never confirms it, and a later definitive mode replaces this.
        self._attr_is_on = enabled
        self.async_write_ha_state()
