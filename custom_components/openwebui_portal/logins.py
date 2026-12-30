"""Cookies that stand for a Home Assistant login, for what cannot send its access token."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

from aiohttp import web
from homeassistant.auth import InvalidAuthError, InvalidProvider
from homeassistant.auth.models import RefreshToken
from homeassistant.components.http.auth_util import async_user_not_allowed_do_auth
from homeassistant.core import HomeAssistant, callback


@dataclass(frozen=True, slots=True)
class Login:
    """What lets the frames and tabs of one Home Assistant login in."""

    # The id of its refresh token, not the token itself.
    token_id: str
    cookie: str = field(default_factory=secrets.token_urlsafe)
    # Browsers send no cookies from the sandbox that pages run in. So the address of
    # their files has a secret of its own, which opens nothing else.
    page: str = field(default_factory=secrets.token_urlsafe)


class Logins:
    """The logins that asked for a cookie. Gone after a restart, when browsers ask again."""

    def __init__(
        self, hass: HomeAssistant, cookie: str, path: str, *, only_admins: bool = False
    ) -> None:
        """Initialize, for a cookie with this name that browsers send to this path."""
        self._hass = hass
        self._cookie = cookie
        self._path = path
        self._only_admins = only_admins
        self._by_token: dict[str, Login] = {}

    @callback
    def get(self, token_id: str) -> Login:
        """Return the login of a refresh token, which may be a new one."""
        if token_id not in self._by_token:
            self._by_token[token_id] = Login(token_id)
            self._hass.auth.async_register_revoke_token_callback(
                token_id, lambda: self._by_token.pop(token_id, None)
            )
        return self._by_token[token_id]

    @callback
    def find(self, request: web.Request, *, page: str | None = None) -> Login | None:
        """Return the login that a request belongs to, if it may still be used."""
        given = request.cookies.get(self._cookie, "") if page is None else page
        for login in self._by_token.values():
            secret = login.cookie if page is None else login.page
            if secrets.compare_digest(secret.encode(), given.encode()):
                return login if self.valid(login.token_id, request) else None
        return None

    @callback
    def valid(self, token_id: str, request: web.Request) -> bool:
        """Tell whether Home Assistant still accepts a login, from this address and for this."""
        token = self._hass.auth.async_get_refresh_token(token_id)
        return (
            token is not None
            and not async_user_not_allowed_do_auth(self._hass, token.user, request)
            and (not self._only_admins or self._valid_admin(token, request))
        )

    @callback
    def _valid_admin(self, token: RefreshToken, request: web.Request) -> bool:
        """Tell whether a login is an administrator's, and could still be renewed from here."""
        try:
            self._hass.auth.async_validate_refresh_token(token, request.remote)
        except (InvalidAuthError, InvalidProvider):
            return False
        return token.user.is_admin

    @callback
    def set_cookie(
        self, request: web.Request, response: web.StreamResponse, token_id: str
    ) -> None:
        """Give a browser the cookie of its login. It is the same one every time."""
        response.set_cookie(
            self._cookie,
            self.get(token_id).cookie,
            path=self._path,
            httponly=True,
            secure=request.scheme == "https",
            samesite="Strict",
        )
