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
Implementation of CmdbMultiRender

Turns stored CmdbObjects into the RenderResults the UI, the search, the exporters and DocAPI all read.
A render merges an object's stored values into its CmdbType's field definitions, groups them by the
type's sections, resolves references and builds the summary line.

Three things about this module decide how a change here behaves:

* **Rendering degrades, it does not fail - and says so.** A step that cannot be completed costs that
  piece of the result and nothing more: a reference that cannot be built, a reference section that
  cannot be resolved or a field that cannot be merged. Every such loss goes through ONE reporter,
  `RenderProblemLog.report` (`self.problems`), which does two things: it appends a `RenderProblemKey`
  entry to the object's `RenderResult.render_problems`, so a caller can tell a partial render from a
  complete one, and it logs a WARNING once per render rather than once per object. An empty
  `render_problems` means the render is complete. The cases a render handles by design are not
  problems and stay at DEBUG - see `RenderProblemCode`
* **A reference section chain is merged, never rendered, bounded by `level`.** A reference section may
  point at another type's reference section: the pulled-in field is then that type's own section field,
  and `_merge_nested_reference_section` resolves it with the DECLARING type's section definition and the
  referenced object's values - the same `_merge_reference_section` one level down, so the nested field
  carries the same `references` block the frontend draws. `result(level=DEFAULT_RENDER_LEVEL)` is the
  default depth; each hop decrements it and the hop that would reach `level == 0` answers the field
  without its block. A reference cycle therefore terminates by depth rather than by cycle detection.
  Everything a chain needs is loaded before the render starts (`ReferencePrefetch`), so the merge reads
  nothing: an object that is not cached - unreadable, gone or past the depth - renders like an unset one
* **A referenced object is read through the render user's access rules.** The render's `ReferenceReadScope`
  narrows the prefetch: an object the user may not view is never loaded, so it is never cached
  and renders exactly like an UNSET reference - an empty `reference`, a reference section without
  values - and is no render problem: a marker would tell the caller that something is there. The stored
  id stays the field's `value`, because a client saves the whole object back and must not lose a
  reference it cannot see. The rendered objects themselves are the caller's choice and are read by the
  route, under its own check
* **An internal render judges nobody** (`internal=True`): every Type, field and reference, no `allowed_operations`
  or `field_access`, and no person pass - its person surfaces stay raw, for whoever reads the stored record. The
  render user only selects the tenant database. The object change log renders this way, and its reads mask it
* **The caches are live.** `objects_cache` / `types_cache` / `users_cache` are filled once, in the
  constructor; anything copied out of them (`get_field`, `get_summary`) must be copied before it is
  mutated, which is why several methods build a `dict(...)` first

Every key this module writes is named by the enum that OWNS it, never by a literal: `FieldKey` for a
field definition's own keys, `RenderedFieldKey` for the keys a render ADDS to a field (`reference`,
`references`, `default`), `TypeReferenceKey` for what sits inside `reference`,
`RenderedReferenceSectionKey` for what sits inside `references`, and `RenderObjectInfoKey` /
`RenderTypeInfoKey` for the two blocks of a RenderResult.

A section kind this version does not know is **rendered, not dropped**. `TypeRenderMeta.SECTION_CLASSES`
answers an unrecognised `type` with a `TypeFieldSection` that keeps its original kind string, so a Type
saved by a newer version stays readable; `_merge_fields_value` follows that policy - anything that is
not a reference section and carries a `fields` list is merged as a plain section, and
`_accept_unknown_section` logs what it did. An `elif` chain ending in nothing would leave a section
class outside the three contributing no fields with no log and no marker. On the WRITE side the
schema is strict instead: `render_meta.sections.type` only accepts a `SectionType` member.

