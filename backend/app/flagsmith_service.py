from dataclasses import dataclass, field
from os import getenv
from typing import Literal
from urllib.parse import quote

import requests
from flagsmith import Flagsmith
from flagsmith.exceptions import FlagsmithClientError
from flagsmith.models import Flag
from pydantic import BaseModel, ValidationError

REQUIRED_FLAGS = (
    "ai_model_variant",
    "active_model",
    "experiment_enabled",
    "fallback_enabled",
)
TIMEOUT_SECONDS = 3
ModelName = Literal["baseline", "candidate"]
FailureCode = Literal[
    "flagsmith_not_configured",
    "flagsmith_unavailable",
    "required_flags_missing",
    "invalid_model_value",
]
SdkStatus = Literal["not_configured", "reachable", "unavailable"]
WarehouseStatus = Literal[
    "not_checked",
    "not_configured",
    "created",
    "pending_connection",
    "connected",
    "errored",
    "unavailable",
]


@dataclass(frozen=True)
class FlagsmithSettings:
    sdk_key: str = field(default="", repr=False)
    sdk_api_url: str | None = None
    management_api_url: str = ""
    management_key: str = field(default="", repr=False)
    management_environment_key: str = field(default="", repr=False)

    @classmethod
    def from_env(cls) -> "FlagsmithSettings":
        return cls(
            sdk_key=getenv("FLAGSMITH_SDK_ENVIRONMENT_KEY", "").strip(),
            sdk_api_url=getenv("FLAGSMITH_SDK_API_URL", "").strip() or None,
            management_api_url=getenv("FLAGSMITH_MANAGEMENT_API_URL", "").strip(),
            management_key=getenv("FLAGSMITH_MANAGEMENT_API_KEY", "").strip(),
            management_environment_key=getenv(
                "FLAGSMITH_MANAGEMENT_ENVIRONMENT_KEY", ""
            ).strip(),
        )


class FlagState(BaseModel):
    enabled: bool
    value: str | int | float | bool | None
    variant_key: str | None


class FlagSnapshot(BaseModel):
    flags: dict[str, FlagState]
    missing_flags: list[str]


class FlagEvaluation(BaseModel):
    model: ModelName
    source: Literal["multivariate", "active_model"]
    experimental_assignment: bool
    native_experiment_assignment: bool
    flags: dict[str, FlagState]
    native_experiment_id: int | None = None


class IntegrationStatus(BaseModel):
    sdk: SdkStatus
    required_flags_present: bool | None
    missing_flags: list[str]
    warehouse: WarehouseStatus
    native_warehouse_ready: bool | None


class FlagsmithUnavailable(Exception):
    def __init__(self, code: FailureCode):
        super().__init__(code)
        self.code = code


def _snapshot(flags: dict[str, Flag]) -> FlagSnapshot:
    try:
        return FlagSnapshot(
            flags={
                name: FlagState(
                    enabled=flag.enabled, value=flag.value, variant_key=flag.variant
                )
                for name, flag in flags.items()
            },
            missing_flags=[name for name in REQUIRED_FLAGS if name not in flags],
        )
    except ValidationError:
        raise FlagsmithUnavailable("flagsmith_unavailable") from None


def _model_name(value: object) -> ModelName:
    if value == "baseline":
        return "baseline"
    if value == "candidate":
        return "candidate"
    raise FlagsmithUnavailable("invalid_model_value")


class FlagsmithService:
    def __init__(self, settings: FlagsmithSettings):
        self.settings = settings

    def _read_flags(self, identifier: str | None = None) -> dict[str, Flag]:
        if not self.settings.sdk_key:
            raise FlagsmithUnavailable("flagsmith_not_configured")

        try:
            sdk = Flagsmith(
                environment_key=self.settings.sdk_key,
                api_url=self.settings.sdk_api_url,
                request_timeout_seconds=TIMEOUT_SECONDS,
                enable_analytics=False,
                enable_events=False,
            )
            # Use a per-call session so concurrent requests do not share state.
            with sdk.session as session:
                session.max_redirects = 0
                if identifier is None:
                    flags = sdk.get_environment_flags()
                else:
                    flags = sdk.get_identity_flags(identifier, transient=True)
                return {
                    flag.feature_name: flag
                    for flag in flags.all_flags()
                    if flag.feature_name in REQUIRED_FLAGS
                }
        except (
            FlagsmithClientError,
            requests.RequestException,
            KeyError,
            TypeError,
            ValueError,
            AttributeError,
        ):
            raise FlagsmithUnavailable("flagsmith_unavailable") from None

    def get_flags(self) -> FlagSnapshot:
        return _snapshot(self._read_flags())

    def evaluate(self, identifier: str) -> FlagEvaluation:
        flags = self._read_flags(identifier)
        snapshot = _snapshot(flags)
        if snapshot.missing_flags:
            raise FlagsmithUnavailable("required_flags_missing")

        variant = flags["ai_model_variant"]
        experiment = variant.experiment
        use_variant = (
            flags["experiment_enabled"].enabled
            and variant.enabled
            and (experiment is None or experiment.in_experiment)
        )
        if use_variant:
            return FlagEvaluation(
                model=_model_name(variant.value),
                source="multivariate",
                experimental_assignment=True,
                native_experiment_assignment=bool(experiment and variant.variant),
                flags=snapshot.flags,
                native_experiment_id=experiment.id
                if experiment and variant.variant
                else None,
            )

        active = flags["active_model"]
        model = (
            _model_name(active.value)
            if active.enabled and active.value not in (None, "")
            else "baseline"
        )
        return FlagEvaluation(
            model=model,
            source="active_model",
            experimental_assignment=False,
            native_experiment_assignment=False,
            flags=snapshot.flags,
        )

    def _warehouse_status(self) -> WarehouseStatus:
        settings = self.settings
        if not (
            settings.management_api_url
            and settings.management_key
            and settings.management_environment_key
        ):
            return "not_checked"

        environment = quote(settings.management_environment_key, safe="")
        url = (
            f"{settings.management_api_url.rstrip('/')}/environments/"
            f"{environment}/warehouse-connections/"
        )
        try:
            with requests.get(
                url,
                headers={
                    "Authorization": f"Api-Key {settings.management_key}",
                    "Accept": "application/json",
                },
                timeout=TIMEOUT_SECONDS,
                allow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    return "unavailable"
                connections = response.json()
        except (requests.RequestException, ValueError):
            return "unavailable"

        match connections:
            case []:
                return "not_configured"
            case [
                {
                    "status": (
                        "created" | "pending_connection" | "connected" | "errored"
                    ) as status
                }
            ]:
                return status
            case _:
                return "unavailable"

    def status(self) -> IntegrationStatus:
        sdk: SdkStatus
        flags: FlagSnapshot | None = None
        try:
            flags = self.get_flags()
            sdk = "reachable"
        except FlagsmithUnavailable as error:
            sdk = (
                "not_configured"
                if error.code == "flagsmith_not_configured"
                else "unavailable"
            )

        warehouse = self._warehouse_status()
        return IntegrationStatus(
            sdk=sdk,
            required_flags_present=not flags.missing_flags if flags else None,
            missing_flags=flags.missing_flags if flags else [],
            warehouse=warehouse,
            native_warehouse_ready=(
                None
                if warehouse in ("not_checked", "unavailable")
                else (
                    warehouse == "connected"
                    and sdk == "reachable"
                    and self.settings.sdk_key
                    == self.settings.management_environment_key
                )
            ),
        )
