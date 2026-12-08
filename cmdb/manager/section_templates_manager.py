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
Implementation of the SectionTemplatesManager

The manager owns CRUD for CmdbSectionTemplates plus the propagation of *global* section
template changes onto every CmdbType that uses the template and onto those types' CmdbObjects:

- CRUD: insert / iterate / get / update / delete a single CmdbSectionTemplate document.
- Usage reporting: what deleting a global template would affect - the types that CLAIM it and the
  objects of the types that actually CARRY its section (``get_global_template_usage_count``).
- Change propagation (``handle_section_template_changes``): when a global template's label or
  field set changes, the matching section is re-applied to every consuming CmdbType (label,
  section field list, type.fields definitions, summary) and the change is materialized on the
  types' CmdbObjects - added fields are seeded with the field definition's default, deleted
  fields are stripped.
- Teardown: removing a global template (or a single type's use of it) from types, summaries
  and objects.

The template's *name* is the propagation key, not its public_id: a consuming CmdbType records the
name in ``global_template_ids`` and names its section after it, and every lookup here
(``get_types_using_template``, ``CmdbType.get_section``, the MDS ``section_id`` on the objects) joins
on that name. A renamed template would therefore match nothing - no type would be found, no section
updated, and the objects would keep their now-orphaned values - which is why the update route rejects
a name change on an existing template instead of this manager having to repair the aftermath.

Every field - regular or MDS - is recorded in the CmdbObject's flat ``fields`` array, which is
the canonical field list the frontend renders from. A multi-data section ('multi-data-section',
MDS) field additionally carries its per-row values under ``multi_data_sections[].values[].data``.
Object-level propagation therefore always writes to ``fields`` and, for MDS sections, also to the
MDS rows (see ``set_new_global_template_fields``).

The object-level updates are built by ``cmdb.manager.objects_propagation_helper`` - the same
server-side statements a CmdbType edit uses - and run through ``ObjectsManager.apply_raw_updates``,
so no object is loaded to propagate a template change.
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database import MongoDatabaseManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.types_manager import TypesManager
from cmdb.manager.objects_manager import ObjectsManager
from cmdb.manager.reports_manager import ReportsManager
from cmdb.manager.generic_manager import GenericManager
from cmdb.manager.objects_propagation_helper import (
    build_add_field_update,
    build_field_kind_update,
    field_kind_changes,
    build_add_mds_field_update,
    build_field_entry,
    build_remove_fields_update,
    build_remove_mds_fields_update,
    build_remove_mds_section_update,
)

from cmdb.models.user_model import CmdbUser
from cmdb.models.type_model import CmdbType, TypeFieldSection, TypeMultiDataSection, SectionType, FieldKey
from cmdb.models.object_model import CmdbObjectKey
from cmdb.models.reports_model.cmdb_report import CmdbReport
from cmdb.models.reports_model.report_constants import ReportKey
from cmdb.models.section_template_model.cmdb_section_template import CmdbSectionTemplate
from cmdb.models.section_template_model.section_template_constants import (
    SectionTemplateKey,
    SectionTemplateUsageKey,
)
from cmdb.framework.results import IterationResult
from cmdb.models.access_model import AccessControlPermission

from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.types_manager import TypesManagerGetError
from cmdb.errors.manager.section_templates_manager import (
    SECTION_TEMPLATES_MANAGER_ERRORS,
    SectionTemplatesManagerGetError,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# Identity key shared by every CmdbDAO collection (the section template collection has no
# domain-specific key enum of its own)
PUBLIC_ID_FIELD: str = 'public_id'

# Key of the CmdbType document array listing the names of the global templates a type uses;
# queried as a plain field on the types collection
GLOBAL_TEMPLATE_IDS_FIELD: str = 'global_template_ids'


def types_using_template_criteria(template_name: str) -> dict[str, str]:
    """
    Builds the criteria matching every CmdbType that CLAIMS a global section template

    The claim is the template's name in the type's ``global_template_ids``. Every consumer question -
    the propagation, the delete cascade and the usage count - asks it through this one builder, so
    "which types use this template" has a single definition

    Note what a claim does NOT prove: a type can list the name without carrying the section (see
    ``SectionTemplatesManager.get_global_template_usage_count`` and ``cleanup_global_section_templates``)

    Args:
        template_name (str): Name of the global section template

    Returns:
        dict[str, str]: The criteria to query the types collection with
    """
    return {GLOBAL_TEMPLATE_IDS_FIELD: template_name}


# -------------------------------------------------------------------------------------------------------------------- #
#                                            SectionTemplatesManager - CLASS                                           #
# -------------------------------------------------------------------------------------------------------------------- #
class SectionTemplatesManager(GenericManager):
    """
    Handles the interaction between the SectionTemplates API and the database, including the
    propagation of global section template changes onto consuming CmdbTypes and CmdbObjects

    The single-template CRUD is GenericManager's, under the names the routes call; each operation wraps only
    what its call raises - the BaseManager error and the model's declared errors - into the matching
    ``SectionTemplatesManager*Error``, so a programming error propagates as itself

    Extends: GenericManager
    """

    def __init__(self, dbm: MongoDatabaseManager, database: str | None = None) -> None:
        """
        Initializes the SectionTemplatesManager and its collaborator managers

        Composes a TypesManager and an ObjectsManager because global-template propagation has to
        read and mutate CmdbTypes and CmdbObjects alongside the template collection, plus a
        ReportsManager because removing a template's fields also invalidates the reports selecting
        or filtering on them

        Args:
            dbm (MongoDatabaseManager): Database connection
            database (str | None): Target database name; None selects the connection's default
        """
        self.types_manager = TypesManager(dbm, database)
        self.objects_manager = ObjectsManager(dbm, database)
        self.reports_manager = ReportsManager(dbm, database)

        super().__init__(dbm, CmdbSectionTemplate, SECTION_TEMPLATES_MANAGER_ERRORS, database)

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

    def insert_section_template(self, data: dict[str, Any], id_from_counter: bool = False) -> int:
        """
        Inserts a new CmdbSectionTemplate

        The data is built into the model first, so only the model's own keys are stored. A missing required key
        is the caller's programming error and propagates as the model's RequiredInitKeyNotFoundError: the route
        has already refused such a body

        Args:
            data (dict[str, Any]): Initialisation data for the CmdbSectionTemplate, public_id included
            id_from_counter (bool): The public_id was reserved from the counter (``get_new_*``) - not raised again.
                Defaults to False

        Raises:
            SectionTemplatesManagerInsertError: If the write fails (BaseManagerInsertError) or the template cannot
                be serialised; a programming error propagates unwrapped

        Returns:
            int: public_id of the new CmdbSectionTemplate
        """
        return self.insert_item(CmdbSectionTemplate(**data), id_from_counter=id_from_counter)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

    def iterate(self,
                builder_params: BuilderParameters,
                user: CmdbUser | None = None,
                permission: AccessControlPermission | None = None) -> IterationResult[CmdbSectionTemplate]:
        """
        Performs an aggregation on the database

        Args:
            builder_params (BuilderParameters): Contains input to identify the target of action
            user (CmdbUser | None): User requesting this action. Defaults to None
            permission (AccessControlPermission | None): Permission to check for the user. Defaults to None

        Raises:
            SectionTemplatesManagerIterationError: If the read fails (BaseManagerIterationError) or a stored
                template does not fit the model; a programming error propagates unwrapped

        Returns:
            IterationResult[CmdbSectionTemplate]: Result which matches the BuilderParameters
        """
        return self.iterate_items(builder_params, user, permission)


    def get_section_templates_by(self, criteria: dict[str, Any]) -> list[CmdbSectionTemplate]:
        """
        Retrieves every CmdbSectionTemplate matching the criteria, without counting them

        The read for a caller that needs the templates themselves and no page or total - ``iterate`` would run a
        count aggregation alongside, which such a caller never reads

        Args:
            criteria (dict[str, Any]): The filter the returned templates must match

        Raises:
            SectionTemplatesManagerIterationError: If the read fails (BaseManagerGetError) or a stored template
                does not fit the model; a programming error propagates unwrapped

        Returns:
            list[CmdbSectionTemplate]: The matching templates, in public_id order
        """
        try:
            documents: list[dict[str, Any]] = self.find(
                criteria=criteria,
                sort=[(PUBLIC_ID_FIELD, CmdbSectionTemplate.DAO_ASCENDING)],
            )

            return [CmdbSectionTemplate.from_data(document) for document in documents]
        except (BaseManagerGetError, *self._model_errors()) as err:
            LOGGER.error("[get_section_templates_by] Exception: %s. Type: %s", err, type(err))
            raise self.exceptions['iterate'](err) from err


    def get_section_template(self, public_id: int) -> CmdbSectionTemplate | None:
        """
        Retrieves a CmdbSectionTemplate from the database with the given public_id

        Args:
            public_id (int): public_id of the CmdbSectionTemplate which should be retrieved

        Raises:
            SectionTemplatesManagerGetError: If the read fails (BaseManagerGetError) or the stored template does
                not fit the model; a programming error propagates unwrapped

        Returns:
            CmdbSectionTemplate | None: The requested CmdbSectionTemplate, or None when it does not exist
        """
        return self.get_item(public_id)


    def get_section_template_by_name(self, name: str) -> CmdbSectionTemplate | None:
        """
        Retrieves the CmdbSectionTemplate carrying this name

        Args:
            name (str): The template name, matched exactly

        Raises:
            SectionTemplatesManagerGetError: If the read fails (BaseManagerGetError) or the stored template does
                not fit the model; a programming error propagates unwrapped

        Returns:
            CmdbSectionTemplate | None: The template, or None when no template carries the name
        """
        try:
            document: dict[str, Any] | None = self.get_one_by({SectionTemplateKey.NAME.value: name})

            return CmdbSectionTemplate.from_data(document) if document else None
        except (BaseManagerGetError, *self._model_errors()) as err:
            LOGGER.error("[get_section_template_by_name] Exception: %s. Type: %s", err, type(err))
            raise SectionTemplatesManagerGetError(err) from err


    def get_new_section_template_public_id(self) -> int:
        """
        Reserves the next public_id of the section template collection

        Raises:
            SectionTemplatesManagerGetError: If the counter could not be read (BaseManagerGetError); a programming
                error propagates unwrapped

        Returns:
            int: The reserved public_id
        """
        try:
            return self.get_next_public_id(inc_id=True)
        except BaseManagerGetError as err:
            LOGGER.error("[get_new_section_template_public_id] Exception: %s. Type: %s", err, type(err))
            raise SectionTemplatesManagerGetError(err) from err


    def get_global_template_usage_count(self, template_name: str, is_global: bool) -> dict[str, int | bool]:
        """
        Counts the types and objects a (global) CmdbSectionTemplate would affect

        The counts drive the "this action affects N types and M objects" warning the frontend shows
        before a template is deleted, so both numbers answer one question: **what would the delete
        cascade touch?**

        * ``types`` counts every type that CLAIMS the template in ``global_template_ids``, because
          ``cleanup_global_section_templates`` visits exactly that set - it drops the claim even from
          a type that no longer carries the section
        * ``objects`` counts only the objects of the types that actually CARRY the section. A type
          can claim a template without carrying it (the inconsistency the propagation logs a warning
          about), and the cascade removes nothing from such a type's objects - counting them would
          overstate the damage the user is being warned about
        * ``is_global`` makes a zero readable. A non-global template is never propagated and reports
          no usage at all; without this key that zero is indistinguishable from "global and unused",
          which is the question the frontend asks before offering the delete

        **The object count is deliberately NOT scoped by the caller's access rules.** It answers what the
        deletion would change, not what the caller may read, and a scoped number would understate the impact of an
        administrative action. The route is guarded by the sectionTemplate VIEW right and
        ``ApiLevel.ADMIN``

        Args:
            template_name (str): Name of the CmdbSectionTemplate
            is_global (bool): Whether the CmdbSectionTemplate is global

        Raises:
            SectionTemplatesManagerGetError: If the consuming types (TypesManagerGetError) or their objects
                (BaseManagerGetError) could not be read; a programming error propagates unwrapped

        Returns:
            dict[str, int | bool]: {'types': <count>, 'objects': <count>, 'is_global': <bool>}
        """
        counts: dict[str, int | bool] = {
            SectionTemplateUsageKey.TYPES.value: 0,
            SectionTemplateUsageKey.OBJECTS.value: 0,
            SectionTemplateUsageKey.IS_GLOBAL.value: is_global,
        }

        if not is_global:
            return counts

        try:
            consuming_types: list[CmdbType] = self.get_types_using_template(template_name)
        except TypesManagerGetError as err:
            LOGGER.error("[get_global_template_usage_count] Exception: %s. Type: %s", err, type(err))
            raise SectionTemplatesManagerGetError(err) from err

        if not consuming_types:
            return counts

        counts[SectionTemplateUsageKey.TYPES.value] = len(consuming_types)

        # Only a type that carries the section has objects the cascade would change; a claim-only
        # type loses its reference and nothing else
        carrying_type_ids: list[int] = [
            a_type.public_id for a_type in consuming_types if a_type.get_section(template_name)
        ]

        if not carrying_type_ids:
            return counts

        try:
            counts[SectionTemplateUsageKey.OBJECTS.value] = self.objects_manager.count_documents(
                {CmdbObjectKey.TYPE_ID.value: {"$in": carrying_type_ids}},
            )
        except BaseManagerGetError as err:
            LOGGER.error("[get_global_template_usage_count] Exception: %s. Type: %s", err, type(err))
            raise SectionTemplatesManagerGetError(err) from err

        return counts

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

    def update_section_template(
        self,
        public_id: int,
        updated_section_template: CmdbSectionTemplate | dict[str, Any]
    ) -> None:
        """
        Persists changes to a single CmdbSectionTemplate document

        Does not propagate the change to consuming types/objects - the caller runs
        ``handle_section_template_changes`` for that

        Args:
            public_id (int): public_id of the CmdbSectionTemplate to update
            updated_section_template (CmdbSectionTemplate | dict[str, Any]): New template state,
                either a model instance or its json/dict form

        Raises:
            SectionTemplatesManagerUpdateError: If the write fails (BaseManagerUpdateError) or the template cannot
                be serialised; a programming error propagates unwrapped
        """
        self.update_item(public_id, updated_section_template)

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

    def delete_section_template(self, public_id: int) -> bool:
        """
        Deletes a single CmdbSectionTemplate document by public_id

        Only removes the template document itself; stripping the template from consuming types
        and objects is done separately via ``cleanup_global_section_templates``

        Args:
            public_id (int): public_id of the CmdbSectionTemplate to delete

        Raises:
            SectionTemplatesManagerDeleteError: If the delete fails (BaseManagerDeleteError); a programming error
                propagates unwrapped

        Returns:
            bool: True when a document was deleted
        """
        return self.delete_item(public_id)

# -------------------------------------------------------------------------------------------------------------------- #
#                                            GLOBAL TEMPLATE PROPAGATION                                               #
# -------------------------------------------------------------------------------------------------------------------- #

    def handle_section_template_changes(
        self,
        new_params: dict[str, Any],
        current_template: CmdbSectionTemplate
    ) -> dict[str, list[int]]:
        """
        Propagates a global section template change to every CmdbType that uses it

        No-ops for non-global templates and for payloads without a template name. The label and
        field-set diffs are computed once, then applied per consuming type via
        ``_apply_template_changes_to_type``

        A type can list the template in ``global_template_ids`` without carrying its section, and
        the change cannot be applied to such a type. The two groups are reported separately so a
        caller can tell a complete propagation from a partial one - the write itself never fails
        over it, since the remaining types are still to be updated

        Args:
            new_params (dict[str, Any]): The new values for the section template (the update payload)
            current_template (CmdbSectionTemplate): The pre-update template state

        Returns:
            dict[str, list[int]]: {'applied': [type ids changed], 'skipped': [type ids without the
                section]}; both empty when nothing was propagated
        """
        result: dict[str, list[int]] = {'applied': [], 'skipped': []}

        if not current_template.is_global:
            return result

        template_name: Any = new_params.get('name')

        if not template_name:
            return result

        current_params: dict[str, Any] = CmdbSectionTemplate.to_json(current_template)
        new_section_label: str = self.get_section_label_diff(new_params, current_params)
        field_diffs: dict[str, Any] = self.get_fields_diff(new_params, current_params)

        for a_type in self.get_types_using_template(template_name):
            applied: bool = self._apply_template_changes_to_type(
                a_type, new_params, field_diffs, new_section_label, current_template,
            )
            result['applied' if applied else 'skipped'].append(a_type.public_id)

        if result['skipped']:
            LOGGER.warning(
                "[handle_section_template_changes] Template '%s' was applied to %s of %s types, "
                "the section is missing on types %s",
                template_name, len(result['applied']),
                len(result['applied']) + len(result['skipped']), result['skipped'],
            )

        return result


    def _apply_template_changes_to_type(
        self,
        a_type: CmdbType,
        new_params: dict[str, Any],
        field_diffs: dict[str, Any],
        new_section_label: str,
        current_template: CmdbSectionTemplate,
    ) -> bool:
        """
        Applies one global template change to a single consuming CmdbType and its objects

        Updates the type's section label and field list, refreshes the field definitions on
        ``type.fields``, strips deleted fields from the summary, then materializes the diff on
        the type's CmdbObjects (deleted fields removed, added fields seeded with their default)
        and persists the type. A field the template kept under its name but gave another type is
        reset on every object - its default value, or None, and the new type (``build_field_kind_update``).
        When fields were deleted, the type's CmdbReports lose them too
        (``cleanup_global_section_reports``), after the type is written - the rule the template
        delete and the type-update route apply, which a direct ``update_type`` bypasses. Removing a
        condition on a removed field broadens its report: the condition could match nothing any more.
        The reports are read once per consuming type; a template change is a rare admin action, so
        one read across all types (regrouped per type for the query rebuild) is not worth it

        Args:
            a_type (CmdbType): The consuming type to update
            new_params (dict[str, Any]): The update payload (carries 'name', 'label', 'fields')
            field_diffs (dict[str, Any]): {'added': [field defs], 'deleted': [field names]}
            new_section_label (str): The changed section label, or '' when unchanged
            current_template (CmdbSectionTemplate): The pre-update template (for section type/name)

        Returns:
            bool: True when the type was changed, False when it does not carry the section
        """
        template_name: str = new_params['name']
        new_fields: list[dict[str, Any]] = new_params.get('fields', [])

        section: TypeFieldSection | TypeMultiDataSection | None = a_type.get_section(template_name)

        if not section:
            # The type lists the template in global_template_ids but no longer carries its section -
            # exactly the inconsistency this propagation exists to repair, so it is reported rather
            # than passed over in silence
            LOGGER.warning(
                "[_apply_template_changes_to_type] Type %s lists template '%s' but carries no such "
                "section - the change was not applied to it",
                a_type.public_id, template_name,
            )
            return False

        if new_section_label:
            section.label = new_section_label

        deleted: set[str] = set(field_diffs['deleted'])
        section_field_names: set[str] = {f[FieldKey.NAME] for f in new_fields}

        # Strip deleted fields from the type summary
        a_type.render_meta.summary.fields = [
            field_name
            for field_name in a_type.render_meta.summary.fields
            if field_name not in deleted
        ]

        # Replace the section's field-name list with the new set
        section.fields = [f[FieldKey.NAME] for f in new_fields]

        # No swap back into render_meta.sections is needed: get_section returns the entry ITSELF,
        # so the label and field-list assignments above have already changed the layout. The loop
        # reassigning sections[i] = section would put the same object back where it already was

        # A field the template kept but gave another type is reset on the objects once the type is written
        changed_kinds: list[str] = field_kind_changes(
            [f for f in a_type.fields if f[FieldKey.NAME] in section_field_names], new_fields,
        )

        # Refresh the section's field definitions on the type (drop old + deleted, add new)
        a_type.fields = [
            f for f in a_type.fields
            if f[FieldKey.NAME] not in deleted and f[FieldKey.NAME] not in section_field_names
        ]
        a_type.fields.extend(new_fields)

        # Materialize the diff on the type's objects
        self.cleanup_global_section_objects(
            a_type.public_id,
            field_diffs['deleted'],
            current_template.type,
            current_template.name,
        )
        self.set_new_global_template_fields(
            a_type.public_id,
            field_diffs['added'],
            current_template.type,
            current_template.name,
        )

        self.types_manager.update_type(a_type.public_id, a_type)

        if changed_kinds:
            self.objects_manager.apply_raw_updates([
                build_field_kind_update(a_type.public_id, a_type.fields, changed_kinds),
            ])

        if deleted:
            self.cleanup_global_section_reports(a_type, deleted)

        return True


    def get_section_label_diff(self, new_params: dict[str, Any], current_params: dict[str, Any]) -> str:
        """
        Returns the section label when it changed between the two template versions

        Args:
            new_params (dict[str, Any]): Changes to the current global section template
            current_params (dict[str, Any]): Current version of the global section template

        Returns:
            str: The new label when it changed, else an empty string
        """
        new_label: Any = new_params.get('label')

        return new_label if new_label != current_params.get('label') else ""


    def get_fields_diff(self, new_params: dict[str, Any], current_params: dict[str, Any]) -> dict[str, Any]:
        """
        Diffs the template field sets, reporting added field definitions and deleted field names

        Field-property changes on a field that exists in both versions need no separate handling:
        the consuming type's definitions are fully replaced from ``new_params`` by
        ``_apply_template_changes_to_type``

        Args:
            new_params (dict[str, Any]): The new version of the template
            current_params (dict[str, Any]): The current version of the template

        Returns:
            dict[str, Any]: {'added': list[field def], 'deleted': list[field name]}
        """
        new_fields = {f[FieldKey.NAME]: f for f in new_params.get('fields', [])}
        old_names = {f[FieldKey.NAME] for f in current_params.get('fields', [])}

        new_names = set(new_fields.keys())

        return {
            'added': [new_fields[name] for name in new_names - old_names],
            'deleted': list(old_names - new_names),
        }


    def get_types_using_template(self, template_name: str) -> list[CmdbType]:
        """
        Retrieves the types using the given global template

        Args:
            template_name (str): Name of the global template

        Raises:
            TypesManagerGetError: If the types could not be read

        Returns:
            list[CmdbType]: All types referencing the given global template
        """
        return self.types_manager.find_types(types_using_template_criteria(template_name))

# -------------------------------------------------------------------------------------------------------------------- #
#                                            OBJECT-LEVEL FIELD MUTATIONS                                              #
# -------------------------------------------------------------------------------------------------------------------- #

    def set_new_global_template_fields(
        self,
        type_id: int,
        new_fields: list[dict[str, Any]],
        section_type: str,
        section_name: str
    ) -> None:
        """
        Seeds newly added template fields onto the CmdbObjects of a type

        Every field - regardless of section kind - is added to the object's flat ``fields``
        array, which is the canonical field list the frontend renders from. An MDS section field
        is additionally added to each existing row's ``data`` so per-row values exist too. Each
        seeded entry takes the field definition's default value (the 'value' key)

        Args:
            type_id (int): public_id of the type whose objects should be seeded
            new_fields (list[dict[str, Any]]): The added field definitions
            section_type (str): The section kind (SectionType.SECTION / SectionType.MDS_SECTION)
            section_name (str): The section's name (the MDS section_id for MDS sections)

        Raises:
            ValueError: If new_fields is non-empty but not a list of dicts
        """
        if not new_fields:
            return

        if not isinstance(new_fields[0], dict):
            raise ValueError("new_fields must be list[dict]")

        self._add_flat_fields_to_objects(type_id, new_fields)

        if section_type == SectionType.MDS_SECTION:
            self._add_mds_fields_to_objects(type_id, new_fields, section_name)


    def _add_flat_fields_to_objects(self, type_id: int, new_fields: list[dict[str, Any]]) -> None:
        """
        Adds each new field to the flat ``fields`` array of the type's objects that lack it

        Used for every section kind - the flat ``fields`` array is the canonical field list the
        frontend reads, so MDS fields are recorded here too (their per-row values are seeded
        separately by ``_add_mds_fields_to_objects``). One server-side ``$push`` per field, scoped to
        objects whose ``fields`` array lacks that name, so no objects are materialised. The seeded
        value is the field definition's default

        Args:
            type_id (int): public_id of the type whose objects should gain the fields
            new_fields (list[dict[str, Any]]): The added field definitions
        """
        if not new_fields:
            return

        self.objects_manager.apply_raw_updates([
            build_add_field_update(type_id, build_field_entry(field_def)) for field_def in new_fields
        ])


    def _add_mds_fields_to_objects(
        self,
        type_id: int,
        new_fields: list[dict[str, Any]],
        section_name: str,
    ) -> None:
        """
        Adds each new MDS-section field to every existing row of the matching MDS section

        Only rows whose ``data`` lacks a field gain it (seeded with the field's default); rows
        and objects already carrying it are left untouched. Objects with the section but no rows
        get nothing, matching the per-row storage model. One server-side ``$push`` per field (no
        objects loaded) - see `objects_propagation_helper.build_add_mds_field_update`

        Args:
            type_id (int): public_id of the type whose objects should gain the fields
            new_fields (list[dict[str, Any]]): The added field definitions
            section_name (str): The MDS section_id to seed
        """
        if not new_fields:
            return

        self.objects_manager.apply_raw_updates([
            build_add_mds_field_update(type_id, section_name, build_field_entry(field_def))
            for field_def in new_fields
        ])


# -------------------------------------------------------------------------------------------------------------------- #
#                                                     CLEANUP                                                          #
# -------------------------------------------------------------------------------------------------------------------- #

    def cleanup_global_section_objects(
        self,
        type_id: int,
        section_field_names: list[str],
        section_type: str,
        section_name: str,
        delete_mode: bool = False
    ) -> None:
        """
        Removes the given section fields from the CmdbObjects of a type

        Always strips the named fields from the flat ``fields`` array (a no-op for objects that
        don't carry them). For an MDS section it additionally either drops the whole MDS section
        container (delete_mode) or removes just the named fields from every row

        Args:
            type_id (int): public_id of the type whose objects should be cleaned
            section_field_names (list[str]): Field names to remove
            section_type (str): The section kind (SectionType.SECTION / SectionType.MDS_SECTION)
            section_name (str): The section's name (the MDS section_id for MDS sections)
            delete_mode (bool): When True and the section is MDS, drop the whole section container
                instead of just its fields. Defaults to False
        """
        self.cleanup_section_fields(type_id, section_field_names)

        if section_type == SectionType.MDS_SECTION:
            if delete_mode:
                self.delete_mds_section_from_objects(type_id, section_name)
            else:
                self.cleanup_mds_fields(type_id, section_field_names, section_name)


    def cleanup_section_fields(self, type_id: int, section_field_names: list[str]) -> None:
        """
        Removes the named flat fields from every CmdbObject of a type via a single ``$pull``

        Args:
            type_id (int): public_id of the type whose objects should be cleaned
            section_field_names (list[str]): Field names to remove from the flat ``fields`` array
        """
        if not section_field_names:
            return

        self.objects_manager.apply_raw_updates([build_remove_fields_update(type_id, section_field_names)])


    def cleanup_mds_fields(self, type_id: int, section_field_names: list[str], section_name: str) -> None:
        """
        Removes the named fields from every row of an MDS section on a type's objects

        A single server-side ``$pull`` (no objects loaded), scoped via a positional array filter to
        the matching section; it drops every ``data`` entry across all rows whose name is in
        ``section_field_names`` - see `objects_propagation_helper.build_remove_mds_fields_update`

        Args:
            type_id (int): public_id of the type whose objects should be cleaned
            section_field_names (list[str]): Field names to remove from each MDS row
            section_name (str): The MDS section_id to clean
        """
        if not section_field_names:
            return

        self.objects_manager.apply_raw_updates([
            build_remove_mds_fields_update(type_id, section_name, section_field_names),
        ])


    def delete_mds_section_from_objects(self, type_id: int, section_name: str) -> None:
        """
        Removes an entire multi-data-section container from all objects of a type

        Drops the whole section (all rows and their data), not just individual fields, via a
        single ``$pull`` on ``multi_data_sections``

        Args:
            type_id (int): public_id of the type whose objects should be cleaned
            section_name (str): The MDS section_id to remove
        """
        self.objects_manager.apply_raw_updates([build_remove_mds_section_update(type_id, section_name)])


    def cleanup_global_section_templates(self, template_name: str, delete_mode: bool = False) -> None:
        """
        Removes a global section template from every type that uses it, and from their objects

        For each consuming type: drops the template name from ``global_template_ids``, removes the
        section's field definitions from ``type.fields`` and the summary, removes the section from
        the layout, cleans the objects, strips the removed fields from the type's reports, and
        persists the type

        The report cleanup has to happen here rather than being left to the type-update route: this
        path rewrites the type through ``types_manager.update_type`` directly, so the route's
        ``realign_type_objects_if_fields_changed`` never runs and the reports would keep selecting and
        filtering on fields that no longer exist

        A type listing the template without carrying its section gets the reference dropped and
        persisted anyway - there is nothing to clean off its objects, but leaving the reference in
        place would keep pointing at a template that no longer exists

        Args:
            template_name (str): Name of the global section template
            delete_mode (bool): Forwarded to object cleanup; when True drops a whole MDS section
                container instead of just its fields. Defaults to False
        """
        for a_type in self.get_types_using_template(template_name):
            # The types come from a query ON global_template_ids, so the name is always in the list -
            # a membership check on this line could not be false
            a_type.global_template_ids.remove(template_name)

            type_template_section: TypeFieldSection | TypeMultiDataSection | None = a_type.get_section(template_name)

            if not type_template_section:
                LOGGER.warning(
                    "[cleanup_global_section_templates] Type %s lists template '%s' but carries no "
                    "such section - only the template reference was removed",
                    a_type.public_id, template_name,
                )
                self.types_manager.update_type(a_type.public_id, a_type)
                continue

            template_field_names: set[str] = set(type_template_section.get_fields())

            a_type.fields = [
                field for field in a_type.fields
                if field[FieldKey.NAME] not in template_field_names
            ]

            a_type.render_meta.summary.fields = [
                field_name for field_name in a_type.render_meta.summary.fields
                if field_name not in template_field_names
            ]

            a_type.render_meta.sections = [
                section for section in a_type.render_meta.sections
                if section.name != template_name
            ]

            self.cleanup_global_section_objects(
                a_type.public_id,
                list(template_field_names),
                type_template_section.type,
                template_name,
                delete_mode,
            )

            self.cleanup_global_section_reports(a_type, template_field_names)

            self.types_manager.update_type(a_type.public_id, a_type)


    def cleanup_global_section_reports(self, a_type: CmdbType, removed_field_names: set[str]) -> None:
        """
        Strips a removed section's fields from the reports of one CmdbType

        Reads the type's reports out of the report collection and hands them to the ReportsManager,
        which drops the field names from every report's selected fields and conditions and rebuilds
        the stored query. The type instance passed in is the already-cleaned one, which is what the
        query rebuild needs

        Args:
            a_type (CmdbType): The CmdbType whose reports should be cleaned
            removed_field_names (set[str]): Field names removed from the type
        """
        reports_for_type: list[dict[str, Any]] = self.objects_manager.get_many_from_other_collection(
            CmdbReport.COLLECTION,
            criteria={ReportKey.TYPE_ID.value: a_type.public_id},
        )

        self.reports_manager.strip_removed_fields_from_reports(reports_for_type, removed_field_names, a_type)


    def cleanup_global_section_from_type(
        self,
        type_id: int,
        template_name: str,
        expected_field_names: list[str] | None = None,
        expected_section_type: str | None = None,
    ) -> None:
        """
        Removes a global section template from a specific type and cleans up all related data

        Looks the template's section up on the type to discover which fields it contributed and
        what kind of section it is. When the caller has already wiped the section from the type
        (e.g. via a blind update_type that persisted the frontend's payload before invoking this
        cleanup), it can pass 'expected_field_names' and 'expected_section_type' as a pre-update
        snapshot so cleanup can still strip the orphaned field definitions from type.fields /
        type.render_meta.summary.fields and remove the matching values from the type's CmdbObjects

        Idempotent: silently no-ops when the type does not exist, when the section is missing AND
        no hints were supplied, or when nothing on the type matches the field names to remove

        Args:
            type_id (int): public_id of the type
            template_name (str): Name of the global section template
            expected_field_names (list[str] | None): Field names the template contributed,
                captured from the pre-update snapshot. Required when the section has already been
                removed from the type. Defaults to None
            expected_section_type (str | None): The section's 'type' string ('section' or
                'multi-data-section'), captured from the same snapshot. Required alongside
                'expected_field_names' so cleanup routes correctly. Defaults to None
        """
        # --- 1. Load type ---
        a_type: CmdbType = self.types_manager.get_type_instance(type_id)

        if not a_type:
            return

        # --- 2. Resolve field names and section type (from the type if still present,
        #        otherwise from the caller-supplied snapshot) ---
        type_template_section: TypeFieldSection | TypeMultiDataSection | None = a_type.get_section(template_name)

        if type_template_section is not None:
            template_field_names: list[str] = type_template_section.get_fields()
            section_type: str = type_template_section.type
        elif expected_field_names is not None and expected_section_type is not None:
            template_field_names = expected_field_names
            section_type = expected_section_type
        else:
            return

        # --- 3. Clean type schema ---
        a_type.global_template_ids = [
            tid for tid in (a_type.global_template_ids or [])
            if tid != template_name
        ]

        a_type.fields = [
            field for field in a_type.fields
            if field[FieldKey.NAME] not in template_field_names
        ]

        a_type.render_meta.summary.fields = [
            field_name for field_name in a_type.render_meta.summary.fields
            if field_name not in template_field_names
        ]

        a_type.render_meta.sections = [
            section for section in a_type.render_meta.sections
            if section.name != template_name
        ]

        # --- 4. Persist updated type ---
        self.types_manager.update_type(a_type.public_id, a_type)

        # --- 5. Clean objects (flat + MDS) ---
        self.delete_global_section_from_objects(
            a_type.public_id,
            template_field_names,
            section_type,
            template_name,
        )


    def delete_global_section_from_objects(
        self,
        type_id: int,
        section_field_names: list[str],
        section_type: str,
        section_name: str
    ) -> None:
        """
        Removes a global section template's fields from the objects of a type

        Strips the named fields from the flat ``fields`` array; for an MDS section it then drops
        the whole MDS section container as well

        Args:
            type_id (int): public_id of the type whose objects should be cleaned
            section_field_names (list[str]): Field names belonging to the section
            section_type (str): The section kind (SectionType.SECTION / SectionType.MDS_SECTION)
            section_name (str): The section's name (used for MDS container removal)
        """
        # --- 1. Remove flat fields from objects ---
        if section_field_names:
            self.cleanup_section_fields(type_id, section_field_names)

        # --- 2. Remove MDS section completely (if applicable) ---
        if section_type == SectionType.MDS_SECTION:
            self.delete_mds_section_from_objects(type_id, section_name)
