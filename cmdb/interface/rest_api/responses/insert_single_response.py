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
Implementation of InsertSingleResponse
"""
from logging import Logger, getLogger
from typing import Any
from werkzeug.wrappers import Response

from cmdb.interface.rest_api.responses.base_api_response import BaseAPIResponse
from cmdb.interface.rest_api.responses.helpers.operation_type_enum import OperationType
from cmdb.interface.rest_api.responses.response_constants import ResponseKey
from cmdb.utils import is_strict_int
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                             InsertSingleResponse - CLASS                                             #
# -------------------------------------------------------------------------------------------------------------------- #
class InsertSingleResponse(BaseAPIResponse):
    """
    API Response for insert call of a single resource
    """
    def __init__(self, raw: dict[str, Any], result_id: int, *, extra: dict[str, Any] | None = None) -> None:
        """
        Constructor of InsertSingleResponse

        Args:
            raw (dict[str, Any]): The raw document as it was stored
            result_id (int): The new resource's public_id - always an int, the id the frontend navigates to.
                Required, and not coerced: anything else is a programming error in the route, reported here
                rather than turned into some other value
            extra (dict[str, Any] | None): Keys answered next to ``raw`` about what the create changed besides the
                resource; None adds nothing

        Raises:
            TypeError: When ``result_id`` is not an int (a bool is refused too - ``True`` is an int to Python)
        """
        if not is_strict_int(result_id):
            raise TypeError(f"InsertSingleResponse needs the new public_id as an int, got {type(result_id).__name__}!")

        self.raw: dict[str, Any] = raw
        self.result_id: int = result_id
        self.extra: dict[str, Any] = dict(extra or {})
        super().__init__(operation_type=OperationType.INSERT)


    def make_response(self, *args: Any, **kwargs: Any) -> Response:
        """
        Builds the http response for the insert

        Args:
            *args (Any): Unused; kept so every response answers to the same call
            **kwargs (Any): Unused; kept so every response answers to the same call

        Returns:
            Response: The http response with a HTTP 201 status code
        """
        return self.make_api_response(self.export(), 201)


    def export(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        """
        Returns the response payload as a dict

        Args:
            *args (Any): Forwarded to the base envelope
            **kwargs (Any): Forwarded to the base envelope

        Returns:
            dict[str, Any]: The new id under `result_id` and the stored document under `raw`, the extra keys, plus
                the envelope keys
        """
        return {
            **self.extra,
            ResponseKey.RESULT_ID.value: self.result_id,
            ResponseKey.RAW.value: self.raw,
            **super().export(*args, **kwargs),
        }
