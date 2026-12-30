from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from app.config.settings import PrivacyMode, Settings
from app.intelligence.chat_client import ChatClient, ChatClientError, ChatRequest, ChatResponse


class CloudAccessDeniedError(PermissionError):
    """Raised when a cloud model request is attempted without authorization or in offline mode."""


class TaskComplexity(str, Enum):
    SIMPLE = "simple"
    COMPLEX = "complex"
    SENSITIVE = "sensitive"


@dataclass(frozen=True)
class RouteDecision:
    target: str  # "local" | "cloud"
    model: str
    reason: str


class ModelRouter:
    """Policy layer enforcing privacy, offline mode, and local/cloud routing (S-16)."""

    def __init__(
        self,
        settings: Settings,
        *,
        local_client: ChatClient | None = None,
        cloud_client: ChatClient | None = None,
        cloud_model: str = "gpt-4o-mini",
    ) -> None:
        self.settings = settings
        self.local_client = local_client
        self.cloud_client = cloud_client
        self.cloud_model = cloud_model

    def select_route(
        self,
        complexity: TaskComplexity = TaskComplexity.SIMPLE,
        *,
        explicit_cloud_approval: bool = False,
    ) -> RouteDecision:
        if self.settings.privacy_mode == PrivacyMode.OFFLINE_ONLY:
            return RouteDecision(
                target="local",
                model=self.settings.default_local_model,
                reason="offline_only_mode",
            )

        if complexity == TaskComplexity.SENSITIVE:
            return RouteDecision(
                target="local",
                model=self.settings.default_local_model,
                reason="sensitive_local_by_default",
            )

        cloud_allowed = (
            self.settings.allow_cloud_upload
            and explicit_cloud_approval
            and self.cloud_client is not None
        )
        if (
            self.settings.privacy_mode == PrivacyMode.HYBRID
            and complexity == TaskComplexity.COMPLEX
            and cloud_allowed
        ):
            return RouteDecision(
                target="cloud",
                model=self.cloud_model,
                reason="authorized_hybrid_complex",
            )

        return RouteDecision(
            target="local",
            model=self.settings.default_local_model,
            reason="local_first_default",
        )

    def complete(
        self,
        request: ChatRequest,
        *,
        complexity: TaskComplexity = TaskComplexity.SIMPLE,
        explicit_cloud_approval: bool = False,
        force_cloud: bool = False,
    ) -> ChatResponse:
        if force_cloud:
            if self.settings.privacy_mode == PrivacyMode.OFFLINE_ONLY:
                raise CloudAccessDeniedError("Cloud requests are blocked in offline_only mode")
            if not (self.settings.allow_cloud_upload and explicit_cloud_approval):
                raise CloudAccessDeniedError(
                    "Cloud upload requires explicit allow_cloud_upload and per-request approval"
                )
            if self.cloud_client is None:
                raise ChatClientError("No cloud client configured")
            return self.cloud_client.chat(
                ChatRequest(
                    model=self.cloud_model,
                    messages=request.messages,
                    json_schema=request.json_schema,
                    temperature=request.temperature,
                    timeout_sec=request.timeout_sec,
                )
            )

        decision = self.select_route(
            complexity, explicit_cloud_approval=explicit_cloud_approval
        )
        if decision.target == "cloud":
            assert self.cloud_client is not None
            return self.cloud_client.chat(
                ChatRequest(
                    model=decision.model,
                    messages=request.messages,
                    json_schema=request.json_schema,
                    temperature=request.temperature,
                    timeout_sec=request.timeout_sec,
                )
            )

        if self.local_client is None:
            raise ChatClientError("No local ChatClient configured")
        return self.local_client.chat(
            ChatRequest(
                model=decision.model,
                messages=request.messages,
                json_schema=request.json_schema,
                temperature=request.temperature,
                timeout_sec=request.timeout_sec,
            )
        )
