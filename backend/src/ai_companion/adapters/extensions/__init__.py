from ai_companion.adapters.extensions.context import (
    HostExtensionContext,
    HostExtensionContextFactory,
)
from ai_companion.adapters.extensions.loader import (
    FileExtensionRegistry,
    load_extension_from_dir,
)
from ai_companion.adapters.extensions.oauth import OAuthManager, PendingOAuthFlow

__all__ = [
    "FileExtensionRegistry",
    "HostExtensionContext",
    "HostExtensionContextFactory",
    "OAuthManager",
    "PendingOAuthFlow",
    "load_extension_from_dir",
]
