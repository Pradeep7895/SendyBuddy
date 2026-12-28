class AIUnavailableError(Exception):
    """Exception raised when the generative engine is unreachable or returns an error."""
    pass

class DatabaseConnectionError(Exception):
    """Exception raised when the primary database is unreachable."""
    pass


class RepositoryUnavailableError(Exception):
    """A repository operation failed and must not be represented as missing data."""

class OAuthServiceError(Exception):
    """Exception raised during OAuth flow or Google API interaction."""
    pass

