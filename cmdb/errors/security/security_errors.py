# DataGerry - OpenSource Enterprise CMDB
# Copyright (C) 2026 becon GmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Contains Security error classes
"""
# -------------------------------------------------------------------------------------------------------------------- #

class SecurityError(Exception):
    """
    Raised to catch all Security related errors
    """
    def __init__(self, err: str | Exception) -> None:
        """
        Raised to catch all Security related errors

        Takes the wrapped exception itself as readily as a message: str() reads the same either way,
        but args[0] then carries the error being wrapped, which a caller can branch on

        Args:
            err (str | Exception): The message, or the error being wrapped
        """
        super().__init__(err)

# ------------------------------------------------- Security - ERRORS ------------------------------------------------ #

class TokenValidationError(SecurityError):
    """
    Raised when a jwt token is invalid: a bad signature, a refused algorithm, malformed content or
    an expired / not-yet-valid claim. Always the CALLER's fault, so a route maps it to 401
    """


class TokenKeyMaterialError(SecurityError):
    """
    Raised when the RSA key material a token has to be verified against cannot be obtained

    The SERVER's fault - an unset 'DG_RSA_PUBLIC_KEY' in cloud mode, an unreadable settings
    document - so a route must not answer 401 for it: nothing is wrong with the caller's token
    """


class AccessDeniedError(SecurityError):
    """
    Raised when access was denied
    """


class NoAccessTokenError(SecurityError):
    """
    Raised when AccessToken is not available
    """


class MissingApiKeyError(SecurityError):
    """
    Raised when an API key is required but missing
    """


class InvalidCloudUserError(SecurityError):
    """
    Raised when Cloud Login failed
    """


class PortalAdminFlagMissingError(SecurityError):
    """
    Raised when a user the tenant does not hold yet cannot be created: the Service Portal's subscription carries no
    boolean `is_admin`, so the user's groups are unknown
    """


class RequestTimeoutError(SecurityError):
    """
    Raised when a request timed out
    """


class RequestError(SecurityError):
    """
    Raised when a request had an error
    """


class LicenseDecryptionError(SecurityError):
    """
    Raised when a license blob cannot be decrypted or parsed (bad Base64, wrong ciphertext length,
    malformed PKCS#1 padding or invalid JSON); the verification chain degrades to Community on this
    """
