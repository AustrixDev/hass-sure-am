"""Sensors for the Sure integration."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DEFAULT_MINOR_UNITS, MINOR_UNITS, Account, ProviderConnection
from .coordinator import SureConfigEntry, SureCoordinator, SureData
from .entity import (
    SureConnectionEntity,
    SureEntity,
    SureItemEntity,
    add_item_entities,
)

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SureSensorDescription(SensorEntityDescription):
    """Describes a sensor of the household."""

    value_fn: Callable[[SureData], Decimal | None]


@dataclass(frozen=True, kw_only=True)
class SureMoneyDescription(SureSensorDescription):
    """Describes an amount in the currency of the household."""

    device_class: SensorDeviceClass = SensorDeviceClass.MONETARY
    state_class: SensorStateClass = SensorStateClass.TOTAL
    monthly: bool = False


SENSORS: tuple[SureSensorDescription, ...] = (
    SureMoneyDescription(
        key="net_worth",
        translation_key="net_worth",
        value_fn=lambda data: data.balance_sheet.net_worth,
    ),
    SureMoneyDescription(
        key="assets",
        translation_key="assets",
        value_fn=lambda data: data.balance_sheet.assets,
    ),
    SureMoneyDescription(
        key="liabilities",
        translation_key="liabilities",
        value_fn=lambda data: data.balance_sheet.liabilities,
    ),
    SureMoneyDescription(
        key="monthly_income",
        translation_key="monthly_income",
        monthly=True,
        value_fn=lambda data: data.cash_flow.income,
    ),
    SureMoneyDescription(
        key="monthly_spending",
        translation_key="monthly_spending",
        monthly=True,
        value_fn=lambda data: data.cash_flow.spending,
    ),
    SureMoneyDescription(
        key="monthly_savings",
        translation_key="monthly_savings",
        monthly=True,
        value_fn=lambda data: data.cash_flow.net_savings,
    ),
    SureSensorDescription(
        key="savings_rate",
        translation_key="savings_rate",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        value_fn=lambda data: data.cash_flow.savings_rate,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SureConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        SureMoneySensor(coordinator, description)
        if isinstance(description, SureMoneyDescription)
        else SureSensor(coordinator, description)
        for description in SENSORS
    )

    add_item_entities(
        coordinator, async_add_entities, lambda data: data.accounts, SureAccountSensor
    )
    add_item_entities(
        coordinator,
        async_add_entities,
        lambda data: data.connections,
        SureLastSyncSensor,
    )


class SureSensor[DescriptionT: SureSensorDescription](SureEntity, SensorEntity):
    """A value of the household."""

    entity_description: DescriptionT

    def __init__(self, coordinator: SureCoordinator, description: DescriptionT) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def native_value(self) -> Decimal | None:
        """Return the value."""
        return self.entity_description.value_fn(self.coordinator.data)


class SureMoneySensor(SureSensor[SureMoneyDescription]):
    """An amount in the currency of the household."""

    def __init__(
        self, coordinator: SureCoordinator, description: SureMoneyDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description)
        self._attr_suggested_display_precision = _decimals(
            coordinator.data.balance_sheet.currency
        )

    @property
    @override
    def native_unit_of_measurement(self) -> str:
        """Return the currency."""
        return self.coordinator.data.balance_sheet.currency

    @property
    @override
    def last_reset(self) -> datetime | None:
        """Return the start of the month for monthly values."""
        if self.entity_description.monthly:
            return self.coordinator.data.month_start
        return None


class SureAccountSensor(SureItemEntity[Account], SensorEntity):
    """The balance of an account in its own currency."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: SureCoordinator, account: Account) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "account", account, lambda data: data.accounts)
        self._attr_name = account.name
        self._attr_suggested_display_precision = _decimals(account.currency)

    @property
    @override
    def native_value(self) -> Decimal:
        """Return the balance."""
        return self._item.balance

    @property
    @override
    def native_unit_of_measurement(self) -> str:
        """Return the currency."""
        return self._item.currency

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what kind of account it is, as debts are positive as well."""
        return {
            "classification": self._item.classification,
            "account_type": self._item.account_type,
            "institution": self._item.institution_name,
        }


class SureLastSyncSensor(SureConnectionEntity, SensorEntity):
    """The time of the last successful sync of a connection."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(
        self, coordinator: SureCoordinator, connection: ProviderConnection
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, "last_sync", connection)

    @property
    @override
    def native_value(self) -> datetime | None:
        """Return the time, or nothing before the first sync."""
        return self._item.last_synced_at


def _decimals(currency: str) -> int:
    """Return the decimal places of a currency."""
    return len(str(MINOR_UNITS.get(currency, DEFAULT_MINOR_UNITS))) - 1
