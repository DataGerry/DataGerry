###########
Field types
###########

.. contents::
   :local:

The controls of the type builder and their options. How to use them is in
:doc:`../guides/model-types`; the concepts are in :doc:`../concepts/data-model`.

.. admonition:: Cloud and self-hosted
   :class: edition

   The **Link**, **Icon** and **Person** controls are new in 3.4 |since-340|. In the cloud you have
   them now; self-hosted installations still run 3.3 without them until the self-hosted 3.4
   release. See :doc:`../start/whats-new-3-4`.

Where each control is available
===============================

.. list-table::
   :header-rows: 1
   :widths: 28 18 18 18 18

   * - Control
     - Type
     - Multi data section
     - Section template
     - Relation type
   * - Section
     - yes
     - —
     - (the template itself)
     - yes
   * - Multi Data Section
     - yes
     - —
     - (template option)
     - no
   * - Reference (section)
     - yes
     - —
     - no
     - no
   * - Basic controls
     - yes
     - yes
     - yes
     - yes (except **Icon**)
   * - Reference (field)
     - yes
     - yes
     - yes
     - no
   * - Location
     - once per type
     - no
     - no
     - no
   * - Person *(3.4)*
     - yes
     - yes
     - yes
     - no

Structure controls
==================

Fields can only be placed inside a structure control.

.. list-table::
   :header-rows: 1
   :widths: 22 44 34

   * - Control
     - What it is
     - Options
   * - **Section**
     - A group of fields, one value each. Shown as one block in the object view.
     - **Identifier**, **Label**.
   * - **Multi Data Section**
     - A group of fields that stores a table of entries. See :doc:`../guides/multi-data-sections`.
     - **Identifier**, **Label**.
   * - **Reference**
     - A *reference section*: shows a section of a referenced object, read-only. Its values are
       searchable like normal fields.
     - **Identifier**, **Label**, **Reference type** (the type to point to), **Section** (which
       of its sections to show), **Limit section output** (show only these fields; empty means
       all).

Field controls
==============

Common options
--------------

Most field controls share these options:

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Option
     - Meaning
   * - **Required**
     - The checkbox in front of the identifier. The field must be filled in before an object can be
       saved. Since 3.3 this is also checked by the server on create and update *(3.3)*.
   * - **Identifier**
     - Required. The technical name of the field, unique within the type. Proposed automatically;
       used in the API, in imports and exports, and in document templates. The copy button puts it
       on the clipboard.
   * - **Label**
     - Required. The name shown in forms and tables.
   * - **Description**
     - A short description shown with the field.
   * - **Helper text**
     - Text of a small help popup next to the field.
   * - **Default value**
     - The value a new object starts with. Also the value existing objects get when you add the
       field to a type that already has objects.
   * - **Hide this field as column in object view/edit mode**
     - Only for fields inside a multi data section: the field is left out of the entry table but
       stays in the entry form.

Basic controls
--------------

.. list-table::
   :header-rows: 1
   :widths: 16 44 40

   * - Control
     - Stores
     - Options besides the common ones
   * - **Text**
     - A single line of text.
     - **Regex** (the value must match this regular expression), **Placeholder**.
   * - **Number**
     - A number. Other input is rejected.
     - **Regex**, **Placeholder**.
   * - **Password**
     - A secret. The value is masked; buttons reveal it, copy it to the clipboard and generate a new
       random password.
     - **Regex**, **Placeholder**.
   * - **Textarea**
     - Text over several lines.
     - **Placeholder**, **Rows** (display height).
   * - **Checkbox**
     - True or false.
     - —
   * - **Radio**
     - One of a fixed list of options, shown as radio buttons.
     - **Options** (the list of choices).
   * - **Select**
     - One of a fixed list of options, shown as a drop-down.
     - **Options**.
   * - **Date**
     - A date, chosen in a date picker.
     - Default values are typed as ``YYYY-MM-DD``. No placeholder.
   * - **Link** *(3.4)*
     - A web address, shown as a clickable link with a copy button. It must start with
       ``http://`` or ``https://`` and may be at most 2048 characters long.
     - **Regex**, **Placeholder** (default ``https://``).
   * - **Icon** *(3.4)*
     - A small image uploaded in the object form — PNG, JPEG, GIF, WebP or ICO, up to 2 MB. SVG is
       not accepted. DataGerry scales it down to at most 128 × 128 pixels and stores it as PNG.
       Not available in relations.
     - **Default icon** instead of a default value. No regex or placeholder.

.. figure:: ../img/types/field_link_icon_object.png
   :width: 800

   Two Icon and two Link fields in the object view (test data).

Special controls
----------------

.. list-table::
   :header-rows: 1
   :widths: 16 44 40

   * - Control
     - Stores
     - Options besides the common ones
   * - **Reference**
     - A link to one object of the allowed types. The object view shows a summary of the target;
       the target lists the link under **Referenced by**. See
       :doc:`../concepts/relationships`.
     - **Reference type selections** — the types the target may have (several possible).
       **Summaries** — per allowed type, a label, a summary line and the fields to show, overriding
       the type's summary fields; use ``{}`` in the line for each field value. **Default value** —
       a preselected object.
   * - **Person** *(3.4)*
     - One or several persons or person groups — objects of a type with the special type
       **Person** or **Person group** (see :ref:`persons-anchor`). The picker offers only the
       persons you may view.
     - **Selectable** — **Persons**, **Person groups** or both; at least one. **Multiple
       selection** — **Allow several** stores a list. No default value.
   * - **Location**
     - The object's parent in the location tree. Only once per type; not in multi data sections
       or section templates. Its identifier is always ``dg_location``. See
       :doc:`../guides/locations`.
     - **Label**, **Selectable as location** (whether objects of this type can be the parent of
       other objects). No required, description or default value.

.. figure:: ../img/types/field_person_object.png
   :width: 800

   Person fields in the object view: one empty, one naming a person (test data).

Locked fields
=============

Fields that come with a special type (Rack, Cable, Supernet, Subnet, VLAN, and in 3.4 Person and
Person group) are **locked**: the type
builder shows their options read-only and they cannot be removed *(3.3)*. The fields of the
virtual **Ports** template behave the same way; for its select fields (**Status**, **Port Type**,
**Speed**) the builder offers a button to manage the list of options instead *(3.3)*. See
:doc:`../guides/ports-and-cabling`.
