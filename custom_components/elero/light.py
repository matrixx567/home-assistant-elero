"""Support for Elero light components."""

__version__ = "3.2.1"

import logging

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.components.light import (
    ColorMode,
    ATTR_EFFECT,
    LightEntity,
    LightEntityFeature,
    EFFECT_OFF,
)
from homeassistant.components.light import PLATFORM_SCHEMA
from homeassistant.const import (
    CONF_LIGHTS,
    CONF_DEVICE_CLASS,
    CONF_NAME,
    STATE_ON,
    STATE_OFF,
    STATE_UNKNOWN,
)

import custom_components.elero as elero
from custom_components.elero import (
    CONF_TRANSMITTER_SERIAL_NUMBER,
    INFO_NO_INFORMATION,
    INFO_SWITCHING_DEVICE_SWITCHED_OFF,
    INFO_SWITCHING_DEVICE_SWITCHED_ON,
    INFO_TILT_VENTILATION_POS_STOP,
    INFO_INTERMEDIATE_POSITION_STOP,
    INFO_TIMEOUT,
)

# Python libraries/modules that you would normally install for your component.
REQUIREMENTS = []

# Other HASS components that should be setup before the platform is loaded.
DEPENDENCIES = ["elero"]

_LOGGER = logging.getLogger(__name__)

ATTR_ELERO_STATE = "elero_state"

CONF_CHANNEL = "channel"
CONF_SUPPORT_BRIGHTNESS = "support_brightness"

# Elero states.
STATE_STOPPED = "stopped"
STATE_UNDEFINED = "undefined"


# It is needed because of the transmitter has a channel handling bug.
CHANNEL_NUMBERS_SCHEMA = vol.All(vol.Coerce(int), vol.Range(min=1, max=15))

# Validation of the user's configuration.
LIGHT_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CHANNEL): CHANNEL_NUMBERS_SCHEMA,
        vol.Required(CONF_NAME): str,
        vol.Required(CONF_SUPPORT_BRIGHTNESS): bool,
        vol.Required(CONF_TRANSMITTER_SERIAL_NUMBER): str,
    }
)

# Validation of the user's configuration.
PLATFORM_SCHEMA = PLATFORM_SCHEMA.extend(
    {
        vol.Required(CONF_LIGHTS): vol.Schema({cv.slug: LIGHT_SCHEMA}),
    }
)


def setup_platform(hass, config, add_devices, discovery_info=None):
    """Set up the Elero light platform."""
    lights = []
    lights_conf = config.get(CONF_LIGHTS, {})
    for _, light_conf in lights_conf.items():
        transmitter = elero.ELERO_TRANSMITTERS.get_transmitter(
            light_conf.get(CONF_TRANSMITTER_SERIAL_NUMBER)
        )
        if not transmitter:
            t = light_conf.get(CONF_TRANSMITTER_SERIAL_NUMBER)
            ch = light_conf.get(CONF_CHANNEL)
            n = light_conf.get(CONF_NAME)
            _LOGGER.error(
                f"The transmitter '{t}' of the '{ch}' - '{n}' channel is "
                "non-existent transmitter!"
            )
            continue

        lights.append(
            EleroLight(
                hass,
                transmitter,
                light_conf.get(CONF_NAME),
                light_conf.get(CONF_CHANNEL),
                light_conf.get(CONF_DEVICE_CLASS),
                light_conf.get(CONF_SUPPORT_BRIGHTNESS),
            )
        )

    add_devices(lights, True)


