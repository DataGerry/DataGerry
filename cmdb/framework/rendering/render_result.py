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
Implementation of RenderResult
"""
from logging import Logger, getLogger
from typing import Any
from datetime import datetime, timezone
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                                 RenderResult - CLASS                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
class RenderResult:
    """
    Represents the result of rendering a CmdbObject

    Attributes:
        current_render_time (datetime): Timestamp when the render operation occurred
        object_information (dict[str, Any]): Information related to the rendered CmdbObject
        type_information (dict[str, Any]): Metadata about the object's type
        fields (list[dict[str, Any]]): List of fields associated with the rendered object
        sections (list[dict[str, Any]]): List of sections present in the rendered result
        summaries (list[dict[str, Any]]): Summary details of the rendered object
        summary_line (str): A single-line summary representation
        externals (list[dict[str, Any]]): External references related to the object
        multi_data_sections (list[dict[str, Any]]): Sections containing multiple data entries
        render_problems (list[dict[str, Any]]): Where this render answered less than the stored data
            holds, one ``RenderProblemKey`` entry per loss. Empty for a complete render, which is the
            only way a caller can tell the two apart - a degraded render answers the same shape
    """

    def __init__(self) -> None:
        self.current_render_time: datetime = datetime.now(timezone.utc)
        self.object_information: dict[str, Any] = {}
        self.type_information: dict[str, Any] = {}
        self.fields: list[dict[str, Any]] = []
        self.sections: list[dict[str, Any]] = []
        self.summaries: list[dict[str, Any]] = []
        self.summary_line: str = ''
        self.externals: list[dict[str, Any]] = []
        self.multi_data_sections: list[dict[str, Any]] = []
        self.render_problems: list[dict[str, Any]] = []


    def to_json(self) -> dict[str, Any]:
        """
        Serializes the render result for an API response

        Returns a *copy* of the instance attributes rather than the live `__dict__`, so a caller
        cannot mutate the render result through the value it was handed. The attribute names are
        deliberately the wire contract — the Angular `RenderResult` model mirrors them one to one —
        so this must stay a plain attribute dump rather than a curated mapping

        The values are returned unconverted: `current_render_time` stays a `datetime` and is turned
        into its `{'$date': <millis>}` form further down by the `json_codec.default` JSON hook,
        which is the shape the frontend model declares

        Returns:
            dict[str, Any]: Shallow copy of the render result's attributes
        """
        return dict(self.__dict__)


    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "RenderResult":
        """
        Rebuilds a render result from its ``to_json`` form, e.g. a stored snapshot read back

        Only the declared attributes are taken; one the data does not carry keeps its empty default. The values are
        taken as they are - ``current_render_time`` stays in the form it was stored in

        Args:
            data (dict[str, Any]): A serialised render result

        Returns:
            RenderResult: The render result
        """
        result = cls()

        for key in list(vars(result)):
            if key in data:
                setattr(result, key, data[key])

        return result

    def __str__(self) -> str:
        return (
            f"{self.__class__.__name__}(\n"
            f"  current_render_time={self.current_render_time.isoformat()},\n"
            f"  object_information={self.object_information},\n"
            f"  type_information={self.type_information},\n"
            f"  fields={len(self.fields)} items,\n"
            f"  sections={len(self.sections)} items,\n"
            f"  summaries={len(self.summaries)} items,\n"
            f"  summary_line='{self.summary_line}',\n"
            f"  externals={len(self.externals)} items,\n"
            f"  multi_data_sections={len(self.multi_data_sections)} items,\n"
            f"  render_problems={len(self.render_problems)} items\n"
            f")"
        )
