#################
What's new in 3.4
#################

.. contents::
   :local:

3.4 replaces the per-type ACLs with a new rights system, turns persons into ordinary objects and
adds new field types. This page summarises what changes for you compared with 3.3.0 and what to
check when you update.

.. admonition:: Release status
   :class: edition

   **Cloud:** 3.4 is released (December 2026); your subscription already runs it.

   **Self-hosted:** the 3.4 release for Community and licensed installations is **planned for
   early 2027**. Until then self-hosted installations run 3.3, and nothing on this page
   applies to them. :doc:`editions` explains the release schedule.

3.4 contains the two earlier cloud releases, 3.3.1 (start assistant) and 3.3.2 (ISMS control
catalogs), plus everything added since. Pages about features new in 3.4 carry the badge
|since-340|.

Access & Data Rules — the new rights system
===========================================

|since-340|

Who may see and change which objects is no longer set per type in the type builder. Instead,
**Settings → Access & Data Rules** brings the whole rights model together in one place:

* **Scope roles** bundle what a user may do — view, create, edit, delete — on one, several or all
  types, and which fields they may write.
* **Assignments** give a scope role to a user group, either for all objects of those types or only
  for objects that match conditions (the *scope*) — for example only objects in one location or
  only the objects a user created. Saved **scope filters** let you reuse conditions.
* **Field classes** protect individual fields: a field that carries a field class can only be
  written by roles that grant that class. **Field rules** set fields automatically when other fields
  change.
* **Explanation** shows why a user may or may not access an object, and **History** records every
  change to the rules.
* **Users can belong to several user groups** and get the rights and assignments of all of
  them.
* **Person and group sync** can mirror users into person objects and user groups into person
  groups, so the people who log in can be selected wherever persons are used.

The **Rights** of user groups still decide which menus, pages and functions a user may open; the
Access & Data Rules decide which objects and fields they may work with. Objects of a type that no
assignment names are visible to administrators only.

.. figure:: ../img/access/access_overview.png
   :width: 800

   **Settings → Access & Data Rules** with its five tabs.

The concept is explained in :doc:`../concepts/access-rules`; how to set up roles, assignments and
field rules is in :doc:`../guides/access-and-data-rules`. What happens to your existing type ACLs
on update is described in `Upgrading from 3.3`_.

Choose your data model — the new start assistant
================================================

|since-331|

On an empty workspace the start assistant lets you combine one or more **best practice data
models**, suggests models from what you want to achieve, imports a data model file instead, and
can reset the workspace to start over. In the cloud it also shows your plan. The previous
assistant, which created a data model from industries and data categories, is gone.

.. figure:: ../img/dg_assistant/assistant_models.png
   :width: 800

   The start assistant: choose one or more best practice models.

To create a data model file, use the new **Toolbox → Exporter → Export Data Model**: it exports
types, categories, section templates and relation definitions — no objects.

See :doc:`../guides/assistant` and :doc:`../guides/export-data`.

ISMS control catalogs and the OSCAL view
========================================

|since-332| |licensed|

The ISMS ships with ready-made control catalogs in the OSCAL format — among them ISO/IEC 27001:2022
Annex A, NIST SP 800-53, NIST CSF 2.0, the EU NIS2 requirements and several BSI catalogs. Browse a
catalog in the OSCAL view, import it, and its controls become ISMS controls you can assess and
report on. Importing the same catalog again adds new controls and updates existing ones. See
:doc:`../guides/isms-control-catalogs`.

.. figure:: ../img/isms/catalogs_oscal_overview.png
   :width: 800

   NIST SP 800-53 in the OSCAL view.

Also in the ISMS: the risk matrix is no longer reset when DataGerry restarts, and risk assessment
dates are stored as real dates.

Persons are objects
===================

|since-340|

Persons and person groups are no longer kept in separate lists under **Framework → Persons** and
**Framework → Person Groups**. They are now objects of types that carry the special type
**Person** or **Person group**:

* You create, edit, search, export and relate persons like any other object, and you can add your
  own fields to a person type. Several types may carry the Person special type — for example
  *Employee* and *External contact*.
