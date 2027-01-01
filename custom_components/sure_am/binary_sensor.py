"""Binary sensors for the Sure integration."""

from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import ProviderConnection
from .coordinator import SureConfigEntry, SureCoordinator
from .entity import SureConnectionEntity, add_item_entities

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SureConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    add_item_entities(
        entry.runtime_data,
        async_add_entities,
        lambda data: data.connections,
        SureConnectionProblem,
    )


class SureConnectionProblem(SureConnectionEntity, BinarySensorEntity):
    """On if the connection has to be renewed in Sure."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self, coordinator: SureCoordinator, connection: ProviderConnection
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, "connection", connection)

    @property
    @override
    def is_on(self) -> bool:
        """Return if the user has to act."""
        return self._item.requires_update
