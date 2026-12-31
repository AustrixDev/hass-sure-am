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
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DEFAULT_MINOR_UNITS, MINOR_UNITS, Account
from .coordinator import SureConfigEntry, SureCoordinator, SureData
from .entity import SureEntity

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

    known: set[str] = set()

    @callback
    def add_new_accounts() -> None:
        new = [a for a in coordinator.data.accounts.values() if a.id not in known]
        known.update(account.id for account in new)
        async_add_entities(SureAccountSensor(coordinator, account) for account in new)

    add_new_accounts()
    entry.async_on_unload(coordinator.async_add_listener(add_new_accounts))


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


class SureAccountSensor(SureEntity, SensorEntity):
    """The balance of an account in its own currency."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(self, coordinator: SureCoordinator, account: Account) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, f"account_{account.id}")
        self._account = account
        self._attr_name = account.name
        self._attr_suggested_display_precision = _decimals(account.currency)

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Keep the last known account if it is missing in the new data."""
        accounts = self.coordinator.data.accounts
        self._account = accounts.get(self._account.id, self._account)
        super()._handle_coordinator_update()

    @property
    @override
    def available(self) -> bool:
        """Return if Sure still lists the account."""
        return super().available and self._account.id in self.coordinator.data.accounts

    @property
    @override
    def native_value(self) -> Decimal:
        """Return the balance."""
        return self._account.balance

    @property
    @override
    def native_unit_of_measurement(self) -> str:
        """Return the currency."""
        return self._account.currency

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return what kind of account it is, as debts are positive as well."""
        return {
            "classification": self._account.classification,
            "account_type": self._account.account_type,
            "institution": self._account.institution_name,
        }


def _decimals(currency: str) -> int:
    """Return the decimal places of a currency."""
    return len(str(MINOR_UNITS.get(currency, DEFAULT_MINOR_UNITS))) - 1
