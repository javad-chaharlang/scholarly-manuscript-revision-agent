"""Map the existing authenticated Codex bridge onto the provider-neutral port."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from ejris.core.providers import ProviderCapabilities, ProviderError, ProviderResult
from scholarly_revision.services.codex_bridge_service import (
    CodexBridgeError, CodexBridgeService, classify_codex_failure,
)
from scholarly_revision.tools.codex_capability_detector import CodexCapabilities


class CodexProvider:
    def __init__(self, capabilities: CodexCapabilities, *, timeout_seconds: int,
                 bridge_factory=CodexBridgeService):
        self._caps = capabilities
        self._timeout_seconds = timeout_seconds
        self._bridge_factory = bridge_factory

    def health(self) -> ProviderCapabilities:
        caps = self._caps
        failure = None
        message = caps.authentication_message
        if not caps.installed or not caps.executable:
            failure = 'CODEX_NOT_INSTALLED'
        elif not caps.exec_available:
            failure = 'CLI_VERSION_MISMATCH'
            message = 'codex exec is unavailable.'
        elif caps.authentication_healthy is False:
            failure = 'NOT_AUTHENTICATED'
        return ProviderCapabilities(
            provider_id='codex_cli', version=caps.version, external=True,
            ready=failure is None, message=message, failure_code=failure,
            executable=caps.executable, supports_jsonl=caps.supports_jsonl,
            supports_output_schema=caps.supports_output_schema,
            supports_output_last_message=caps.supports_output_last_message,
        )

    def execute(self, *, prompt: str, working_directory: Path,
                output_schema_path: Path, output_last_message_path: Path | None,
                cancellation_requested: Callable[[], bool]) -> ProviderResult:
        health = self.health()
        if not health.ready:
            raise ProviderError(health.failure_code or 'PROVIDER_UNAVAILABLE', health.message)
        try:
            bridge = self._bridge_factory(self._caps.executable,
                                          timeout_seconds=self._timeout_seconds,
                                          capabilities=self._caps)
            result = bridge.execute(prompt=prompt, working_directory=working_directory,
                                    output_schema_path=output_schema_path,
                                    output_last_message_path=output_last_message_path,
                                    cancellation_requested=cancellation_requested)
        except CodexBridgeError as exc:
            raise ProviderError(exc.code, str(exc)) from exc
        return ProviderResult(result.exit_code, result.stdout, result.stderr,
                              result.duration_seconds, result.timed_out, result.cancelled,
                              result.codex_pid)

    def failure_code(self, result: ProviderResult) -> str:
        return classify_codex_failure(result)
