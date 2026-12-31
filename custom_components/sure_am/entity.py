"""Base entity for the Sure integration."""

from homeassistant.const import CONF_URL
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SureCoordinator


class SureEntity(CoordinatorEntity[SureCoordinator]):
    """An entity of a Sure household."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SureCoordinator, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            entry_type=DeviceEntryType.SERVICE,
            name=entry.title,
            manufacturer="Sure",
            sw_version=coordinator.version,
            configuration_url=entry.data[CONF_URL],
        )
