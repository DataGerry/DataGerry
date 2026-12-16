###################################
Object groups, persons and groups
###################################

|licensed| — on self-hosted installations these need a license that includes ISMS; in the cloud
they are part of the subscription. Since 3.4, persons and person groups are available in every
edition. See :doc:`../start/editions`.

.. contents::
   :local:

Object groups, persons and person groups describe *what* and *who*. ISMS uses all three — risk
assessments, responsibilities and reports refer to them (see :doc:`../concepts/isms`). Since 3.4
persons and person groups are ordinary objects that any type can refer to with a **Person** field.

Object groups live in the **Framework** menu. Without the ISMS feature the menu entry carries a
**Pro** badge.

.. admonition:: Cloud and self-hosted
   :class: edition

   In the cloud *(3.4)* persons and person groups are objects, as described under
   :ref:`persons-anchor`. Self-hosted installations still run 3.3 until the self-hosted 3.4 release:
   there persons and person groups are separate lists under **Framework → Persons** and
   **Framework → Person Groups** — see :ref:`persons-3-3-anchor`. The update to 3.4 converts them
   into objects.

.. _object-groups-anchor:

Object groups
=============

An object group collects configuration items that belong together — the servers, load balancers
and databases of one service — so that you can treat them as one unit, for example in a risk
assessment. There are two kinds:

* **Static** — you pick the objects one by one. Full manual control.
* **Dynamic** — you pick types; every object of those types belongs to the group, including
  objects created later. Good for environments that change often.

Open **Framework → Object Groups**. The table lists all groups; the icons in each row view, edit
or delete a group. The footer of a group shows its **Risk Assessments**.

.. figure:: ../img/object_groups/object_groups_overview.png
   :width: 700

   The list of object groups.

Create an object group
----------------------

Click **Add** and fill in the form:

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Field
     - Meaning
   * - **Group Name**
     - The name of the group.
   * - **Group Type**
     - **Static** or **Dynamic**.
   * - **Categories**
     - Tags to organise and filter groups — by business area, service level, environment and so
       on. Several are allowed.
   * - **Assigned Objects** / **Assigned Types**
     - The objects of a static group, or the types of a dynamic group.

.. figure:: ../img/object_groups/object_groups_create.png
   :width: 700

   Creating an object group.

**Manage Categories** next to the categories field maintains the list of tags. The tags are shared
by all object groups. They are unrelated to the type categories of the sidebar.

.. figure:: ../img/object_groups/object_groups_manage_categories.png
   :width: 700

   Managing object group categories.

.. _persons-anchor:

Persons and person groups
=========================

|since-340|

A person is a real individual relevant to your organisation — an employee, an external contact, a
role holder. A person is **not** a DataGerry user and cannot log in (for user accounts see
:ref:`users-anchor`), but users can be mirrored into persons — see
:doc:`access-and-data-rules`. A person group bundles persons — a department, a team, the holders of
a role — so that a record can name a group instead of individuals.

Persons and person groups are objects of types that carry the :doc:`special type
<../concepts/data-model>` **Person** or **Person group**. You list, add, edit, search and export
them like any other object, from the sidebar or the object lists. Several types may carry the same
special type — for example *Employee* and *External contact* — and you can add your own fields to
them.

A person type always has these fields; you cannot remove them or change their kind:

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Field
     - Meaning
   * - **Display name** (``display_name``)
     - Required. How the person appears in pickers, summaries and ISMS records.
   * - **First name**, **Last name** (``first_name``, ``last_name``)
     - Optional.
   * - **Phone number** (``phone_number``)
     - Optional.
   * - **Email** (``email``)
     - Optional. Must be a valid address.

.. _person-groups-anchor:

Person groups
-------------

A person group type always has **Name** (``name``), **Email** (``email``) and **Members**
(``members``) — a :doc:`Person field <../reference/field-types>` that holds the group's persons.

Group membership is one relationship seen from two sides: edit the **Members** of a group, or open
a person and use the **Person Groups** panel of its object page to add the person to a group or
remove it. While the person sync is switched on, the groups mirrored from user groups follow
the user groups: their name and the memberships of mirrored persons are changed there, not here.

.. figure:: ../img/persons/persons_object_view.png
   :width: 800

   A person in 3.4: an object with the person fields and the **Person Groups** panel.

Access to persons
-----------------

Which persons a user may see and change is decided by the Access & Data Rules, as for every other
object — see :doc:`access-and-data-rules`. Without a rule that lets users view the person types,
names and person pickers stay empty for everyone but administrators.

Refer to persons
----------------

* A **Person** field in any type selects one or several persons or person groups — see
  :doc:`../reference/field-types`.
* ISMS risk assessments and control assignments name persons and person groups as assessor, owner,
  interviewees or responsible — see :doc:`isms-risk-assessments`.

.. _persons-3-3-anchor:

Self-hosted 3.3: the Persons and Person Groups pages
----------------------------------------------------

Until the self-hosted 3.4 release, a self-hosted installation keeps persons and person groups in
two separate lists. They need a license that includes ISMS.

Open **Framework → Persons** to list, add, edit and delete persons. Click **Add**, fill in the
form and click **Create Person**:

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Field
     - Meaning
   * - **First Name**
     - Required.
   * - **Last Name**
     - Required.
   * - **Display Name**
     - Read-only. Built as *First Name Last Name*; this is how the person appears elsewhere.
   * - **Phone Number**
     - Optional.
   * - **Email**
     - Optional. Must be a valid address.
   * - **Groups**
     - The person groups the person belongs to. The groups' member lists are updated to match.

.. figure:: ../img/persons/persons_overview.png
   :width: 700

   The list of persons in 3.3.

.. figure:: ../img/persons/persons_create.png
   :width: 700

   Creating a person in 3.3.

Open **Framework → Person Groups** to list, add, edit and delete groups. Click **Add** and fill in
the form:

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Field
     - Meaning
   * - **Name**
     - The name of the group.
   * - **Email**
     - Optional. A shared address for the group.
   * - **Group Members**
     - The persons in the group. Each person's **Groups** field is updated to match.

.. figure:: ../img/person_groups/person_groups_table.png
   :width: 700

   The list of person groups in 3.3.

.. figure:: ../img/person_groups/person_groups_create.png
   :width: 700

   Creating a person group in 3.3.

Membership is one relationship seen from two sides: whether you add a person to a group in the
person form or in the group form, both stay in sync.
