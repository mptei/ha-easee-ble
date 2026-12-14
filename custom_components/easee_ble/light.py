"""The charger's status LED strip, modelled as a dimmable light."""

from __future__ import annotations

from typing import Any

from easee_ble import LedMode
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_EFFECT,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoreEntity

from . import EaseeBleConfigEntry
from .coordinator import EaseeBleCoordinator
from .entity import EaseeBleEntity

PARALLEL_UPDATES = 0

_DEFAULT_BRIGHTNESS_PCT = 100

# Shown as-is. "Standard" is the white strip, not light.EFFECT_OFF ("off"):
# that value means "no effect" and would read as the light being off.
EFFECT_STANDARD = "Standard"
EFFECT_SMART_CHARGING = "Smart charging"
_EFFECTS = frozenset({EFFECT_STANDARD, EFFECT_SMART_CHARGING})

# While a car is connected these LED modes are the effect. Anything else,
# idle with no car included, says nothing about it.
_SMART_CHARGING_ON = frozenset(
    {LedMode.SMART_MODE_NOT_CHARGING, LedMode.SMART_MODE_CHARGING}
)
_SMART_CHARGING_OFF = frozenset(
    {LedMode.NORMAL_MODE_NOT_CHARGING, LedMode.NORMAL_MODE_CHARGING}
)


def _effect_from_led_mode(value: Any) -> str | None:
    """The effect this LED mode encodes, or None when it does not.

    LedMode.OFF is 0, and the library reports that when the charger omits the
    field. Idle with no car is 18. Neither one is the effect.
    """
    try:
        mode = LedMode(int(value))
    except (TypeError, ValueError):
        return None
    if mode in _SMART_CHARGING_ON:
        return EFFECT_SMART_CHARGING
    if mode in _SMART_CHARGING_OFF:
        return EFFECT_STANDARD
    return None


class EaseeLedExtraStoredData(ExtraStoredData):
    """The last LED effect.

    The light component does not put the effect in the state while the strip
    is off, so the value is stored beside the state.
    """

    def __init__(self, effect: str | None) -> None:
        """Remember one effect name, or None when nothing is known yet."""
        self.effect = effect

    def as_dict(self) -> dict[str, Any]:
        """Serialize the effect."""
        return {"effect": self.effect}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EaseeLedExtraStoredData | None:
        """Restore an effect name this light still offers."""
        if "effect" not in data:
            return None
        effect = data.get("effect")
        if effect is not None and effect not in _EFFECTS:
            return None
        return cls(effect)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EaseeBleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the LED light."""
    async_add_entities([EaseeLedLight(entry.runtime_data)])


class EaseeLedLight(EaseeBleEntity, LightEntity, RestoreEntity):
    """Easee's ledStripBrightness, plus the smart-charging colour of the strip.

    Brightness is the on/off control: 0% is off. The effect is only the colour,
    blue for smart charging and white for standard. The charger reports that
    colour through ledMode while a car is connected, and not otherwise.
    """

    _attr_translation_key = "led"
    _attr_color_mode = ColorMode.BRIGHTNESS
    _attr_supported_color_modes = {ColorMode.BRIGHTNESS}
    _attr_supported_features = LightEntityFeature.EFFECT
    _attr_effect_list = [EFFECT_STANDARD, EFFECT_SMART_CHARGING]

    def __init__(self, coordinator: EaseeBleCoordinator) -> None:
        """Initialise the light."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.address}_led_brightness"
        self._last_brightness_pct = _DEFAULT_BRIGHTNESS_PCT
        self._effect: str | None = None

    @property
    def _brightness_pct(self) -> int | None:
        value = (self.coordinator.data or {}).get("ledStripBrightness")
        return None if value is None else int(value)

    @property
    def is_on(self) -> bool | None:
        """Whether the LED strip is lit at all."""
        pct = self._brightness_pct
        return None if pct is None else pct > 0

    @property
    def brightness(self) -> int | None:
        """Brightness on Home Assistant's 0-255 scale."""
        pct = self._brightness_pct
        return None if pct is None else round(pct * 255 / 100)

    @property
    def effect(self) -> str | None:
        """Smart charging (blue) or standard (white), once something has said."""
        return self._effect

    @property
    def extra_restore_state_data(self) -> EaseeLedExtraStoredData:
        """The effect, kept even while the strip is off."""
        return EaseeLedExtraStoredData(self._effect)

    def _remember_brightness(self) -> None:
        """Keep the last non-zero level, so turning back on can restore it."""
        if pct := self._brightness_pct:
            self._last_brightness_pct = pct

    def _remember_effect_from_led_mode(self) -> None:
        """Store the effect when this poll's LED mode actually encodes it."""
        derived = _effect_from_led_mode((self.coordinator.data or {}).get("ledMode"))
        if derived is not None:
            self._effect = derived

    def _restore_saved_effect(self, extra: ExtraStoredData | None) -> None:
        """Take a saved effect, ignoring a name this light no longer offers."""
        if isinstance(extra, EaseeLedExtraStoredData):
            data: dict[str, Any] | None = extra.as_dict()
        elif extra is not None:
            data = extra.as_dict()
        else:
            data = None
        restored = None if data is None else EaseeLedExtraStoredData.from_dict(data)
        if restored is not None:
            self._effect = restored.effect

    async def async_added_to_hass(self) -> None:
        """Restore the last effect, then let a live LED mode replace it."""
        self._remember_brightness()
        await super().async_added_to_hass()
        self._restore_saved_effect(await self.async_get_last_extra_data())
        self._remember_effect_from_led_mode()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Keep brightness and, when the LED mode shows it, the effect."""
        self._remember_brightness()
        self._remember_effect_from_led_mode()
        super()._handle_coordinator_update()

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the strip on, or set an effect, without a needless brightness write.

        The brightness is stored on the charger, so it is written only when the
        percent would change. An effect on its own does not write it. A plain
        turn_on while the strip is off still restores the last level.
        """
        if ATTR_EFFECT in kwargs:
            await self._async_set_effect(kwargs[ATTR_EFFECT])

        if ATTR_BRIGHTNESS in kwargs:
            percent = max(1, round(kwargs[ATTR_BRIGHTNESS] * 100 / 255))
            await self._async_set_brightness(percent)
            return

        if ATTR_EFFECT in kwargs or self.is_on:
            return

        await self._async_set_brightness(self._last_brightness_pct)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the LED strip off."""
        await self._async_set_brightness(0)

    async def _async_set_brightness(self, percent: int) -> None:
        """Write the brightness when the charger is not already at it."""
        if self._brightness_pct == percent:
            return
        await self.coordinator.async_set_led_brightness(percent)

    async def _async_set_effect(self, effect: str) -> None:
        """Send command 11 and show that effect once the charger accepts it."""
        if effect not in _EFFECTS:
            raise HomeAssistantError(f"Unknown LED effect: {effect}")
        await self.coordinator.async_set_smart_charging(effect == EFFECT_SMART_CHARGING)
        # The refresh inside the command may have stored a definitive LED mode.
        # Show the accepted effect on top of that: with no car connected the
        # LED never confirms it, and a later definitive mode replaces this.
        self._effect = effect
        self.async_write_ha_state()
