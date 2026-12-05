"""TOML configuration. Paths are resolved relative to the config file."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from ledger_reports.devtools import InventoryError, Service, load_inventory
from ledger_reports.money import D
from ledger_reports.subscriptions import SubscriptionSettings, SubscriptionsError, load_settings


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Limits:
    year: int
    k401_employee: Decimal
    k401_combined: Decimal
    ira: Decimal
    hsa: Decimal


@dataclass(frozen=True)
class LoanSpec:
    name: str
    liability_account: str
    interest_account: str
    annual_rate: Decimal
    maturity: date


# Account-name segments the reconciliation report treats as open payables
# or receivables. Matching is case-insensitive and uses a whole segment
# (the text between colons), so "Accounts Payable" matches and "Payroll" does not.
DEFAULT_PAYABLE_ACCOUNTS: tuple[str, ...] = ("Payable", "Payables", "Accounts Payable")
DEFAULT_RECEIVABLE_ACCOUNTS: tuple[str, ...] = ("Receivable", "Receivables", "Accounts Receivable")


@dataclass
class Config:
    path: Path
    journal: Path
    price_db: Path
    output_dir: Path
    withdrawal_rate: Decimal
    stale_price_days: int = 45
    publish_repo: Path | None = None
    dev_tools_inventory: Path | None = None
    dev_tools_services: tuple[Service, ...] = ()
    subscriptions_config: Path | None = None
    subscriptions: SubscriptionSettings = field(default_factory=SubscriptionSettings)
    limits: dict[int, Limits] = field(default_factory=dict)
    loans: list[LoanSpec] = field(default_factory=list)
    payable_accounts: tuple[str, ...] = DEFAULT_PAYABLE_ACCOUNTS
    receivable_accounts: tuple[str, ...] = DEFAULT_RECEIVABLE_ACCOUNTS

    def limits_for(self, year: int) -> Limits | None:
        return self.limits.get(year)


def find_config(explicit: Path | None) -> Path:
    if explicit is not None:
        path = explicit.expanduser()
        if not path.is_file():
            raise ConfigError(f"Config file not found: {path}")
        return path
    local = Path.cwd() / "config.toml"
    if local.is_file():
        return local
    example = Path.cwd() / "config.example.toml"
    if example.is_file():
        return example
    raise ConfigError(
        "No config.toml in the current directory. Copy config.example.toml to "
        "config.toml and point it at your journal."
    )


def load_config(path: Path) -> Config:
    path = path.expanduser().resolve()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    base = path.parent

    def resolve(key: str) -> Path:
        raw = data.get(key)
        if not isinstance(raw, str) or not raw.strip():
            raise ConfigError(f"{path}: {key} must be a path.")
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = base / candidate
        return candidate.resolve()

    journal = resolve("journal")
    price_db = resolve("price_db")
    output_dir = resolve("output_dir")
    if not journal.is_file():
        raise ConfigError(f"Journal not found: {journal}")
    if not price_db.is_file():
        raise ConfigError(f"Price database not found: {price_db}")
    if "withdrawal_rate" not in data:
        raise ConfigError(f"{path}: withdrawal_rate is required (for example 0.0385).")
    rate = D(data["withdrawal_rate"])
    if rate <= 0 or rate >= 1:
        raise ConfigError(f"{path}: withdrawal_rate must be a fraction between 0 and 1.")
    stale = int(data.get("stale_price_days", 45))

    publish_repo: Path | None = None
    if "publish_repo" in data:
        publish_repo = resolve("publish_repo")
        if not (publish_repo / ".git").exists():
            raise ConfigError(f"{path}: publish_repo is not a git checkout: {publish_repo}")
        if publish_repo != output_dir and publish_repo not in output_dir.parents:
            raise ConfigError(f"{path}: output_dir must be inside publish_repo ({publish_repo}).")

    dev_tools_inventory: Path | None = None
    dev_tools_services: tuple[Service, ...] = ()
    if "dev_tools_inventory" in data:
        dev_tools_inventory = resolve("dev_tools_inventory")
        if not dev_tools_inventory.is_file():
            raise ConfigError(f"Dev tools inventory not found: {dev_tools_inventory}")
        try:
            dev_tools_services = load_inventory(dev_tools_inventory)
        except InventoryError as exc:
            raise ConfigError(str(exc)) from exc

    subscriptions_config: Path | None = None
    subscription_settings = SubscriptionSettings()
    if "subscriptions_config" in data:
        subscriptions_config = resolve("subscriptions_config")
        if not subscriptions_config.is_file():
            raise ConfigError(f"Subscriptions config not found: {subscriptions_config}")
        try:
            subscription_settings = load_settings(subscriptions_config)
        except SubscriptionsError as exc:
            raise ConfigError(str(exc)) from exc

    limits: dict[int, Limits] = {}
    for year_text, row in (data.get("limits") or {}).items():
        year = int(year_text)
        try:
            limits[year] = Limits(
                year=year,
                k401_employee=D(row["k401_employee"]),
                k401_combined=D(row["k401_combined"]),
                ira=D(row["ira"]),
                hsa=D(row["hsa"]),
            )
        except KeyError as exc:
            raise ConfigError(f"{path}: limits.{year} is missing {exc.args[0]}.") from exc

    loans: list[LoanSpec] = []
    for index, row in enumerate(data.get("loans") or []):
        try:
            loans.append(
                LoanSpec(
                    name=str(row["name"]),
                    liability_account=str(row["liability_account"]),
                    interest_account=str(row["interest_account"]),
                    annual_rate=D(row["annual_rate"]),
                    maturity=date.fromisoformat(str(row["maturity"])),
                )
            )
        except KeyError as exc:
            raise ConfigError(f"{path}: loans[{index}] is missing {exc.args[0]}.") from exc

    reconciliation = data.get("reconciliation") or {}
    if reconciliation and not isinstance(reconciliation, dict):
        raise ConfigError(f"{path}: reconciliation must be a table.")
    payable_accounts = _account_name_list(
        reconciliation, "payable_accounts", DEFAULT_PAYABLE_ACCOUNTS, path
    )
    receivable_accounts = _account_name_list(
        reconciliation, "receivable_accounts", DEFAULT_RECEIVABLE_ACCOUNTS, path
    )

    return Config(
        path=path,
        journal=journal,
        price_db=price_db,
        output_dir=output_dir,
        withdrawal_rate=rate,
        stale_price_days=stale,
        publish_repo=publish_repo,
        dev_tools_inventory=dev_tools_inventory,
        dev_tools_services=dev_tools_services,
        subscriptions_config=subscriptions_config,
        subscriptions=subscription_settings,
        limits=limits,
        loans=loans,
        payable_accounts=payable_accounts,
        receivable_accounts=receivable_accounts,
    )


def _account_name_list(table: dict, key: str, default: tuple[str, ...], path: Path) -> tuple[str, ...]:
    if key not in table:
        return default
    raw = table[key]
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise ConfigError(f"{path}: reconciliation.{key} must be a list of account-name segments.")
    return tuple(item.strip() for item in raw)