class EleroLight(LightEntity):
    """Representation of a Elero cover device."""

    def __init__(
        self, hass, transmitter, name, channel, device_class, support_brightness
    ):
        """Init of a Elero cover."""
        self.hass = hass
        self._transmitter = transmitter
        self._name = name
        self._channel = channel

        # self.color_mode = ColorMode.ONOFF
        self.supported_color_modes = ColorMode.ONOFF
        self.color_mode = ColorMode.ONOFF

        self._support_brightness = support_brightness
        if support_brightness:
            self.effect = EFFECT_OFF
            self.effect_list = [
                "dim_up",
                "dim_down",
                "min_user_brightness",
                "max_user_brightness",
            ]

            self.supported_features = LightEntityFeature.EFFECT
        else:
            self.effect = None
            self.effect_list = None

        self._available = self._transmitter.set_channel(
            self._channel, self.response_handler
        )

        self._is_on = None
        self._state = None
        self._elero_state = None
        self._response = {}

    @property
    def unique_id(self):
        """Gets the unique ID of the cover."""
        ser_num = self._transmitter.get_serial_number()
        ch = self._channel
        return f"{ser_num}_{ch}"

    @property
    def name(self):
        """Return the name of the cover."""
        return self._name

    @property
    def should_poll(self):
        """Return True if entity has to be polled for state.

        Because of you can use other remote control (like MultiTel2)
        next to the HA in your system and the status of the Elero devices
        may change therefore it is necessary to monitor their statuses.
        """
        return True

    @property
    def available(self):
        """Return True if entity is available."""
        return self._available

    @property
    def is_on(self):
        """Return True if entity is switched on."""
        return self._is_on

    @property
    def state(self):
        """Return the state of the cover."""
        return self._state

    @property
    def extra_state_attributes(self):
        """Return device specific state attributes."""
        data = {}

        elero_state = self._elero_state
        if elero_state is not None:
            data[ATTR_ELERO_STATE] = self._elero_state

        return data

    def update(self):
        """Get the device sate and update its attributes and state."""
        self._transmitter.info(self._channel)

    def turn_on(self, **kwargs):
        """Switch on the light."""

        effect = EFFECT_OFF

        if self._support_brightness and ATTR_EFFECT in kwargs:
            effect = kwargs[ATTR_EFFECT]

        # only if brightness is supported
        if effect == "dim_up":
            self._transmitter.up(self._channel)
        elif effect == "dim_down":
            self._transmitter.down(self._channel)
        elif effect == "min_user_brightness":
            self._transmitter.ventilation_tilting(self._channel)
        elif effect == "max_user_brightness":
            self._transmitter.intermediate(self._channel)
        else:
            self._transmitter.up(self._channel)
        self._is_on = True
        self._state = STATE_ON

    def turn_off(self, **kwargs):
        """Switch off the light."""
        self._transmitter.stop(self._channel)
        self._is_on = False
        self._state = STATE_OFF

    def response_handler(self, response):
        """Handle callback to the response from the Transmitter."""
        self._response = response
        self.set_states()

    def set_states(self):
        """Set the state of the light."""
        self._elero_state = self._response["status"]
        if self._response["status"] == INFO_NO_INFORMATION:
            self._is_on = None
            self._state = STATE_UNKNOWN
        elif self._response["status"] == INFO_TIMEOUT:
            self._is_on = None
            self._state = STATE_UNKNOWN
            t = self._transmitter.get_serial_number()
            r = self._response["status"]
            _LOGGER.error(
                f"Transmitter: '{t}' ch: '{self._channel}'  error response: '{r}'."
            )
        elif (
            self._response["status"] == INFO_SWITCHING_DEVICE_SWITCHED_ON
            or self._response["status"] == INFO_INTERMEDIATE_POSITION_STOP
        ):
            self._is_on = True
            self._state = STATE_ON
        elif self._response["status"] == INFO_SWITCHING_DEVICE_SWITCHED_OFF:
            self._is_on = False
            self._state = STATE_OFF
        else:
            self._is_on = None
            self._state = STATE_UNKNOWN
            t = self._transmitter.get_serial_number()
            r = self._response["status"]
            _LOGGER.error(
                f"Transmitter: '{t}' ch: '{self._channel}' unhandled response: '{r}'."
            )