* The object page of a person shows its **Person Groups**; you can add the person to a group or
  remove it from there. A person group lists its members in its **Members** field.
* Access to persons follows the Access & Data Rules like any other object; the separate person
  rights are gone.
* Persons no longer need the ISMS license feature.
* ISMS risk assessments and control assignments keep referring to the same people.

See :ref:`persons-anchor`.

New field types: Person, Link and Icon
======================================

|since-340|

* **Person** selects one or several persons or person groups — for example the owner of a server.
* **Link** stores a web address (``http://`` or ``https://``) and shows it as a clickable link.
* **Icon** stores a small image (PNG, JPEG, GIF, WebP or ICO, up to 2 MB), which DataGerry scales
  down to at most 128 pixels.

.. figure:: ../img/types/field_person_object.png
   :width: 800

   Person fields in the object view.

See :doc:`../reference/field-types`.

Reports and tables
==================

|since-340|

* The report form is redesigned: it is split into **Basics**, **Data source**, **Fields** and
  **Filters**, shows a summary, and describes in a sentence what the report shows. The filter
  builder has clearer rules and rule sets. See :doc:`../guides/reports`.
* All tables have a new look — header, search, page size, pagination. Clicking a row opens the
  object or type, if you may open it.
* ISMS reports show dates as ``YYYY-MM-DD``.

Interface
=========

|since-340|

* All buttons share one design, and types and relations get a new colour picker.
* Drop-down lists open in front of the page or dialog and close when their field scrolls out of
  view.
* From 1 December to 1 January the login page on desktop shows a winter scene.

Under the hood
==============

|since-340|

* The web interface runs on **Angular 22** with TypeScript 6 (3.3: Angular 20).
* The Python packages of the backend were upgraded, among them pymongo, cryptography, Pillow,
  reportlab, pyHanko and pypdf. The packages needed only to build the documentation are no longer
  part of the runtime requirements.
* Several REST API routes for imports and exports were renamed so that all of them live under
  ``/import/…`` and ``/export/…`` — see `Changed REST API routes`_.
* Data stays more consistent: date values are always stored as dates, a type's location field is
  always named ``dg_location``, section template names are unique, and the singleton special types
  (Supernet, Subnet, VLAN, Rack, Cable) can be held by only one type each.

.. _upgrade-3-4-anchor:

Upgrading from 3.3
==================

|selfhosted| This section applies **once the self-hosted 3.4 release is out**. |cloud| Cloud
subscriptions were updated by becon; you don't need to do anything.

Update as described in :doc:`../operations/updating`; back up the database first (see
:doc:`../operations/backup-and-restore`). The database is migrated on the first start. Several
steps of the migration write warnings to the log about things they cannot decide for you — read
the log after the first start.

After the update, the optional environment variable ``DG_ACCESS_LOG_CONSOLE`` (``1``, ``true`` or
``yes``) also writes the web server's access log to the console; by default it stays in its log
file.

Rights and access
-----------------

.. warning::

   After the update, objects of a type that no assignment names are **visible to administrators
   only**. In 3.3 such types were open to every user with the object rights. Plan the assignments
   for your groups before you update, and check them right after.

* **Type ACLs become scope roles and assignments.** Every type with an activated ACL is translated
  into scope roles and assignments that grant exactly what the ACL granted; the migration checks
  this before it writes anything. A type whose ACL granted nothing stays restricted to the
  administrators. The **ACL** step of the type builder is gone.
* **Types without an ACL** were open to everyone in 3.3. They now need an assignment — see the
  warning above. The log lists these types with their number of objects, the person types first:
  without an assignment that lets users view them, person names and person pickers stay empty for
  everyone but administrators.
* **The Administrator group** has every access without an assignment; assignments to it have no
  effect any more.
* **Groups that could edit types** (``base.framework.type.edit`` or a wildcard above it) get
  ``base.access.view``, so they can look at the new rules. Rights to change them are not granted
  automatically.
* **Users in several groups.** Every user keeps the one group they had; you can now add more.
* **Rights removed.** The person and person group rights (``base.user-management.person.*`` and
  ``base.user-management.personGroup.*``) and ten rights that nothing checked
  (``base.system.reload``, ``base.framework.type.activation``, ``base.framework.log.reload``,
  ``base.framework.ipam.add``, ``base.framework.ipam.delete``, ``base.framework.location.add``,
  ``base.framework.location.delete``, ``base.framework.rack.add``,
  ``base.framework.rack.delete``, ``base.license.activation.delete``) are taken out of every group.
* **The default user group** (``user``) gets new default rights: objects viewed, added and
  edited (no longer deleted), plus viewing types, categories, relations, locations, racks, ports,
  connections, the CI Explorer, extendable options and IPAM. It no longer views the logs, users,
  groups or Document Generator templates. This happens only if the group still has the default
  rights of 3.3; a group you changed keeps its rights.
* **Webhooks** owned by a user who is not an administrator only deliver objects that user may view.
  The log lists the active webhooks concerned.

The details are in :doc:`../concepts/access-rules` and :doc:`../guides/access-and-data-rules`.

Persons
-------

* If your installation has persons or person groups, each becomes an object of one of two new
  default types, **Person** and **Person group**, which cannot be deleted. (A new installation has
  no default person types; you create them in the type builder.) Group memberships, ISMS references and a creation log
  entry are carried over. The old collections are kept under a new name, not deleted.
* Persons get **new IDs** — their object IDs. The mapping from old to new IDs is stored in the
  database collection ``management.personIdMap``. Scripts that store person IDs must use the new
  ones.
* First and last name of a person are no longer required; the display name is.

Data clean-up
-------------

The migration repairs inconsistent data and logs what it changes or leaves for you:

* A location field with another name than ``dg_location`` is renamed, including the objects and
  reports that use it. A type where the rename would be ambiguous is left as it is and named in
  the log; such a type cannot be saved until you fix it.
* Section templates with the same name are renamed to ``<name>-<ID>``; the log names the types
  using them.
* A special type held by more than one type is reported, not changed; delete the extra type.
* Of two rack mounts in the same height units, the later one is unplaced.
* Dates stored as text are converted to dates, and references to ISMS records that no longer exist
  are removed.

.. _rest-api-changes-3-4:

Changed REST API routes
-----------------------

If your scripts call these routes, change them when you update:

.. list-table::
   :header-rows: 1
   :widths: 50 50

   * - 3.3
     - 3.4
   * - ``GET /exporter/``, ``/exporter/extensions``, ``/exporter/template/<type_id>``
     - ``GET /export/object/``, ``/export/object/extensions``,
       ``/export/object/template/<type_id>``
   * - ``GET /configuration_transfer/export``
     - ``POST /export/configuration``
   * - ``POST /configuration_transfer/import``
     - ``POST /import/configuration`` (check a file first with
       ``POST /import/configuration/preview``)
   * - ``GET /import/object/importer/``
     - ``GET /import/object/formats/``
   * - ``GET /import/object/importer/config/<importer_type>/``
     - ``GET /import/object/formats/<importer_type>/config``
   * - ``GET /docs/template``
     - ``GET /docapi/template/``
   * - ``GET /docapi/template/by/<searchfilter>``
     - Removed — use ``GET /docapi/template/`` with a filter.
   * - ``GET /rights/levels``
     - Removed.
   * - ``/special/intro``, ``/special/profiles`` (previous start assistant)
     - Removed — the new assistant uses ``/start_assistant/…``.

Also changed:

* A user carries a list of groups, ``group_ids``, instead of a single ``group_id``.
* ``/persons`` and ``/person_groups`` keep their request and response format, but the
  ``public_id`` is now the object ID, and the object rights and Access & Data Rules apply.
* ``PATCH /objects/`` changes the same fields on several objects at once.
* New route groups: ``/access/…`` for the Access & Data Rules, ``/person_sync/…`` for the person
  sync and ``/start_assistant/…`` for the start assistant.

See :doc:`../reference/rest-api`.
