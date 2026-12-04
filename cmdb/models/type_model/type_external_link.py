# DATAGERRY - OpenSource Enterprise CMDB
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
This class represents an external link

An external link's href is opened with a click, so it has to be a safe web address (``cmdb.utils.url_problem``:
http or https and a host). It is judged twice: when the type is written, its fixed part (``external_href_problem`` -
an href starting with a placeholder takes its scheme from the object's values, so only the filled href can be judged),
and when an object is rendered, the filled href (``filled_href`` refuses an unsafe one). Spaces inside the href are
allowed - a field value filled in may hold them
"""
from logging import Logger, getLogger
from typing import Any
import re

from cmdb.errors.models.cmdb_type import CmdbTypeExternalFillError, CmdbTypeInitFromDataError
from cmdb.models.type_model.type_constants import (
    EXTERNAL_LINK_PLACEHOLDER_PATTERN,
    EXTERNAL_LINK_PLACEHOLDER_SAMPLE,
    ExternalLinkKey,
)
from cmdb.utils import UrlProblem, url_problem
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)


def external_href_problem(href: Any) -> UrlProblem | None:
    """
    Judges the fixed part of an external link's href - each placeholder stands in as a plain word

    An href starting with a placeholder passes: its scheme comes from the object's values, so only the filled href can
    be judged (``TypeExternalLink.filled_href``)

    Args:
        href (Any): The href as the type stores it

    Returns:
        UrlProblem | None: Why the href can never be a safe web address; None when it can be one
    """
    if not isinstance(href, str):
        return UrlProblem.NOT_TEXT

    if re.match(EXTERNAL_LINK_PLACEHOLDER_PATTERN, href):
        return None

    return url_problem(re.sub(EXTERNAL_LINK_PLACEHOLDER_PATTERN, EXTERNAL_LINK_PLACEHOLDER_SAMPLE, href),
                       allow_inner_spaces=True)


# -------------------------------------------------------------------------------------------------------------------- #
#                                               TypeExternalLink - CLASS                                               #
# -------------------------------------------------------------------------------------------------------------------- #
class TypeExternalLink:
    """
    This class represents an external link
    """

    def __init__(
        self,
        name: str,
        href: str,
        label: str | None = None,
        icon: str | None = None,
        fields: list[str] | None = None
    ) -> None:
        """
        Initialises a TypeExternalLink

        Args:
            name (str): Identifier of the link within its CmdbType, unique among that type's externals
            href (str): The target URL. `{}` placeholders are filled per rendered object from `fields`
            label (str | None): What the frontend renders; defaults to the title-cased name
            icon (str | None): Icon class shown beside the label, None when the link carries none
            fields (list[str] | None): Names of the object fields whose values fill the placeholders,
                                       in order. `object_id` is accepted as a pseudo-field
        """
        self.name: str = name
        self.href: str = href
        self.label: str = label or self.name.title()
        self.icon: str | None = icon
        self.fields: list[str] = fields or []

# -------------------------------------------------- CLASS FUNCTIONS ------------------------------------------------- #

    @classmethod
    def from_data(cls, data: dict[str, Any]) -> "TypeExternalLink":
        """
        Generates a TypeExternalLink object from a dict

        Args:
            data (dict): Data with which the TypeExternalLink should be instantiated

        Returns:
            TypeExternalLink: TypeExternalLink class with given data
        """
        name: Any = data.get(ExternalLinkKey.NAME.value)
        href: Any = data.get(ExternalLinkKey.HREF.value)

        if not name or not href:
            raise CmdbTypeInitFromDataError(
                f"An external link needs a name and an href, got name={name!r}, href={href!r}!"
            )

        return cls(
            name=name,
            href=href,
            label=data.get(ExternalLinkKey.LABEL.value),
            icon=data.get(ExternalLinkKey.ICON.value),
            fields=data.get(ExternalLinkKey.FIELDS.value, [])
        )


    @classmethod
    def to_json(cls, instance: "TypeExternalLink") -> dict[str, Any]:
        """
        Returns a TypeExternalLink as JSON representation

        Args:
            instance (TypeExternalLink): TypeExternalLink which should be transformed

        Returns:
            dict: JSON representation of the given TypeExternalLink
        """
        return {
            ExternalLinkKey.NAME.value: instance.name,
            ExternalLinkKey.HREF.value: instance.href,
            ExternalLinkKey.LABEL.value: instance.label,
            ExternalLinkKey.ICON.value: instance.icon,
            ExternalLinkKey.FIELDS.value: instance.fields,
        }

# ------------------------------------------------- GENERAL FUNCTIONS ------------------------------------------------ #

    def has_icon(self) -> bool:
        """
        Checks if the TypeExternalLink has an icon

        Returns:
            (bool): True if icon is set else False
        """
        return bool(self.icon)


    def link_requires_fields(self) -> bool:
        """
        Checks whether the href carries `{}` placeholders that have to be filled from object fields

        Examples:
            http://example.org/{}/dynamic/ -> True
            http://example.org/static/ -> False

        Returns:
            bool: True when the href contains at least one placeholder
        """
        return bool(re.search('{.*?}', self.href))


    def has_fields(self) -> bool:
        """
        Checks if the TypeExternalLink has any fields

        Returns:
            (bool): True if at least one field is set else False
        """
        return len(self.fields) > 0


    def filled_href(self, inputs: list[Any]) -> str:
        """
        Returns the href with its placeholders filled from the given values

        **Deliberately does not write `self.href`.** A TypeExternalLink belongs to a CmdbType, and the
        renderer shares ONE cached CmdbType across every object of that type in a batch - so filling in
        place left the first object's values in the template, after which `link_requires_fields()`
        answered False and every following object was served the first one's URL. Returning the value
        keeps the template pristine by construction rather than by every caller remembering to copy it

        Args:
            inputs (list[Any]): The field values to substitute, in the order the placeholders expect

        Raises:
            CmdbTypeExternalFillError: When the values do not fit the href's placeholders, or the filled href is no
                safe web address (a stored href older than the rule, or a value giving it another scheme) - the
                message names the template, never the values

        Returns:
            str: The filled href; the unchanged href when it carries no placeholders
        """
        try:
            filled: str = self.href.format(*inputs)
        except Exception as err:
            raise CmdbTypeExternalFillError(f"Href link do not fit with inputs: {self.href}!") from err

        problem: UrlProblem | None = url_problem(filled, allow_inner_spaces=True)

        if problem is not None:
            raise CmdbTypeExternalFillError(f"The filled href of the template {self.href!r} {problem.value}!")

        return filled
