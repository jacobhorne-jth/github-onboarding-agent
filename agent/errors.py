class AgentError(Exception):
    """Base class for failures whose message is safe to show to a user."""

    code = "agent_error"


class ConfigurationError(AgentError):
    code = "not_configured"


class InvalidRepositoryError(AgentError):
    code = "invalid_repository"


class RepositoryTooLargeError(AgentError):
    code = "repository_too_large"


class RepositoryUnavailableError(AgentError):
    code = "repository_unavailable"


class NotIndexedError(AgentError):
    code = "not_indexed"


class VectorStoreError(AgentError):
    code = "vector_store_unavailable"


class ModelError(AgentError):
    code = "model_unavailable"
