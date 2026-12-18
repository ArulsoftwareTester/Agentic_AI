"""Base login strategy interface.

Each project implements its own login strategy by subclassing BaseLoginStrategy
and overriding do_login() and get_dashboard_indicators().
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List


class BaseLoginStrategy(ABC):
    """Abstract base class for login strategies.

    Subclasses must implement:
        - do_login(): Execute the login flow
        - get_dashboard_indicators(): Return CSS selectors that indicate successful login

    Class attributes:
        - SKIP_ALREADY_LOGGED_IN_CHECK: If True, skip _is_already_logged_in before do_login.
          Intune needs this because MSAL.js PKCE state is fragile — any URL stability
          wait triggers sso_reload, breaking the PKCE flow (AADSTS9002327).
        - NEEDS_WEB_SECURITY: If True, launch Chrome WITHOUT --disable-web-security.
          Intune needs this because Azure AD token endpoint requires proper CORS headers
          (Origin, Sec-Fetch-Site) which are broken by --disable-web-security.
    """

    SKIP_ALREADY_LOGGED_IN_CHECK: bool = False
    NEEDS_WEB_SECURITY: bool = False

    @abstractmethod
    async def do_login(
        self,
        page,
        config_data: dict,
        isMonitor: int,
        browser_id: str,
        img_urls: list,
        manager,  # PlaywrightManager reference for shared utilities
    ) -> None:
        """Execute the login flow.

        Args:
            page: Playwright Page object (already navigated to login URL).
            config_data: Decoded user credentials dict (url, name, password, etc.).
            isMonitor: 1 to capture screenshots during login, 0 to skip.
            browser_id: Browser session identifier.
            img_urls: List to append screenshot URLs to.
            manager: PlaywrightManager instance for shared utilities.

        Raises:
            Exception: If login fails.
        """

    @abstractmethod
    def get_dashboard_indicators(self) -> List[str]:
        """Return CSS selectors that indicate the user is already logged in.

        Used by _is_already_logged_in() to skip the login flow.
        """

    def get_name(self) -> str:
        """Strategy name for logging."""
        return self.__class__.__name__

    def get_client_certificates(self) -> list:
        """Return Playwright client certificate configs required by this strategy."""
        return []
