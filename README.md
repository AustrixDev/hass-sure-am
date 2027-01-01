# Sure for Home Assistant

Home Assistant integration for self-hosted [Sure](https://github.com/we-promise/sure) instances.

This is an unofficial community project and not affiliated with Sure ([sure.am](https://sure.am)) or Home Assistant. If something doesn't work, please open an issue [here](https://github.com/AustrixDev/hass-sure-am/issues) and not in the Sure repository.

It's still work in progress. So far you get sensors for:

- Net worth, assets and liabilities
- Balance of each account
- Income, spending, savings and savings rate of the current month
- Bank connections: whether they have to be renewed, and when they were last synced

Budget, a calendar with due payments and a sync button are planned.

## Requirements

- Home Assistant 2026.10.4 or newer
- Sure 0.7.7 or newer
- A Sure API key, read permission is enough. You can create one under `/settings/api_keys`.

Home Assistant has to reach Sure directly. It won't work if there is a login page like Authelia or Cloudflare Access in front of it.

## Installation

Home Assistant 2026.11 and newer:

1. Open Settings > Marketplace and click "Add from link".
2. Paste `https://github.com/AustrixDev/hass-sure-am` and add it.
3. Open "Sure.am Custom Integration" in the list and install it.

Home Assistant 2026.10 with HACS:

1. Open HACS and choose "Custom repositories" in the menu at the top right.
2. Paste `https://github.com/AustrixDev/hass-sure-am`, select "Integration" as type and add it.
3. Download "Sure.am Custom Integration" and restart Home Assistant.

You can also copy `custom_components/sure_am` into the `custom_components` folder of your Home Assistant config by hand and restart.

## Setup

[![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sure_am)

Or add "Sure" under Settings > Devices & services. You need the URL of your instance (e.g. `http://192.168.1.10:3000`) and the API key. Only turn off the certificate check if you use a self-signed certificate.

You will only see accounts that the owner of the API key has access to. Each household can be added once.

If the API key gets revoked or expires, Home Assistant asks for a new one. If the address of Sure changes, choose "Reconfigure" in the menu of the integration.

Home Assistant saves the API key unencrypted in its config folder, so it also ends up in your backups. Better don't use a key with write permission.

## Sensors

The values are updated every 15 minutes. Accounts keep their own currency, everything else is in the currency of your household. Debts are positive numbers, just like in Sure. To tell them apart, account sensors have a `classification` attribute (`asset` or `liability`).

New accounts show up on their own. If Sure no longer lists an account, its sensor becomes unavailable but is not deleted, so you keep the history. You can delete it yourself after reloading the integration.

Each bank connection has a sensor that reports a problem as soon as you have to renew it in Sure, so you can use it in an automation. You will see all connections of the household, even if the owner of the API key can't see their accounts.

The monthly values always cover the calendar month. If you set a different start of the month in Sure, they won't match what you see there.

Home Assistant keeps the history of all sensors in its database, long-term statistics are never deleted. If you don't want that for your finances, exclude them in `configuration.yaml`, with the name of your household:

```yaml
recorder:
  exclude:
    entity_globs:
      - sensor.my_household_*
      - binary_sensor.my_household_*
```

## Problems

If you open an issue, please attach the diagnostics file, you can download it in the menu of the integration. It contains no account names, amounts, URL or API key, but it does list your account types, currencies and the providers of your bank connections.

## Uninstall

Delete the entry under Settings > Devices & services, uninstall "Sure.am Custom Integration" in the Marketplace or HACS and restart Home Assistant. Don't forget to revoke the API key in Sure.

## Development

```bash
uv venv --python 3.14
uv pip install --group dev \
  -c https://raw.githubusercontent.com/home-assistant/core/2026.10.4/homeassistant/package_constraints.txt
uv run --no-sync pytest
```

Without the constraints file `uv` picks Bluetooth packages that don't work with the test package.

Ruff takes care of linting and formatting. Set up the pre-commit hook once and it runs on every commit:

```bash
uv tool install pre-commit
pre-commit install
```

To check the test data against the Sure API as well, set `SURE_OPENAPI` to the path of `docs/api/openapi.yaml` from the Sure repository.

## License

[MIT](LICENSE)
