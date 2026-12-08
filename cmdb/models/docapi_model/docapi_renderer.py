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
Implementation of the DocApiRenderer in DataGerry
"""
from logging import Logger, getLogger
from io import BytesIO

from cmdb.framework.rendering.render_result import RenderResult
from cmdb.manager import ObjectsManager

from cmdb.models.object_model import CmdbObject
from cmdb.models.user_model import CmdbUser
from cmdb.models.docapi_model.object_document_generator import ObjectDocumentGenerator
from cmdb.models.docapi_model.pdf_document_type import PdfDocumentType

from cmdb.models.docapi_model.document_reference_resolver import DocumentReferenceResolver
from cmdb.framework.docapi.docapi_template.docapi_template import DocapiTemplate
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                                DocApiRenderer - CLASS                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class DocApiRenderer:
    """
     A renderer for generating documents from CmdbObjects using predefined templates
    """

    def __init__(
        self,
        objects_manager: ObjectsManager,
        target_template: DocapiTemplate,
        target_object: CmdbObject,
    ) -> None:
        """
        Initializes the DocApiRenderer

        Args:
            objects_manager (ObjectsManager): The manager responsible for CmdbObjects
            target_template (DocapiTemplate): The template the document is rendered from, already read
            target_object (CmdbObject): The object the document is rendered for, read through the caller's access
        """
        self.target_template: DocapiTemplate = target_template
        self.target_object: CmdbObject = target_object
        self.objects_manager: ObjectsManager = objects_manager


    def render_object_template(self, request_user: CmdbUser | None = None) -> BytesIO:
        """
        Renders a document by applying the provided DocapiTemplate to a CmdbObject

        The template and the object are the ones this renderer was built with - the caller has read both, so
        nothing is read by id here. Steps involved:
            1. Render the object through the document's `DocumentReferenceResolver`, which resolves its
               references - and reads every further object the document reaches - through the caller's access rules
            2. Use `ObjectDocumentGenerator` to generate a PDF document from the template and that render
            3. Return the generated PDF as a BytesIO object

        Args:
            request_user (CmdbUser | None): The user the document is rendered for, whose access rules every read
                inside the document goes through

        Returns:
            BytesIO: A file-like object containing the generated PDF document
        """
        # References are resolved - through the caller's access rules - so a template can read into a reference
        # field or a reference section; without it the renderer clears a reference field's value
        # One resolver serves the whole document: the root's render starts it, and every object a reference,
        # an object(id) or a relation reaches is rendered through it once, a level at a time
        reference_resolver = DocumentReferenceResolver(request_user, self.objects_manager)
        renders: list[RenderResult] = reference_resolver.render_objects([self.target_object])
        cmdb_render_object: RenderResult | None = renders[0] if renders else None

        generator = ObjectDocumentGenerator(
            self.target_template,
            cmdb_render_object,
            PdfDocumentType(),
            self.objects_manager,
            request_user,
            reference_resolver,
        )

        return generator.generate_doc()
