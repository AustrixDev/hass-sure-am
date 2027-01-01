"""Base entity for the Sure integration."""

from collections.abc import Callable, Mapping
from typing import override

from homeassistant.const import CONF_URL, EntityCategory
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import Account, ProviderConnection
from .const import DOMAIN
from .coordinator import SureCoordinator, SureData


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


class SureItemEntity[ItemT: Account | ProviderConnection](SureEntity):
    """An entity of an account or a connection, which can go missing in Sure."""

    def __init__(
        self,
        coordinator: SureCoordinator,
        key: str,
        item: ItemT,
        items_fn: Callable[[SureData], Mapping[str, ItemT]],
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, f"{key}_{item.id}")
        self._item = item
        self._items_fn = items_fn

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Keep the last known item if it is missing in the new data."""
        items = self._items_fn(self.coordinator.data)
        self._item = items.get(self._item.id, self._item)
        super()._handle_coordinator_update()

    @property
    @override
    def available(self) -> bool:
        """Return if Sure still lists the item."""
        return super().available and self._item.id in self._items_fn(
            self.coordinator.data
        )


class SureConnectionEntity(SureItemEntity[ProviderConnection]):
    """An entity of a connection to a bank or another provider."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: SureCoordinator, key: str, connection: ProviderConnection
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator, key, connection, lambda data: data.connections)
        self._attr_translation_key = key
        self._attr_translation_placeholders = {"connection": connection.name}


def add_item_entities[ItemT: Account | ProviderConnection](
    coordinator: SureCoordinator,
    async_add_entities: AddConfigEntryEntitiesCallback,
    items_fn: Callable[[SureData], Mapping[str, ItemT]],
    create: Callable[[SureCoordinator, ItemT], Entity],
) -> None:
    """Add an entity for each item, also for those that appear later."""
    known: set[str] = set()

    @callback
    def add_new() -> None:
        items = items_fn(coordinator.data)
        new = items.keys() - known
        known.update(new)
        async_add_entities(
            create(coordinator, item) for key, item in items.items() if key in new
        )

    add_new()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(add_new))
