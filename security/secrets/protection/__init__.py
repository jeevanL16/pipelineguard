"""PipelineGuard Extended Secrets Protection package (Log/Env Scanner, Backends, Rotation)."""

from security.secrets.protection.backends import (
    AwsSecretsManagerBackend,
    AzureKeyVaultBackend,
    BackendOperationResult,
    SecretMetadata,
    SecretsBackend,
    SecretsBackendDependencyError,
    VaultSecretsBackend,
)
from security.secrets.protection.config import (
    AwsSecretsBackendConfig,
    AzureKeyVaultBackendConfig,
    LogScannerConfig,
    RotationPolicyConfig,
    SecretsProtectionConfig,
    SecretsProtectionConfigError,
    VaultBackendConfig,
    load_secrets_config_file,
    validate_secrets_config,
)
from security.secrets.protection.log_scanner import (
    LogEnvScanner,
    SecretFindingRecord,
    shannon_entropy,
)
from security.secrets.protection.redact import (
    SecretRedactingFilter,
    redact_exception_and_traceback,
    redact_secret_text,
    salted_fingerprint,
)
from security.secrets.protection.rotation import (
    RotationOrchestrator,
    RotationOutcome,
    RotationRequest,
    RotationResult,
)

__all__ = [
    "AwsSecretsBackendConfig",
    "AwsSecretsManagerBackend",
    "AzureKeyVaultBackend",
    "AzureKeyVaultBackendConfig",
    "BackendOperationResult",
    "LogEnvScanner",
    "LogScannerConfig",
    "RotationOrchestrator",
    "RotationOutcome",
    "RotationPolicyConfig",
    "RotationRequest",
    "RotationResult",
    "SecretFindingRecord",
    "SecretMetadata",
    "SecretRedactingFilter",
    "SecretsBackend",
    "SecretsBackendDependencyError",
    "SecretsProtectionConfig",
    "SecretsProtectionConfigError",
    "VaultBackendConfig",
    "VaultSecretsBackend",
    "load_secrets_config_file",
    "redact_exception_and_traceback",
    "redact_secret_text",
    "salted_fingerprint",
    "shannon_entropy",
    "validate_secrets_config",
]
