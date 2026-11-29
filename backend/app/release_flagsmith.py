import re
from hashlib import sha256
from os import getenv
from urllib.parse import urlsplit
from uuid import UUID

import requests
from pydantic import ValidationError

from app.flagsmith_service import FlagsmithSettings, ModelName
from app.inference_models import InferenceError
from app.release_models import ReleaseFlag, ReleaseTarget


def invalid_state() -> InferenceError:
    return InferenceError(
        409,
        "release_flag_invalid",
        "The allowlisted active_model state could not be verified.",
    )


class FlagsmithRelease:
    def __init__(self):
        settings = FlagsmithSettings.from_env()
        key = getenv("MODELSHIFT_RELEASE_ENVIRONMENT_KEY", "").strip()
        feature_id = getenv("MODELSHIFT_RELEASE_FEATURE_ID", "").strip()
        root = settings.management_api_url.rstrip("/")
        try:
            upstream = urlsplit(root)
        except ValueError:
            raise InferenceError(
                503,
                "release_not_configured",
                "Configure the backend Management API URL.",
            ) from None
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key)
            or not re.fullmatch(r"[1-9][0-9]{0,14}", feature_id)
            or not settings.management_key
            or not upstream.hostname
            or upstream.username is not None
            or upstream.query
            or upstream.fragment
            or not upstream.path.endswith("/api/v1")
            or (
                upstream.scheme != "https"
                and not (
                    upstream.scheme == "http"
                    and upstream.hostname in {"localhost", "127.0.0.1", "::1"}
                )
            )
        ):
            raise InferenceError(
                503,
                "release_not_configured",
                "Configure the backend Demo Release allowlist.",
            )
        if key in {settings.sdk_key, settings.management_environment_key} or (
            settings.sdk_key.startswith("ser.")
            and not settings.management_environment_key
        ):
            raise InferenceError(
                409,
                "release_environment_conflict",
                "Use a separate Demo Release environment.",
            )
        self.key = key
        self.feature_id = int(feature_id)
        self.base = f"{root}/environments/{key}/"
        self.versioned_base = (
            f"{root.removesuffix('/api/v1')}/api/__future__/environments/{key}/"
        )
        self.token = settings.management_key
        self.fingerprint = sha256(self.base.encode()).hexdigest()

    def _call(
        self, method: str, path: str = "", *, params=None, payload=None, versioned=False
    ):
        writing = method == "PATCH"
        base = self.versioned_base if versioned else self.base
        try:
            response = requests.request(
                method,
                base + path,
                headers={"Authorization": f"Api-Key {self.token}"},
                params=params,
                json=payload,
                timeout=(4, 8),
                allow_redirects=False,
            )
            if writing and 200 <= response.status_code < 300:
                return None
            if response.status_code == 200:
                return response.json()
        except (requests.RequestException, ValueError):
            if writing:
                raise self.uncertain_write() from None
        else:
            if writing:
                if response.status_code in {401, 403, 404, 405, 409, 429}:
                    raise InferenceError(
                        502,
                        "release_write_rejected",
                        "Flagsmith rejected the release write.",
                    )
                raise self.uncertain_write()
        raise InferenceError(
            502,
            "release_read_failed",
            "Could not verify state with the Flagsmith Management API.",
        )

    @staticmethod
    def uncertain_write() -> InferenceError:
        return InferenceError(
            502,
            "release_write_uncertain",
            "Verify the remote state before unlocking releases.",
        )

    def _list(self, path: str, **params):
        for page in range(1, 11):
            payload = self._call("GET", path, params={**params, "page": page})
            if isinstance(payload, list) and all(
                isinstance(row, dict) for row in payload
            ):
                yield from payload
                return
            if isinstance(payload, dict) and isinstance(
                rows := payload.get("results"), list
            ):
                if "next" in payload and all(isinstance(row, dict) for row in rows):
                    yield from rows
                    if payload["next"] is None:
                        return
                    if isinstance(payload["next"], str):
                        continue
            break
        raise InferenceError(
            502,
            "release_read_failed",
            "Could not verify the complete Flagsmith response.",
        )

    def _verify_experiment_lock(self) -> None:
        for experiment in self._list("experiments/"):
            feature = experiment.get("feature")
            feature_id = feature.get("id") if isinstance(feature, dict) else feature
            status = experiment.get("status")
            if type(feature_id) is not int or status not in {
                "created",
                "running",
                "paused",
                "completed",
            }:
                raise invalid_state()
            if feature_id == self.feature_id and status != "completed":
                raise InferenceError(
                    409,
                    "release_experiment_locked",
                    "A native experiment locks this flag.",
                )

    def read_flagsmith_state(self, *, verify_unlocked: bool = False) -> ReleaseTarget:
        environment = self._call("GET")
        if (
            not isinstance(environment, dict)
            or environment.get("name") != "Demo Release"
            or environment.get("api_key") != self.key
            or type(environment.get("id")) is not int
        ):
            raise invalid_state()
        versioned = environment.get("use_v2_feature_versioning")
        if type(versioned) is not bool:
            raise InferenceError(
                409,
                "release_versioning_unsupported",
                "Could not identify the Flagsmith feature versioning mode.",
            )
        if environment.get("minimum_change_request_approvals", False) is not None:
            raise InferenceError(
                409,
                "release_change_requests_enabled",
                "Demo Release must allow writes without Flagsmith change requests.",
            )
        if verify_unlocked:
            self._verify_experiment_lock()
        rows = list(
            self._list(
                "featurestates/", feature_name="active_model", feature=self.feature_id
            )
        )
        if len(rows) != 1:
            raise invalid_state()
        row = rows[0]
        revision = row.get("updated_at")
        if (
            row.get("environment") != environment["id"]
            or row.get("feature") != self.feature_id
            or row.get("identity", False) is not None
            or row.get("feature_segment", False) is not None
            or row.get("multivariate_feature_state_values") != []
            or row.get("enabled") is not True
            or not isinstance(revision, str)
            or not revision
        ):
            raise invalid_state()
        try:
            state = ReleaseFlag(
                feature_id=row["feature"],
                state_id=row.get("id"),
                enabled=row["enabled"],
                value=row.get("feature_state_value"),
            )
        except ValidationError:
            raise invalid_state() from None
        if versioned:
            version_id = row.get("environment_feature_version")
            if not isinstance(version_id, str):
                raise invalid_state()
            try:
                revision = f"{UUID(version_id)}:{revision}"
            except ValueError:
                raise invalid_state() from None
        return ReleaseTarget(
            fingerprint=self.fingerprint,
            state=state,
            revision=revision,
            versioning="v2" if versioned else "legacy",
        )

    def write(self, current: ReleaseTarget, value: ModelName) -> ReleaseTarget:
        if (
            current.fingerprint != self.fingerprint
            or current.state.feature_id != self.feature_id
            or value not in {"baseline", "candidate"}
            or value == current.state.value
        ):
            raise invalid_state()
        if current.versioning == "v2":
            self._call(
                "PATCH",
                f"features/{self.feature_id}/",
                payload={
                    "environment_default": {"value": {"type": "string", "value": value}}
                },
                versioned=True,
            )
        else:
            self._call(
                "PATCH",
                f"featurestates/{current.state.state_id}/",
                payload={"feature_state_value": value},
            )
        try:
            verified = self.read_flagsmith_state()
        except InferenceError:
            raise self.uncertain_write() from None
        expected = current.state.model_copy(update={"value": value})
        if (
            verified.versioning != current.versioning
            or verified.revision == current.revision
            or verified.state.model_dump(exclude={"state_id"})
            != expected.model_dump(exclude={"state_id"})
            or (
                current.versioning == "legacy"
                and verified.state.state_id != expected.state_id
            )
        ):
            raise self.uncertain_write()
        return verified
