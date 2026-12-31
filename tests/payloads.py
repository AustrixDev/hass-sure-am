"""Answers of the Sure API with invented data."""

from typing import Any

FAMILY_ID = "00000000-0000-4000-8000-000000000001"
API_KEY = "test-api-key"

VERSION: dict[str, Any] = {"version": "2026.12.9", "commit_sha": None}

# In self-hosted mode Sure has no rate limit per key and sends null.
USAGE: dict[str, Any] = {
    "api_key": {
        "name": "Home Assistant",
        "scopes": ["read"],
        "last_used_at": "2026-12-30T17:50:13.936-05:00",
        "created_at": "2026-12-30T17:50:09.365-05:00",
    },
    "rate_limit": {
        "tier": "noop",
        "limit": None,
        "current_count": 0,
        "remaining": None,
        "reset_in_seconds": 0,
        "reset_at": "2026-12-30T17:50:13.942-05:00",
    },
}

FAMILY: dict[str, Any] = {
    "id": FAMILY_ID,
    "name": "Example Household",
    "currency": "EUR",
    "locale": "de",
    "date_format": "%d.%m.%Y",
    "country": "DE",
    "timezone": "Europe/Berlin",
    "month_start_day": 1,
    "moniker": "Family",
    "default_account_sharing": "shared",
    "custom_enabled_currencies": False,
    "enabled_currencies": ["EUR", "USD"],
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
}


def money(amount: str) -> dict[str, str]:
    """Return a Money object."""
    return {"amount": amount, "currency": "EUR", "formatted": f"{amount} EUR"}


BALANCE_SHEET: dict[str, Any] = {
    "currency": "EUR",
    "net_worth": money("7500.1"),
    "assets": money("10000.35"),
    "liabilities": money("2500.25"),
}

CASH_FLOW: dict[str, Any] = {
    "month": "2026-12-01",
    "as_of": "2026-12-30",
    "time_zone": "Europe/Berlin",
    "currency": "EUR",
    "period": {"start_date": "2026-12-01", "end_date": "2026-12-30"},
    "income": "3000.0",
    "spending": "2000.5",
    "net_savings": "999.5",
    "savings_rate": "33.316666666666666666666666666667",
    "spending_comparison": {
        "previous_period": {"start_date": "2026-11-01", "end_date": "2026-11-30"},
        "current_total": "2000.5",
        "comparison_total": "1800.0",
        "comparison_end_date": "2026-11-30",
        "delta": "200.5",
        "current": [{"date": "2026-12-01", "amount": "2000.5"}],
        "previous": [{"date": "2026-11-01", "amount": "1800.0"}],
    },
}

PROVIDER_CONNECTIONS: dict[str, Any] = {
    "data": [
        {
            "id": "00000000-0000-4000-8000-0000000000c1",
            "provider": "enable_banking",
            "provider_type": "EnableBankingItem",
            "name": "Example Bank",
            "status": "requires_update",
            "requires_update": True,
            "credentials_configured": True,
            "scheduled_for_deletion": False,
            "pending_account_setup": False,
            "institution": {"name": "Example Bank", "domain": None, "url": None},
            "accounts": {"total_count": 1, "linked_count": 1, "unlinked_count": 0},
            "sync": {
                "syncing": False,
                "status_summary": "1 account synced",
                "last_synced_at": "2026-12-30T17:47:41.514-05:00",
                "latest": None,
            },
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }
    ]
}


def account(number: int, **changes: Any) -> dict[str, Any]:
    """Return an account."""
    return {
        "id": f"00000000-0000-4000-8000-{number:012d}",
        "name": f"Account {number}",
        "balance": "1.234,56 EUR",
        "balance_cents": 123456,
        "cash_balance": "1.234,56 EUR",
        "cash_balance_cents": 123456,
        "currency": "EUR",
        "classification": "asset",
        "account_type": "depository",
        "subtype": "checking",
        "status": "active",
        "exclude_from_reports": False,
        "institution_name": None,
        "institution_domain": None,
        "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z",
        **changes,
    }


def accounts_page(
    items: list[dict[str, Any]], page: int = 1, per_page: int = 100
) -> dict[str, Any]:
    """Return one page of accounts, as Sure cuts it."""
    start = (page - 1) * per_page
    return {
        "accounts": items[start : start + per_page],
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total_count": len(items),
            # Pagy counts one page for an empty list.
            "total_pages": max(1, -(-len(items) // per_page)),
        },
    }