There is exactly ONE producer per payload. A reference expansion is always a serialised
`TypeReference` built by `_merge_references` - `_build_reference_expansion` delegates to it rather
than assembling a shape of its own - so the seven keys the frontend, the human-readable exporter and
the search matcher read are the same whichever render path filled them. The one deliberate exception
is a LOCATION field, whose expansion is a placeholder (`_build_location_reference`,
`RenderedLocationReferenceKey`) because nothing resolves a location here
"""
from logging import ERROR, Logger, getLogger
from typing import Any
from copy import deepcopy

from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager import (
    ObjectsManager,
    UsersManager,
    TypesManager,
    SettingsManager,
)

from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import (
    CmdbType,
    DEFAULT_PORT_SECTION_INDEX,
    TypeReference,
    TypeExternalLink,
    TypeFieldSection,
    TypeReferenceSection,
    TypeMultiDataSection,
)
from cmdb.models.type_model.type_section import TypeSection
from cmdb.models.type_model.section_key_enum import SectionKey
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.type_reference_key_enum import TypeReferenceKey
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.utils import coerce_mongo_datetime
from cmdb.framework.access_engine import (
    ObjectReach,
    allowed_operation_values,
    object_render_access,
    object_reach,
    warm_scope_blocks,
)
from cmdb.models.access_model import ScopeOperation
from cmdb.framework.rendering.render_constants import (
    ANONYMOUS_NAME,
    DEFAULT_RENDER_LEVEL,
    EXTERNAL_LINK_OBJECT_ID_FIELD,
    RenderProblemCode,
    RenderedFieldKey,
    RenderedLocationReferenceKey,
    RenderedReferenceSectionKey,
    RenderObjectInfoKey,
    RenderTypeInfoKey,
)
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.framework.person_sync.sync_settings import read_sync_settings
from cmdb.framework.ipam.reference_disclosure import HiddenObjects, hidden_types_of
from cmdb.framework.person_selector.selector_render import (
    apply_person_selector_reference,
    apply_person_selector_render,
)
from cmdb.framework.person_selector.selector_surfaces import (
    mark_link_person_ids,
    mark_reference_line,
    summary_value,
)
from cmdb.framework.person_selector.selector_values import selector_fields
from cmdb.framework.rendering.summary_line import default_summary_line, join_summary_line
from cmdb.framework.rendering.render_lookups import RenderLookups
from cmdb.framework.rendering.render_problem_log import RenderProblemLog
from cmdb.framework.rendering.reference_prefetch import ReferencePrefetch
from cmdb.framework.rendering.reference_read_scope import ReferenceReadScope

from cmdb.errors.models.cmdb_type import CmdbTypeFieldNotFoundError, CmdbTypeReferenceLineFillError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                                CmdbMultiRender - CLASS                                               #
# -------------------------------------------------------------------------------------------------------------------- #
class CmdbMultiRender:
    """
    Responsible for rendering multiple CmdbObjects and type data into a specified format
    """
    def __init__(
        self,
        to_render_objects: list[CmdbObject],
        render_user: CmdbUser,
        ref_render: bool = False,
        shared_lookups: RenderLookups | None = None,
        *,
        internal: bool = False,
    ) -> None:
        """
        Initializes CmdbMultiRender

        Loads, once, everything the render will read: the objects the rendered ones reference and the
        reference-section chains behind them (through the render user's access rules), their types and the
        users the objects name. Given ``shared_lookups``, the type and user caches ARE those lookups: the
        render reads only the ids they do not hold yet and adds what it reads, for the next render of the
        request. The referenced objects are never shared

        Args:
            to_render_objects (list[CmdbObject]): All CmdbObjects which should be rendered
            render_user (CmdbUser): The user who is requesting the render
            ref_render (bool, optional): Flag to enable reference rendering. Defaults to False
            shared_lookups (RenderLookups | None): The types and users earlier renders of the request read,
                extended in place. Defaults to None (this render's own caches)
            internal (bool): Render as an internal caller (no access judged; the render user selects the database).
                It shares the lookups of the request's internal renders (``for_internal_renders``). Defaults to False
        """
        self.to_render_objects: list[CmdbObject] = to_render_objects
        self.render_user: CmdbUser = render_user
        # Whose access the render judges - None for an internal render, which no access rule applies to
        self.internal: bool = internal
        self.access_user: CmdbUser | None = None if internal else render_user

        shared_lookups = shared_lookups.for_internal_renders() if internal and shared_lookups else shared_lookups

        self.objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, self.render_user)
        self.types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, self.render_user)
        self.users_manager: UsersManager = ManagerProvider.get_manager(ManagerType.USERS, self.render_user)

        self.ref_render: bool = ref_render

        self.objects_cache: dict[int, CmdbObject] = {}
        self.types_cache: dict[int, CmdbType] = shared_lookups.types if shared_lookups is not None else {}
        # The Types this render loaded and left out because its user may not read them (``_readable_types``)
        self.hidden_type_ids: set[int] = set()
        self.users_cache: dict[int, CmdbUser] = shared_lookups.users if shared_lookups is not None else {}
        # The person selections only where the request shares them (``RenderLookups.selections``)
        self.selections_cache: dict[int, dict[str, Any] | None] | None = (
            shared_lookups.selections if shared_lookups is not None else None)

        # What each object's render lost. The constructor already reports into it - the referenced
        # objects are loaded here
        self.problems: RenderProblemLog = RenderProblemLog(LOGGER)

        # What the access user may read among the referenced objects; the constructor already loads through it
        self.read_scope: ReferenceReadScope = ReferenceReadScope(self.access_user)

        # The group sync's switch, read at the first synced object rendered - never for a render without one
        self.group_sync_active: bool | None = None

        self.objects_cache.update(self.get_all_linked_objects())
        self.types_cache.update(self.get_all_linked_types())
        self.users_cache.update(self.get_all_linked_users())


    def result(
        self,
        level: int = DEFAULT_RENDER_LEVEL,
        single_object: bool = False,
    ) -> list[RenderResult] | RenderResult | None:
        """
        Renders every object in ``to_render_objects`` into a RenderResult

        Objects whose type is missing from the cache are skipped. Each result bundles the object and
        type information, the merged (and, when ``ref_render`` is set, reference-resolved) fields, the
        type sections, the summaries/summary line, the external links and the multi-data-sections. The
        per-result values are deep-copied so the shared type/object caches are never mutated by callers.
        Whatever the render of an object lost is listed in its ``render_problems``. Last, every surface showing a
        person selection - selectors, summaries, reference lines, links - keeps only what the render user may read
        (``apply_person_selector_render``, one pass for all results) - not in an internal render, which leaves them raw

        Args:
            level (int): Reference-resolution depth for nested references. Defaults to DEFAULT_RENDER_LEVEL
            single_object (bool): When True return the first RenderResult instead of a list

        Returns:
            list[RenderResult] | RenderResult | None: The rendered result(s); when ``single_object`` is
            set, the single RenderResult, or None when nothing rendered (e.g. the object's type is missing)
        """
        render_results: list[RenderResult] = []
        rendered_types: list[CmdbType] = []
        # The page's scope blocks computed at once - each object's judgement below reads none of its own
        documents: list[dict[str, Any]] = [CmdbObject.to_json(obj) for obj in self.to_render_objects]
        if self.access_user is not None:
            warm_scope_blocks(self.access_user, documents)

        for obj, document in zip(self.to_render_objects, documents, strict=True):
            obj_type: CmdbType | None = self.types_cache.get(obj.get_type_id())

            if not obj_type:
                LOGGER.error("[render] Type for Object with type_id:%s not found!", obj.get_type_id())
                continue

            with self.problems.rendering(obj.public_id):
                result = RenderResult()
                # object/type information build fresh dicts of immutable values; fields are freshly copied
                # during merge (copy-on-write off the cache), so none of these need an extra deep copy
                result.object_information = self._generate_object_information(obj)
                result.type_information = self._generate_type_information(obj_type)
                # The object's own operations and per field write / read / system; an internal render judges nobody
                if self.access_user is not None:
                    operations, field_access = object_render_access(self.access_user, document,
                                                                    obj_type.get_fields())
                    result.type_information[RenderTypeInfoKey.ALLOWED_OPERATIONS.value] = operations
                    result.type_information[RenderTypeInfoKey.FIELD_ACCESS.value] = field_access
                result.fields = self._set_fields(obj, obj_type, level)
                # sections/externals/mds still serialise structures that share lists with the cache/object
                result.sections = deepcopy(self._get_type_sections(obj_type))
                result = self._set_summaries(result, obj, obj_type)
                result.externals = deepcopy(self._set_externals(obj, obj_type))
                result.multi_data_sections = deepcopy(obj.multi_data_sections)
                result.render_problems = self.problems.problems_for(obj.public_id)

            render_results.append(result)
            rendered_types.append(obj_type)

        if not self.internal:
            apply_person_selector_render(list(zip(render_results, rendered_types)), self.objects_manager,
                                         self.types_manager, self._hidden_objects(), self.selections_cache)

        if single_object:
            return render_results[0] if render_results else None

        return render_results


    def _generate_object_information(self, obj: CmdbObject) -> dict[str, Any]:
        """
        Generate object-specific information for rendering using cached users.

        A synced object also carries its ``system_ref`` and whether the group sync is on - the screens lock what user
        management owns from both; any other object has neither key, as in its stored form.

        Args:
            obj (CmdbObject): The object to generate info for.

        Returns:
            dict[str, Any]: Object information dictionary
        """
        object_info: dict[str, Any] = {
            RenderObjectInfoKey.OBJECT_ID.value: obj.public_id,
            RenderObjectInfoKey.CREATION_TIME.value: obj.creation_time,
            RenderObjectInfoKey.LAST_EDIT_TIME.value: obj.last_edit_time,
            RenderObjectInfoKey.AUTHOR_ID.value: obj.author_id,
            RenderObjectInfoKey.AUTHOR_NAME.value: self.get_user_name(obj.author_id),
            RenderObjectInfoKey.EDITOR_ID.value: obj.editor_id,
            RenderObjectInfoKey.EDITOR_NAME.value: self.get_user_name(obj.editor_id, True),
            RenderObjectInfoKey.ACTIVE.value: obj.active,
            RenderObjectInfoKey.VERSION.value: obj.version,
            RenderObjectInfoKey.SPECIAL_TYPE.value: obj.special_type,
        }

        if obj.system_ref is not None:
            object_info[RenderObjectInfoKey.SYSTEM_REF.value] = obj.system_ref
            object_info[RenderObjectInfoKey.GROUP_SYNC_ACTIVE.value] = self._read_group_sync_active()

        return object_info


    def _read_group_sync_active(self) -> bool:
        """
        Whether the user group sync is switched on - read once per render, at the first synced object

        Returns:
            bool: The stored switch; False when the sync settings were never written
        """
        if self.group_sync_active is None:
            settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, self.render_user)
            self.group_sync_active = read_sync_settings(settings_manager).groups.active

        return self.group_sync_active


    def _generate_type_information(self, type_instance: CmdbType) -> dict[str, Any]:
        """
        Generate type-specific information for rendering using cached types and users.

        The keys are named by `RenderTypeInfoKey`, which also documents what the block deliberately
        does and does not carry

        Args:
            type_instance (CmdbType): The CmdbType of the rendered object

        Returns:
            dict[str, Any]: Type information dictionary
        """
        # --- Ensure icon exists ---
        try:
            icon = type_instance.render_meta.icon
        except (AttributeError, KeyError):
            icon = ""

        # --- Build type information dictionary ---
        # A CURATED selection, not a dump of the CmdbType: a flag added to the model does not appear
        # here on its own, it has to be added deliberately
        type_info: dict[str, Any] = {
            RenderTypeInfoKey.TYPE_ID.value: type_instance.public_id,
            RenderTypeInfoKey.TYPE_NAME.value: type_instance.name,
            RenderTypeInfoKey.TYPE_LABEL.value: type_instance.label,
            RenderTypeInfoKey.CREATION_TIME.value: type_instance.creation_time,
            RenderTypeInfoKey.AUTHOR_ID.value: type_instance.author_id,
            RenderTypeInfoKey.AUTHOR_NAME.value: self.get_user_name(type_instance.author_id),
            RenderTypeInfoKey.ICON.value: icon,
            RenderTypeInfoKey.ACTIVE.value: type_instance.active,
            RenderTypeInfoKey.VERSION.value: type_instance.version,
            **self._type_access_information(type_instance.public_id),
            # TYPE-level presentation state a client needs while rendering an object: whether the
            # object may be picked as a location parent, whether it may carry ports (which is what
            # decides if the ports panel renders at all) and, when it does, where that panel sits
            # among the type's sections. Read with getattr-style defaults so a CmdbType built from a
            # document predating any of them renders instead of raising
            RenderTypeInfoKey.SELECTABLE_AS_PARENT.value: bool(
                getattr(type_instance, TypeSchemaKey.SELECTABLE_AS_PARENT.value, False),
            ),
            RenderTypeInfoKey.USES_PORTS.value: bool(
                getattr(type_instance, TypeSchemaKey.USES_PORTS.value, False),
            ),
            RenderTypeInfoKey.PORT_SECTION_INDEX.value: getattr(
                type_instance, TypeSchemaKey.PORT_SECTION_INDEX.value, DEFAULT_PORT_SECTION_INDEX,
            ),
        }

        return type_info


    def _type_access_information(self, type_id: int) -> dict[str, Any]:
        """
        The Type-level ``allowed_operations`` and the empty ``field_access`` (answered per object) - none internally

        Args:
            type_id (int): The rendered object's Type

        Returns:
            dict[str, Any]: The two keys, or no key for an internal render
        """
        if self.access_user is None:
            return {}

        allowed: list[str] = allowed_operation_values(self.access_user, [type_id])[type_id]
        return {RenderTypeInfoKey.ALLOWED_OPERATIONS.value: allowed, RenderTypeInfoKey.FIELD_ACCESS.value: {}}


    def _hidden_objects(self) -> HiddenObjects:
        """The objects the person labels may not name - the access user's hidden ones, none for an internal render"""
        return hidden_types_of(self.access_user) if self.access_user is not None else HiddenObjects()


    def _get_type_sections(self, type_instance: CmdbType) -> list[dict[str, Any]]:
        """
        Serialise the type's render_meta sections for the render result

        Args:
            type_instance (CmdbType): The CmdbType whose sections should be serialised

        Returns:
            list[dict[str, Any]]: The sections of the type (empty list on error)
        """
        try:
            sections: list[dict[str, Any]] = [
                section.to_json(section) for section in type_instance.render_meta.sections
            ]
        except Exception as err:
            self.problems.report(
                RenderProblemCode.SECTIONS_UNREADABLE,
                "[_get_type_sections] The sections of Type ID:%s could not be serialised, rendering none: %s. "
                "Type: %s",
                type_instance.public_id, err, type(err).__name__,
                log_key=(type_instance.public_id,), log_level=ERROR,
            )
            sections = []

        return sections


    def _set_fields(
        self,
        object_instance: CmdbObject,
        type_instance: CmdbType,
        level: int
    ) -> list[dict[str, Any]]:
        """
        Build the merged field list for the render result

        Args:
            object_instance (CmdbObject): The object whose values are merged into the fields
            type_instance (CmdbType): The object's type, providing the field/section definitions
            level (int): The reference-resolution depth

        Returns:
            list[dict[str, Any]]: The merged fields
        """
        return self._merge_fields_value(object_instance, type_instance, level-1)


    def _set_externals(
        self,
        object_instance: CmdbObject,
        type_instance: CmdbType
    ) -> list[dict[str, Any]]:
        """
        Build the resolved external links for the render result

        For each external link defined on the type, collect the required field values from the object,
        fill the link href and serialise it. Links whose required values are missing are skipped - by
        design, a link cannot point anywhere without them - and a link that fails to fill is reported. A link
        filled from a person selector is marked with its ids; the person pass leaves it out when the reader may not
        see one of them (``mark_link_person_ids``)

        Args:
            object_instance (CmdbObject): The object providing the field values
            type_instance (CmdbType): The type defining the external links

        Returns:
            list[dict[str, Any]]: The resolved external links (empty when the type has none)
        """
        if not type_instance.has_externals():
            return []

        externals: list[dict[str, Any]] = []
        selectors: dict[str, dict[str, Any]] = selector_fields(type_instance.fields)

        # The links are walked as they are, not looked up again by name: a lookup by name answers the
        # FIRST link carrying it, so two links sharing a name would render the first one twice
        for ext in type_instance.get_externals():
            try:
                field_values = self._collect_field_values(ext, object_instance)
                if field_values is None:
                    continue

                # The link belongs to the CACHED CmdbType, shared by every object of this type in the
                # batch, so the filled href is taken as a value and the template is left untouched
                link: dict[str, Any] = {**TypeExternalLink.to_json(ext), 'href': ext.filled_href(field_values)}
                mark_link_person_ids(link, ext.fields, field_values, selectors)
                externals.append(link)

            except Exception as err:
                self.problems.report(
                    RenderProblemCode.EXTERNAL_LINK_FAILED,
                    "[_set_externals] External link '%s' of Type ID:%s could not be filled, leaving it out: %s. "
                    "Type: %s",
                    ext.name, type_instance.public_id, err, type(err).__name__,
                    external_link=ext.name, log_key=(type_instance.public_id,),
                )

        return externals


    def _set_summaries(
        self,
        render_result: RenderResult,
        object_instance: CmdbObject,
        type_instance: CmdbType
    ) -> RenderResult:
        """
        Sets the summaries and summary line for the render result

        Best-effort, like the rest of the render: anything raised while building the summary - most
        realistically `CmdbObject.get_value` refusing a field the object does not carry, which happens
        whenever a field is added to a type and put in its summary before existing objects are saved -
        drops the summaries entirely and falls back to '<type label> #<public_id>'. A summary naming a
        field that no longer exists on the TYPE does not reach here: `CmdbType.get_summary` skips it, so
        the remaining fields still render

        Args:
            render_result (RenderResult): The current render result object to update
            object_instance (CmdbObject): The object being rendered (for the default summary line)
            type_instance (CmdbType): The object's type, providing the summary field definitions

        Returns:
            RenderResult: Updated render result with summaries and summary line filled
        """
        default_line: str = default_summary_line(type_instance.label, object_instance.public_id)

        if not type_instance.has_summaries():
            render_result.summaries = []
            render_result.summary_line = default_line
            return render_result

        try:
            # Copy each summary field definition (get_summary() returns live cached field dicts) and fill
            # its value from the object, so the render never mutates the cached fields in place
            summary_list = []
            for item in type_instance.get_summary().fields:
                entry = dict(item)
                entry[FieldKey.VALUE] = object_instance.get_value(entry[FieldKey.NAME])
                summary_list.append(entry)

            render_result.summaries = summary_list

            render_result.summary_line = join_summary_line(summary_list, default_line)

        except Exception as err:
            LOGGER.debug("[_set_summaries] Falling back to default summary line: %s", err)
            render_result.summaries = []
            render_result.summary_line = default_line

        return render_result

# -------------------------------------------------- HELPER METHODS -------------------------------------------------- #

    def get_user_name(self, user_id: int | None = None, for_editor: bool = False) -> str | None:
        """
        Resolve a user's display name from the users cache

        Args:
            user_id (int | None): The user's public_id. Defaults to None
            for_editor (bool): When True a missing user_id yields None (no editor), otherwise the
                               anonymous placeholder name. Defaults to False

        Returns:
            str | None: The display name, the anonymous placeholder, or None for a missing editor
        """
        if not user_id:
            return None if for_editor else ANONYMOUS_NAME

        user: CmdbUser | None = self.users_cache.get(user_id)

        return user.get_display_name() if user else ANONYMOUS_NAME


    def get_all_linked_users(self) -> dict[int, CmdbUser]:
        """
        Collect the author/editor users of the rendered objects and the authors of their types, and
        return them as a single bulk lookup (one query) keyed by public_id

        Returns:
            dict[int, CmdbUser]: Lookup of user public_id -> CmdbUser (empty when none are referenced)
        """
        user_ids: set[int] = set()

        # Collect authors and editors from provided objects
        for obj in self.to_render_objects:
            if obj.author_id:
                user_ids.add(obj.author_id)
            if obj.editor_id:
                user_ids.add(obj.editor_id)

        # Collect all authors from the types
        for type_instance in self.types_cache.values():
            if type_instance.author_id:
                user_ids.add(type_instance.author_id)

        # Only fetch the users not already cached
        user_ids -= set(self.users_cache)

        if not user_ids:
            return {}

        linked_users: dict[int, CmdbUser] = self.users_manager.get_user_lookup(list(user_ids))

        return linked_users


    def get_all_linked_types(self) -> dict[int, CmdbType]:
        """
        Collect the types needed to render every object and return them as a bulk lookup by public_id

        Loads three groups in at most two queries: the rendered objects' own types, the types of every
        referenced object already in the cache, and the target type of every ref-section declared by
        those types. The ref-section target must be loaded even when no object is referenced yet (value
        None) - otherwise _merge_fields_value drops the ref-section field and the frontend hides the
        whole section. A reference-section chain is covered too: every object of a chain that is cached
        has its type loaded here, and the ref-section targets of THAT type with it; a section whose
        object is not cached is never merged, so its target type is not needed

        Returns:
            dict[int, CmdbType]: Lookup of type public_id -> CmdbType (empty when none are referenced)
        """
        type_ids: set[int] = set()

        for obj in self.to_render_objects:
            type_ids.add(obj.get_type_id())

        # types from referenced objects (objects_cache is populated before this runs in __init__)
        for obj in self.objects_cache.values():
            type_ids.add(obj.get_type_id())

        # Only fetch the types not already cached
        type_ids -= set(self.types_cache)

        linked_types: dict[int, CmdbType] = {}

        if type_ids:
            linked_types = self.types_manager.get_types_lookup(list(type_ids))

        # Every ref-section renders fields from a target type regardless of whether an object is
        # referenced, so that target must be cached too. Scan the loaded (and already cached) types
        # for their ref-section targets and bulk-fetch the ones still missing.
        known_types: dict[int, CmdbType] = {**self.types_cache, **linked_types}
        missing_ref_type_ids: set[int] = self._collect_ref_section_type_ids(list(known_types.values())) \
                                         - set(known_types)

        if missing_ref_type_ids:
            linked_types.update(self.types_manager.get_types_lookup(list(missing_ref_type_ids)))

        return self._readable_types(linked_types)


    def _readable_types(self, types: dict[int, CmdbType]) -> dict[int, CmdbType]:
        """
        Keeps the Type definitions the render user may read - a Type reached on some objects

        The rendered objects' ``type_id`` may come from a client stage (``$addFields`` assigning one), and a readable
        Type's reference section may target a hidden one: neither may bring a hidden Type's fields, sections or
        summaries into an answer. Left out here, an object claiming a hidden Type is not rendered (as one whose Type
        is gone) and a reference section targeting one renders without its definition. No read beyond the user's
        grants; a render without a user (an internal one) keeps every Type

        Args:
            types (dict[int, CmdbType]): The loaded Types, by public_id

        Raises:
            BaseManagerGetError: When the user's access rules could not be read

        Returns:
            dict[int, CmdbType]: The readable ones
        """
        if self.access_user is None or not types:
            return types

        reach: ObjectReach = object_reach(self.access_user, ScopeOperation.VIEW)
        self.hidden_type_ids.update(type_id for type_id in types if reach.hides_type(type_id))

        return {type_id: type_ for type_id, type_ in types.items() if type_id not in self.hidden_type_ids}


    @staticmethod
    def _collect_ref_section_type_ids(types: list[CmdbType]) -> set[int]:
        """
        Collect the reference target type_id of every ref-section declared by the given types

        Args:
            types (list[CmdbType]): The types whose render_meta sections should be scanned

        Returns:
            set[int]: The type_ids referenced by any ref-section (empty when there are none)
        """
        ref_type_ids: set[int] = set()

        for type_instance in types:
            for section in type_instance.render_meta.sections:
                if isinstance(section, TypeReferenceSection) and section.reference \
                        and section.reference.type_id is not None:
                    ref_type_ids.add(section.reference.type_id)

        return ref_type_ids


    def get_all_linked_objects(self) -> dict[int, CmdbObject]:
        """
        Collect every object the render will reference and return them as a lookup

        The rendered objects' own references plus the reference-section chains behind them, one query
        per hop - see ``ReferencePrefetch``. Only objects the access user may read are loaded (every one for an
        internal render). A load that fails is reported on every object that references anything, and the render
        continues without the expansions

        Returns:
            dict[int, CmdbObject]: Lookup of object_id -> CmdbObject (empty without ref_render)
        """
        if not self.ref_render:
            return {}

        return ReferencePrefetch(
            self.objects_manager, self.types_manager, self.objects_cache, self.problems, self.read_scope,
        ).load(self.to_render_objects)


    def _collect_field_values(
        self,
        ext: TypeExternalLink,
        obj: CmdbObject
    ) -> list[Any] | None:
        """
        Extracts the values an external link's placeholders are filled with

        A value the object does not have - an empty one, or a field it does not carry at all - means
        the link cannot point anywhere, so the link is skipped. That is by design and not a problem:
        it is what every object looks like until the field is filled in

        Args:
            ext (TypeExternalLink): The link whose placeholder fields are read
            obj (CmdbObject): The object providing the values

        Raises:
            ValueError: When the link has placeholders but names no fields to fill them from

        Returns:
            list[Any] | None: The values in placeholder order, or None when one of them is missing
        """
        if not ext.link_requires_fields():
            return []

        if not ext.has_fields():
            raise ValueError(f"No fields assigned to ExternalLink: {ext.name}")

        values: list[Any] = []

        for field_name in ext.fields:
            if field_name == EXTERNAL_LINK_OBJECT_ID_FIELD:
                value: Any = obj.public_id
            else:
                value = (self._stored_field(obj, field_name) or {}).get(FieldKey.VALUE)

            if value in (None, ''):
                LOGGER.debug(
                    "[_set_externals] Missing value for field '%s' in ExternalLink '%s'",
                    field_name,
                    ext.name
                )
                return None

            values.append(value)

        return values


    @staticmethod
    def _build_reference_summaries(
        ref_type: CmdbType,
        ref_object: CmdbObject,
        nested_summaries: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], list[str], str | None]:
        """
        Build the reference summaries, their string values and the nested summary line

        The summary fields are the type's configured nested summary fields when a nested summary is
        set, otherwise the type's default summary fields; each summary value is read from the
        referenced object - as text, a person field's raw, for the person pass to label (``summary_value``)

        Args:
            ref_type (CmdbType): The referenced object's type
            ref_object (CmdbObject): The referenced object providing the values
            nested_summaries (list[dict[str, Any]]): The field's configured nested summaries

        Returns:
            tuple[list[dict[str, Any]], list[str], str | None]: (summaries, summary values, summary line)
        """
        nested_summary_line: str | None = ref_type.get_nested_summary_line(nested_summaries)
        nested_summary_fields = nested_summaries

        try:
            nested_summary_fields = ref_type.get_nested_summary_fields(nested_summaries)
        except CmdbTypeFieldNotFoundError as error:
            LOGGER.warning('Summary setting refers to non-existent field(s), Error %s', error)

        summary_fields = nested_summary_fields \
            if (nested_summary_line or nested_summary_fields) else ref_type.get_summary().fields

        summaries: list[dict[str, Any]] = []
        summary_values: list[str] = []

        for field in summary_fields:
            ref_value = next(
                (x[FieldKey.VALUE] for x in ref_object.fields if x[FieldKey.NAME] == field[FieldKey.NAME]), ''
            )
            summaries.append({
                FieldKey.VALUE.value: summary_value(field, ref_value), FieldKey.TYPE.value: field.get(FieldKey.TYPE),
            })
            summary_values.append(str(ref_value))

        return summaries, summary_values, nested_summary_line


    def _merge_references(
        self,
        current_field: dict[str, Any],
        ref_object: CmdbObject | None = None,
    ) -> dict[str, Any]:
        """
        Merges reference data for a given field

        Resolves the referenced object/type from the caches and builds the reference summaries and
        line. Always returns a serialised TypeReference - an empty one when the field has no value,
        the reference is unresolved (an object the render user may not read is never cached, so it is
        unresolved too), or an error occurs

        Args:
            current_field (dict[str, Any]): The field to check and merge references for
            ref_object (CmdbObject | None): The referenced object when the caller already holds it;
                None looks it up in the objects cache

        Returns:
            dict[str, Any]: The serialised reference data (empty reference when nothing resolves)
        """
        reference = TypeReference.empty()

        # No value on the field - return an empty reference rather than None (callers expect a dict)
        if not current_field[FieldKey.VALUE]:
            return TypeReference.to_json(reference)

        if ref_object is None:
            ref_object = self.objects_cache.get(int(current_field[FieldKey.VALUE]))

        if not ref_object:
            return TypeReference.to_json(reference)

        try:
            ref_type: CmdbType | None = self.types_cache.get(ref_object.get_type_id())
            if not ref_type:
                return TypeReference.to_json(reference)

            nested_summaries = current_field.get(FieldKey.SUMMARIES, [])
            summaries, summary_values, nested_summary_line = self._build_reference_summaries(
                ref_type, ref_object, nested_summaries
            )

            reference.type_id = ref_type.get_public_id()
            reference.object_id = int(current_field[FieldKey.VALUE])
            reference.type_label = ref_type.label
            reference.icon = ref_type.get_icon()
            reference.prefix = ref_type.has_nested_prefix(nested_summaries)
            reference.summaries = summaries

            # Only evaluate a configured line: without one there is nothing to fill, the summary FIELDS are shown
            reference.line = nested_summary_line
            line_template: str | None = None

            if nested_summary_line:
                # A line without placeholders is shown as it is, which makes the summary fields
                # redundant for this reference
                if not reference.line_requires_fields():
                    reference.summaries = []
                else:
                    line_template = nested_summary_line

                try:
                    reference.fill_line(summary_values)
                except CmdbTypeReferenceLineFillError as err:
                    # The line is left unfilled by fill_line, and answering it would show the raw
                    # '{}' template in the reference block. An EMPTY line is the frontend's
                    # documented fallback (icon + label + #id + summaries), so degrade to that -
                    # summary fields included, since they were only dropped because the line was
                    # going to carry the information - and report it: a line that no longer fits its
                    # type's summary fields is a configuration problem someone has to see
                    self.problems.report(
                        RenderProblemCode.REFERENCE_LINE_UNFILLED,
                        "[_merge_references] Summary line of Type ID:%s does not fit Object ID:%s, "
                        "answering the reference without it: %s",
                        ref_type.get_public_id(), reference.object_id, err,
                        field=current_field.get(FieldKey.NAME), log_key=(ref_type.get_public_id(),),
                    )
                    reference.line = ''
                    reference.summaries = summaries
                    line_template = None

            reference_json: dict[str, Any] = TypeReference.to_json(reference)

            # A person summary value is in the line raw - the person pass fills it again with the visible labels
            if line_template:
                mark_reference_line(reference_json, line_template, summaries)

            return reference_json
        except Exception as err:
            # What is answered here is a half-built reference - an icon and a label with no line and no
            # summaries - on every object referencing this type, so it is a configuration problem
            # someone has to see, not a detail
            self.problems.report(
                RenderProblemCode.REFERENCE_INCOMPLETE,
                "[_merge_references] Reference field '%s' to Object ID:%s could not be rendered, answering "
                "it without its line and summaries: %s. Type: %s",
                current_field.get(FieldKey.NAME), current_field.get(FieldKey.VALUE), err, type(err).__name__,
                field=current_field.get(FieldKey.NAME), log_key=(current_field.get(FieldKey.VALUE),),
            )
            return TypeReference.to_json(reference)


    def _merge_field_content_section(self, t_field: dict[str, Any], object_instance: CmdbObject) -> dict[str, Any]:
        """
        Merge field content with the given CmdbObject data

        Args:
            t_field (dict[str, Any]): The field to merge
            object_instance (CmdbObject): The object containing the data

        Returns:
            dict[str, Any]: The merged field content
        """
        # Copy first: t_field is a reference into the shared cached type (CmdbType.get_field returns the
        # live dict), so mutating it directly would corrupt the cache and bleed values across renders
        t_field = dict(t_field)

        obj_field: dict[str, Any] | None = next(
            (x for x in object_instance.fields if x[FieldKey.NAME] == t_field[FieldKey.NAME]), None
        )

        # The object may not carry this field yet (e.g. a type field added after its last save, or a create that sent
        # only some of the Type's fields); leave the type's default value in place rather than raising. `setdefault`
        # is what keeps the rendered entry a name+value+type TRIPLE: a type field without a configured default has no
        # 'value' key at all, so returning it unchanged answers a field a consumer cannot read a value off -
        # `undefined` rather than null on the frontend, for every field an object has no entry for
        if obj_field is None:
            t_field.setdefault(FieldKey.VALUE, None)

            return t_field

        if t_field.get(FieldKey.VALUE):
            t_field[RenderedFieldKey.DEFAULT] = t_field[FieldKey.VALUE]

        t_field[FieldKey.VALUE] = obj_field[FieldKey.VALUE]

        # A DATE field whose stored value is a string is turned into a real date for the response.
        # This is the ONE place a date is read out of USER data rather than out of a machine-written
        # timestamp, which is why an unreadable value is LEFT AS IT IS rather than guessed: fuzzy
        # parsing would render a field holding 'ask Bob' as a date assembled from today - invented on
        # read, never stored, and carried into every export and report. Refusing
        # outright is not an option either: the render is crash-tolerant by construction, and one bad
        # cell must not take a whole object's view down
        if t_field[FieldKey.TYPE] == FieldType.DATE and isinstance(t_field[FieldKey.VALUE], str) \
           and t_field[FieldKey.VALUE]:
            t_field[FieldKey.VALUE] = coerce_mongo_datetime(t_field[FieldKey.VALUE]) or t_field[FieldKey.VALUE]

        if self.ref_render and t_field[FieldKey.TYPE] in (FieldType.REFERENCE, FieldType.LOCATION) \
           and t_field[FieldKey.VALUE]:
            t_field[RenderedFieldKey.REFERENCE] = self._merge_references(t_field)

        return t_field


    def _build_reference_expansion(self, reference_id: int) -> dict[str, Any] | None:
        """
        Build the expanded reference dict for a 'ref' field from the caches

        Args:
            reference_id (int): The public_id of the referenced object

        Returns:
            dict[str, Any] | None: The reference dict (type info + per-field summaries), or None when
                                   the referenced object/type cannot be resolved (e.g. ref_render off)
        """
        # ONE producer for this payload: `_merge_references` serialises a `TypeReference`, whose keys
        # `TypeReferenceKey` owns and the frontend, the human-readable exporter and the search matcher
        # all read. A second, five-key dict built here - no `line`, no `icon`, no `prefix`, and
        # `summaries` holding EVERY field of the referenced type rather than the type's configured
        # summary fields - would make the same `reference` key carry two different shapes depending
        # on which render path filled it
        reference: dict[str, Any] = self._merge_references({FieldKey.VALUE: reference_id})

        # The empty reference (object_id 0) is how `TypeReference` reports "did not resolve"; this
        # method's callers expect None for that, and clear the field's value on it
        if not reference.get(TypeReferenceKey.OBJECT_ID.value):
            return None

        return reference


    def _build_location_reference(self, reference_id: int) -> dict[str, Any]:
        """
        Build the placeholder reference dict for a 'location' field

        Args:
            reference_id (int): The public_id referenced by the location field

        Returns:
            dict[str, Any]: The location reference dict
        """
        return {
            RenderedLocationReferenceKey.TYPE_ID.value: '',
            RenderedLocationReferenceKey.TYPE_NAME.value: '',
            RenderedLocationReferenceKey.TYPE_LABEL.value: '',
            RenderedLocationReferenceKey.OBJECT_ID.value: reference_id,
            RenderedLocationReferenceKey.SUMMARIES.value: [],
        }


    def _merge_fields_value(
        self,
        object_instance: CmdbObject,
        type_instance: CmdbType,
        level: int = 3
    ) -> list[dict[str, Any]]:
        """
        Merge all field values with references extended

        Delegates each render_meta section to the matching helper: plain field/MDS sections to
        ``_merge_plain_section_fields`` and reference sections to ``_merge_reference_section``

        Args:
            object_instance (CmdbObject): The object whose values are merged into the type's fields
            type_instance (CmdbType): The object's type, providing the field/section definitions
            level (int): The level of rendering detail

        Returns:
            list[dict[str, Any]]: A list of merged fields with reference data
        """
        field_map: list[dict[str, Any]] = []
        if level == 0:
            return field_map

        for section in type_instance.render_meta.sections:
            if isinstance(section, TypeReferenceSection):
                ref_field = self._merge_reference_section(section, object_instance, type_instance, level)
                if ref_field is not None:
                    field_map.append(ref_field)
                continue

            if not isinstance(section, (TypeFieldSection, TypeMultiDataSection)) \
               and not self._accept_unknown_section(section, type_instance):
                continue

            field_map.extend(self._merge_plain_section_fields(section, object_instance, type_instance))

        return field_map


    @staticmethod
    def _accept_unknown_section(section: TypeSection, type_instance: CmdbType) -> bool:
        """
        Decide whether a section of a kind this render does not know can still be merged

        `TypeRenderMeta.SECTION_CLASSES` answers a stored kind it does not know with a
        `TypeFieldSection`, and the frontend's section factory draws such a section as a field
        section, so the render follows the same policy instead of dropping the section: anything
        carrying a `fields` list is merged as a plain section. What cannot be merged is reported -
        an `elif` chain ending with no branch at all would let a section the render does not
        recognise contribute no fields, with no log and no marker

        Args:
            section (TypeSection): The section whose kind none of the known classes covers
            type_instance (CmdbType): The type the section belongs to, for the log line

        Returns:
            bool: True when the section can be merged as a plain one, False when it is skipped
        """
        kind: Any = getattr(section, SectionKey.TYPE, None)
        name: Any = getattr(section, SectionKey.NAME, None)

        if hasattr(section, SectionKey.FIELDS):
            LOGGER.warning(
                "[_accept_unknown_section] Type ID:%s section '%s' has the unknown kind '%s' - "
                "rendered as a plain section", type_instance.public_id, name, kind,
            )
            return True

        LOGGER.warning(
            "[_accept_unknown_section] Type ID:%s section '%s' of the unknown kind '%s' carries no "
            "fields list and is skipped", type_instance.public_id, name, kind,
        )
        return False


    def _merge_plain_section_fields(
        self,
        section: TypeFieldSection | TypeMultiDataSection,
        object_instance: CmdbObject,
        type_instance: CmdbType
    ) -> list[dict[str, Any]]:
        """
        Merge the field values of a plain field or multi-data section

        Each field is merged with the object's value; reference/location fields not already expanded
        by the merge get their reference expansion filled here. Two things degrade instead of aborting
        the section, and both are reported:

        * a name the section lists but the type does not declare is LEFT OUT - there is no field
          definition to answer, and a row without a name and a type is one no consumer can read
        * a field that fails to merge answers its STORED value, unexpanded. A null would read as
          "this object holds nothing here", which is a different - and false - statement

        A reference or location field the object does not carry is not expanded at all: it has
        nothing to point at, and the merge has already given it its null value

        Args:
            section (TypeFieldSection | TypeMultiDataSection): The section whose fields are merged
            object_instance (CmdbObject): The object providing the field values
            type_instance (CmdbType): The object's type, providing the field definitions

        Returns:
            list[dict[str, Any]]: The merged fields of the section
        """
        fields: list[dict[str, Any]] = []

        for sf_name in section.fields:
            try:
                type_field: dict[str, Any] = type_instance.get_field(sf_name)
            except CmdbTypeFieldNotFoundError:
                self.problems.report(
                    RenderProblemCode.FIELD_NOT_ON_TYPE,
                    "[_merge_plain_section_fields] Section '%s' of Type ID:%s names field '%s', which the type "
                    "does not declare; leaving it out",
                    section.name, type_instance.public_id, sf_name,
                    section=section.name, field=sf_name, log_key=(type_instance.public_id,),
                )
                continue

            try:
                field: dict[str, Any] = self._merge_field_content_section(type_field, object_instance)

                # Only when the merge above did not expand it. Testing `'summaries' not in field`
                # instead is ALWAYS true - summaries live inside the `reference` payload, never at
                # field level - which would replace the merged field (and its reference) on every
                # reference/location field of a plain section
                if field[FieldKey.TYPE] in (FieldType.REFERENCE, FieldType.LOCATION) and \
                   RenderedFieldKey.REFERENCE.value not in field and \
                   self._stored_field(object_instance, sf_name) is not None:
                    field = self._expand_reference_field(field[FieldKey.NAME], object_instance, type_instance)
            except Exception as err:
                self.problems.report(
                    RenderProblemCode.FIELD_MERGE_FAILED,
                    "[_merge_plain_section_fields] Field '%s' of Object ID:%s could not be merged, answering its "
                    "stored value unexpanded: %s. Type: %s",
                    sf_name, object_instance.public_id, err, type(err).__name__,
                    section=section.name, field=sf_name, log_key=(type_instance.public_id,),
                )
                field = self._fallback_field(type_field, object_instance)

            fields.append(field)

        return fields


    @staticmethod
    def _stored_field(object_instance: CmdbObject, field_name: str) -> dict[str, Any] | None:
        """
        Finds the object's stored entry for a field, tolerating malformed entries

        Unlike ``CmdbObject.get_value`` this never raises: it is read on the paths that handle a field
        which already failed, where a second failure would take the whole section down

        Args:
            object_instance (CmdbObject): The object whose stored fields are searched
            field_name (str): The name of the field

        Returns:
            dict[str, Any] | None: The stored entry, or None when the object does not carry the field
        """
        return next(
            (
                entry for entry in object_instance.fields
                if isinstance(entry, dict) and entry.get(FieldKey.NAME) == field_name
            ),
            None,
        )


    def _fallback_field(self, type_field: dict[str, Any], object_instance: CmdbObject) -> dict[str, Any]:
        """
        Builds the entry answered for a field whose merge failed: the definition plus the stored value

        Built from a COPY of the type's field: the definition is the live dict of the cached type, and
        writing the value into it would change that field for every other object in the render

        Args:
            type_field (dict[str, Any]): The type's field definition (the cached dict, left untouched)
            object_instance (CmdbObject): The object whose stored value is answered

        Returns:
            dict[str, Any]: A name + value + type entry carrying the stored value, or the type's own
                proposal when the object does not carry the field
        """
        fallback: dict[str, Any] = dict(type_field)
        stored: dict[str, Any] | None = self._stored_field(object_instance, type_field.get(FieldKey.NAME))

        if stored is None:
            fallback.setdefault(FieldKey.VALUE.value, None)
        else:
            fallback[FieldKey.VALUE.value] = stored.get(FieldKey.VALUE)

        return fallback


    def _expand_reference_field(
        self,
        field_name: str,
        object_instance: CmdbObject,
        type_instance: CmdbType
    ) -> dict[str, Any]:
        """
        Build the reference/location expansion for a reference- or location-typed field

        Args:
            field_name (str): The name of the reference/location field
            object_instance (CmdbObject): The object providing the referenced id
            type_instance (CmdbType): The object's type, providing the field definition

        Returns:
            dict[str, Any]: The field with its reference expansion (value cleared when unresolvable)
        """
        # copy: get_field returns the live cached dict (see _merge_field_content_section)
        field: dict[str, Any] = dict(type_instance.get_field(field_name))
        reference_id: int = object_instance.get_value(field_name)
        field[FieldKey.VALUE] = reference_id

        if field[FieldKey.TYPE] == FieldType.REFERENCE:
            reference = self._build_reference_expansion(reference_id)

            # Only expand when the referenced object/type resolve (they do not when ref_render is
            # off); preserves the prior value=None otherwise
            if reference is None:
                field[FieldKey.VALUE] = None
            else:
                field[RenderedFieldKey.REFERENCE] = reference

        if field[FieldKey.TYPE] == FieldType.LOCATION:
            field[RenderedFieldKey.REFERENCE] = self._build_location_reference(reference_id)

        return field


    def _report_reference_problem(
        self,
        section: TypeReferenceSection,
        reason: str,
        *reason_args: Any,
    ) -> None:
        """
        Reports that a reference section could not be resolved

        These three situations - the referenced Type gone, its section gone, or the section no longer
        carrying any of the referenced fields - all end with the frontend drawing nothing where a
        block belongs. A CmdbType update refuses the edits that cause them, but a database can still
        hold data written without that guard, so the render says so instead of quietly dropping the
        block.

        Keyed on the reference itself, not just the section: one section repointed at a different
        target is a different problem and is logged on its own

        Args:
            section (TypeReferenceSection): The reference section that could not be resolved
            reason (str): A %-style message describing what is missing
            *reason_args (Any): Arguments for the reason template
        """
        self.problems.report(
            RenderProblemCode.REFERENCE_SECTION_UNRESOLVED,
            "[_merge_reference_section] Reference section '%s' shows nothing: " + reason,
            section.name, *reason_args,
            section=section.name,
            log_key=(
                getattr(section.reference, 'type_id', 0),
                getattr(section.reference, 'section_name', ''),
            ),
        )


    def _merge_reference_section(
        self,
        section: TypeReferenceSection,
        object_instance: CmdbObject,
        type_instance: CmdbType,
        level: int
    ) -> dict[str, Any] | None:
        """
        Merge one reference section into a single reference field for the render

        Resolves the section's implicit reference field, the referenced object (when any) and the
        referenced type/section, then merges each selected referenced field. A pulled-in field that
        belongs to a reference section of the referenced type is resolved one level down
        (``_merge_nested_reference_section``). Returns None when the section cannot be rendered (missing
        field, missing referenced type or missing referenced section) so the caller can skip it

        Args:
            section (TypeReferenceSection): The reference section to merge
            object_instance (CmdbObject): The object being rendered
            type_instance (CmdbType): The object's type, providing the reference field definition
            level (int): The reference-resolution depth

        Returns:
            dict[str, Any] | None: The merged reference field, or None when the section is skipped
        """
        try:
            ref_field_name: str = f'{section.name}-field'
            # copy: get_field returns the live cached dict (see _merge_field_content_section)
            ref_field: dict[str, Any] = dict(type_instance.get_field(ref_field_name))
        except CmdbTypeFieldNotFoundError:
            self._report_reference_problem(section, "its type declares no field '%s'", f'{section.name}-field')
            return None

        # An object that does not carry the section's field references nothing yet - the same answer
        # as an empty one, and not a problem: the section renders the referenced type's fields empty.
        # An object the render user may not read is not cached, so it renders the same way
        try:
            reference_id: int = object_instance.get_value(ref_field_name)
            ref_field[FieldKey.VALUE] = reference_id
            reference_object: CmdbObject | None = self.objects_cache.get(reference_id)
        except Exception as err:
            LOGGER.debug("[_merge_reference_section] could not resolve reference object: %s", err)
            reference_object = None

        try:
            ref_type: CmdbType | None = self.types_cache.get(section.reference.type_id)
            # A Type the reader may not read is no fault: the section is left out, as its definition is not the reader's
            if not ref_type and section.reference.type_id in self.hidden_type_ids:
                return None

            if not ref_type:
                self._report_reference_problem(
                    section, "referenced Type ID:%s does not exist", section.reference.type_id,
                )
                return None

            ref_section = ref_type.get_section(section.reference.section_name)
            ref_field[RenderedFieldKey.REFERENCES] = {
                RenderedReferenceSectionKey.TYPE_ID.value: ref_type.public_id,
                RenderedReferenceSectionKey.TYPE_NAME.value: ref_type.name,
                RenderedReferenceSectionKey.TYPE_LABEL.value: ref_type.label,
                RenderedReferenceSectionKey.TYPE_ICON.value: ref_type.get_icon(),
                RenderedReferenceSectionKey.FIELDS.value: [],
            }
        except Exception as err:
            self._report_reference_problem(
                section, "Type ID:%s could not be read: %s. Type: %s",
                getattr(section.reference, 'type_id', None), err, type(err).__name__,
            )
            return None

        if not ref_section:
            self._report_reference_problem(
                section, "Type ID:%s has no section '%s' any more",
                section.reference.type_id, section.reference.section_name,
            )
            return None

        # Select the configured fields, else every field of the referenced section - one rule, shared
        # with the update guard that refuses emptying a referenced section. Compute this locally:
        # writing it back onto section.reference would mutate the shared cached type
        selected_ref_fields = section.reference.resolve_pulled_field_names(ref_section.fields)

        if not selected_ref_fields:
            self._report_reference_problem(
                section, "section '%s' of Type ID:%s carries none of the referenced field(s) %s",
                section.reference.section_name, section.reference.type_id,
                sorted(section.reference.selected_fields or []),
            )

        for ref_section_field_name in selected_ref_fields:
            try:
                # copy: get_field returns the live cached dict (see _merge_field_content_section)
                ref_section_field = dict(ref_type.get_field(ref_section_field_name))
                if not reference_object:
                    # Nothing to merge: the definition's own `value` is the type's default proposal,
                    # and answering it would show it as a value the section holds. It is parked under
                    # `default`, where a merge puts a proposal the object's value replaced
                    if ref_section_field.get(FieldKey.VALUE):
                        ref_section_field[RenderedFieldKey.DEFAULT.value] = ref_section_field[FieldKey.VALUE]

                    ref_section_field[FieldKey.VALUE.value] = None
                else:
                    ref_section_field = self._merge_field_content_section(ref_section_field, reference_object)

                    # A pulled-in field that is itself a reference section's field: resolved one level
                    # down, so it carries the block of the section it belongs to
                    if ref_section_field.get(FieldKey.TYPE) == FieldType.REF_SECTION:
                        ref_section_field = self._merge_nested_reference_section(
                            ref_section_field, reference_object, ref_type, level,
                        ) or ref_section_field
            except Exception as err:
                self.problems.report(
                    RenderProblemCode.REFERENCE_SECTION_FIELD_SKIPPED,
                    "[_merge_reference_section] Field '%s' of reference section '%s' could not be read, leaving "
                    "it out: %s. Type: %s",
                    ref_section_field_name, section.name, err, type(err).__name__,
                    section=section.name, field=ref_section_field_name,
                    log_key=(section.reference.type_id,),
                )
                continue
            ref_field[RenderedFieldKey.REFERENCES][RenderedReferenceSectionKey.FIELDS].append(ref_section_field)

        return ref_field


    def _merge_nested_reference_section(
        self,
        pulled_field: dict[str, Any],
        owner_object: CmdbObject,
        owner_type: CmdbType,
        level: int,
    ) -> dict[str, Any] | None:
        """
        Resolves a pulled-in reference-section field with the section of the type that declares it

        A reference section may pull in another type's reference section; the pulled-in field is then
        that type's ``<section>-field``, holding the id its own section references. It is resolved with
        THAT type's section definition and the pulled-in object's values - ``_merge_reference_section``,
        one level down - so it carries the ``references`` block the frontend draws for any reference
        section. Nothing is read: the chain's objects were prefetched, and one that is not cached renders
        like an unset reference

        Args:
            pulled_field (dict[str, Any]): The merged pulled-in field (``type`` is the ref-section kind)
            owner_object (CmdbObject): The referenced object the field was pulled from
            owner_type (CmdbType): That object's type, which declares the field's section
            level (int): The depth the pulling section was merged at

        Returns:
            dict[str, Any] | None: The field with its block; None at the depth limit, or when the owner
                type declares no reference section for the field (the field is then answered as merged)
        """
        if level <= 1:
            return None

        field_name: Any = pulled_field.get(FieldKey.NAME)
        section: TypeReferenceSection | None = next(
            (
                candidate for candidate in owner_type.render_meta.sections
                if isinstance(candidate, TypeReferenceSection) and f'{candidate.name}-field' == field_name
            ),
            None,
        )

        if section is None:
            LOGGER.debug(
                "[_merge_nested_reference_section] Type ID:%s declares no reference section for field '%s'",
                owner_type.public_id, field_name,
            )
            return None

        return self._merge_reference_section(section, owner_object, owner_type, level - 1)


    def get_mds_reference(self, field_value: int) -> dict[str, Any]:
        """
        Generate a reference for the MDS

        The id is resolved among the rendered objects first, then in the objects cache: the MDS
        reference routes render the REFERENCED object itself and ask for its own reference, and a render
        caches only what its objects reference, never the objects themselves. A rendered object needs no
        access check here - the caller chose to render it and read it under its own check

        Args:
            field_value (int): The field value to generate the reference for

        Returns:
            dict[str, Any]: The generated reference as a dictionary - the empty reference when the id
                resolves to nothing the render holds; its person summary values and line show what the render
                user may see (``apply_person_selector_reference``)
        """
        rendered_object: CmdbObject | None = next(
            (obj for obj in self.to_render_objects if field_value and obj.public_id == field_value), None,
        )

        reference: dict[str, Any] = self._merge_references({FieldKey.VALUE: field_value}, rendered_object)
        apply_person_selector_reference(reference, self.objects_manager, self.types_manager, self._hidden_objects())

        return reference
