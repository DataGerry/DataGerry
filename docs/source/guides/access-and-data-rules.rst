.. _access-and-data-rules-anchor:

###################
Access & Data Rules
###################

|since-340|

.. contents::
   :local:

This page shows how to set up who may view, create, edit and delete which objects and fields. It
assumes you know the model from :doc:`../concepts/access-rules` and builds the running example from
there: an operations team in Fulda and Kassel with an ISO 27001 check. Users and groups are set up
as described in :doc:`users-and-groups`.

.. admonition:: Cloud and self-hosted
   :class: edition

   Access & Data Rules are available in the cloud with DataGerry 3.4. Self-hosted installations run
   3.3 until the self-hosted 3.4 release and restrict objects with type ACLs instead
   (:doc:`access-control`).

Open Access & Data Rules
========================

Open **Settings** (gear icon) → **System** → **Access & Data Rules**. You see the entry if you hold
``base.access.view`` or one of the ``base.access`` edit rights (:doc:`../reference/rights`).

The page has five tabs, numbered in the order you usually configure them:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - Tab
     - Shows
   * - **1 Field Classes**
     - Named groups of fields a scope role can be allowed to write.
   * - **2 Field Protection**
     - Every field once, where it is defined, with its field class, **Audit relevant**,
       **Required** and **Pattern**.
   * - **3 Scope Roles**
     - Which Types a role covers, its operations and the fields it may write.
   * - **4 Assignments**
     - Which user group holds which scope role, for which objects.
   * - **5 Field Rules**
     - Fields the server fills when someone changes other fields.

In the header:

* **Rule wizard** creates a scope role and an assignment in one go (see `Use the rule wizard`_).
* **Info & settings** opens **Explanation**, **Change History** and **Sync settings**.
* **Help** starts a short guided tour with an example.

The **All user groups** selector to the right of the tabs filters **Field Protection**,
**Assignments** and **Field Rules** to one group; Field Protection then adds the column **User group
may** (*Write*, *Read only*, *Set by the system* or *No access*). It needs
``base.user-management.group.view``.

.. figure:: ../img/access/access_overview.png
   :width: 800

   The Assignments tab, filtered to one user group (test data).

Every dialog has an optional **Comment**, which is kept in the change history.

.. warning::

   Outside the **Administrator** group, users only reach Types an assignment names. Before you
   rely on a new group, give it its assignments — and for person pickers to work, a **View**
   assignment on the Person and Person group Types.

Prepare the groups
==================

Create the user groups under **Settings → Groups** (:doc:`users-and-groups`):

* **staff** with the object permissions ``base.framework.object.view``, ``.add`` and ``.edit`` and
  the read rights of the predefined **User** group,
* **inventory** and **security** without permissions — they only carry assignments.

Then put ``operator1`` into *staff* and *inventory*, and ``auditor1`` into *staff* and
*security*, under **Settings → Users** in the user's **Groups** field.

Create a field class
====================

#. Open **Field Classes** and click **Add field class**.
#. Enter the **Name**, here ``compliance``, and a **Description**. The name cannot be changed later;
   ``system`` is reserved.
#. Optionally select **Fields** to put into the class right away (needs
   ``base.access.field.edit``) — here ``iso27001_checked`` of the template *ISO check*.
#. Click **Create**.

.. figure:: ../img/access/access_field_class.png
   :width: 600

   A new field class *compliance*, before any fields are put into it.

Set field protection
====================

#. Open **Field Protection**. Each field appears once: on its Type, or on its section template
   (**Defined on** *Section template: ISO check*, with the number of Types using it).
#. Click the edit icon of a field. The dialog shows the field name, its kind and the Types it is
   **Used on**.
#. Set:

   * **Field class** — a class, or none for a regular field. Only administrators can choose or
     remove **System**.
   * **Audit relevant** — field rules can react to changes of such fields.
   * **Required** and **Pattern** — a regular expression the whole value must match.

#. Under **Test the pattern**, enter **Sample values** (one per line) and click **Test**; each value
   shows *Matches*, *Does not match* or *Took too long*.
#. Click **Save**. A change on a template field applies to every Type using it.

.. figure:: ../img/access/access_field_protection.png
   :width: 600

   Field protection for the template field *Hostname*: audit relevant, required, a pattern and
   its test.

For the example:

.. list-table::
   :header-rows: 1
   :widths: 30 20 16 14 20

   * - Field
     - Field class
     - Audit relevant
     - Required
     - Pattern
   * - ``hostname`` (server, switch)
     - none
     - Yes
     - Yes
     - ``^[a-z0-9-]+$``
   * - ``mgmt_ip`` (server, switch)
     - none
     - Yes
     - Yes
     -
   * - ``iso27001_checked`` (ISO check)
     - ``compliance``
     - No
     - Yes
     -
   * - ``iso27001_checked_on``, ``iso27001_checked_by`` (ISO check)
     - System
     - No
     - No
     -

Create a scope role
===================

#. Open **Scope Roles** and click **Add scope role**.
#. Under **Basics**, enter a **Name** and a **Description**.
#. Under **Types**, choose **Coverage**: **Selected Types** and pick them, or **Every Type** (also
   Types created later).
#. Under **Operations**, tick **View**, **Create**, **Edit** and/or **Delete**.
#. Under **Field access** (required for Create or Edit), switch on **Write all regular fields**
   and/or choose **Field classes it may write**.
#. Click **Create**.

.. figure:: ../img/access/access_scope_role.png
   :width: 800

   The scope role *operator*: View and Create on *Server* and *Switch*, all regular fields.

For the example, create:

* ``operator`` — Selected Types *server*, *switch*; View, Create; **Write all regular fields**.
* ``security-auditor`` — Every Type; View, Edit; field class ``compliance``, no regular fields.
* ``directory`` — Selected Types *Person*, *Person group*; View.

A role that may create or edit without any field choice is refused: *A role that may create or edit
needs regular fields, a field class or both.* A role an assignment uses cannot be deleted without
deleting its assignments; the delete dialog lists them.

Create an assignment
====================

#. Open **Assignments** and click **Add assignment**.
#. Under **Who and what**, choose the **User group** and the **Scope role**, and optionally a
   **Description**.
#. Under **Objects**, choose **Every object** or **Only matching objects**.
#. For matching objects, click **Add condition** for each condition. Pick the condition — a field
   under **Field value**, a key under **Every object** (**Author**, **Last editor**, **Created**,
   **Last edited**) or a placement (**Within a location**, **In a network**, **Related to an
   object**) — then the **Operator** and the **Value**. An object must match all conditions.
#. Click **Check conditions** to validate them, and **Preview** to see what the group would get
   (`Check before you save`_).
#. Click **Create**. If the preview has warnings, confirm them with **Save**.

.. figure:: ../img/access/access_assignment.png
   :width: 800

   An assignment with a field condition after **Check conditions** (test data; a location
   condition works the same way).

For the example:

* *inventory* — ``operator`` — **Only matching objects**: **Within a location**, the object ID of
  Fulda.
* *security* — ``security-auditor`` — **Every object**.
* *staff* — ``directory`` — **Every object**.

The operator list offers only what fits the field's kind, and person and date fields offer
**Compare with** choices: *The signed-in member* (**The member's own person** or **The member's
person groups**), *Me, the signed-in user* for Author and Last editor, *Days before today* and *Now*
for dates. **Check conditions** judges the conditions against the role's Types before you save
and names each problem, for example *No Type of the scope role carries the field 'rack_unit'!*

**Saved filters** lets you **Save as filter…** a set of conditions under a name (e.g. *Fulda
servers*) and **Load filter…** it into another assignment. Loading copies the conditions; changing
or deleting the filter later changes no assignment.

Deleting an assignment asks you to type ``DELETE``.

Use the rule wizard
===================

The **Rule wizard** asks for a rule in six steps and saves the scope role and the assignment
together:

#. **Name and notes** — optional names and descriptions; left empty, a role name is suggested.
#. **Group** — the user group, with its number of members.
#. **Access** — what members may do (**View**, **Create**, **Edit**, **Delete**) and on which Types.
#. **Objects** — **Every object** or **Only matching objects** with conditions.
#. **Fields** — **Change all regular fields** and/or **Protected fields** (field classes).
#. **Review** — a summary with a **Change** button per row, how many objects and members the rule
   **Reaches**, and the preview. Click **Create rule**.

If a scope role with exactly these Types, operations and fields exists, the wizard reuses it — the
review says *The existing scope role "…" grants exactly this. The rule uses it instead of creating a
new role.* Otherwise it creates a new role. Either way exactly one assignment is created, and the
change history shows **Made by** *Rule wizard*.

**Example — "servers and switches in Fulda, view and create" for inventory:** Group *inventory*;
Access View and Create on Selected Types *server*, *switch*; Objects **Within a location** Fulda;
Fields **Change all regular fields**. If ``operator`` exists, the review offers to reuse it, and
saving adds only the assignment. Without it, the wizard creates a new role and the assignment.

The figures show the example on a test system without the Fulda data: the group is *User* and the
location is another one (object ID 1076).

.. figure:: ../img/access/rule_wizard_1_name.png
   :width: 700

   Step 1, **Name and notes**: the role name *operator* and two descriptions.

.. figure:: ../img/access/rule_wizard_2_group.png
   :width: 700

   Step 2, **Group**: the chosen group with its members.

.. figure:: ../img/access/rule_wizard_3_access.png
   :width: 700

   Step 3, **Access**: View and Create on *Server* and *Switch*.

.. figure:: ../img/access/rule_wizard_4_objects.png
   :width: 700

   Step 4, **Objects**: only objects within a location, given by its object ID.

.. figure:: ../img/access/rule_wizard_5_fields.png
   :width: 700

   Step 5, **Fields**: all regular fields, no field class.

.. figure:: ../img/access/rule_wizard_6_review.png
   :width: 800

   Step 6, **Review** (*Check and save*): the rule in plain words and its preview. Nothing is saved
   before **Create rule**.

Saving needs ``base.access.assignment.edit`` (or ``.delegate`` within your own access), and
``base.access.scoperole.edit`` when a new role is needed.

Create field rules
==================

#. Open **Field Rules** and click **Add Field Rule**.
#. Under **Basics**, enter a **Name** (a short lowercase ID that cannot be changed), a
   **Description**, and leave the **Status** active.
#. Under **Types**, choose **Selected Types** or **Every Type**. The rule can only fill fields all
   chosen Types have.
#. Under **Trigger**, choose **Start when**: *One of these fields changes*, *Any audit-relevant field
   changes* or *Any field of a field class changes*. Optionally switch on the **Exception** and
   choose what to **Skip when**.
#. Under **Fill**, add a row per field with its **Value**: *A fixed value*, *Empty*, *The time of
   the change* or *The person of the user making the change*.
#. Click **Check rule** to see how many objects it reaches, then **Create**.

.. figure:: ../img/access/access_field_rule.png
   :width: 700

   A field rule that stamps who changed the status and when — the same pattern as
   ``iso27001-stamp`` (test data).

For the example:

.. list-table::
   :header-rows: 1
   :widths: 20 30 22 28

   * - Name
     - Start when
     - Skip when
     - Fill
   * - ``iso27001-stamp``
     - One of these fields changes: ``iso27001_checked``
     - —
     - ``iso27001_checked_on`` = *The time of the change*; ``iso27001_checked_by`` = *The person of
       the user making the change*
   * - ``iso27001-invalidate``
     - Any audit-relevant field changes
     - One of these fields changes: ``iso27001_checked``
     - ``iso27001_checked`` = *A fixed value*, not checked

Two active rules cannot fill the same field on the same Types: *The field
'iso27001_checked_on' is already set by the Field Rule 1 on the same Types - one rule per field!*
That is why the invalidation rule only clears the check. You can only create a rule that fills
fields you could write yourself (administrators excepted).

Check before you save
=====================

**Preview** — in the assignment dialog and the wizard's review — counts the objects an assignment
would give the group, counted within what you may view yourself:

* **N object(s) reached**, **By Type**, **Examples** and **Members**,
* for a changed assignment, what the group **gained** and **lost**,
* warnings under **Check before saving**, for example *The scope matches no object*, *The scope
  matches every object of the role's Types - '*' would say the same*, or a person condition that
  resolves to nothing for some members (no linked person).

For the inventory assignment, the preview shows the Fulda servers and switches only — the same
objects operator1 then finds in the object lists. Click the magnifier of a saved assignment in the
**Assignments** tab to preview it again.

.. figure:: ../img/access/access_preview.png
   :width: 600

   The preview of a changed assignment: objects reached, members, gained and lost.

Explain why
===========

To find out why a user may or may not do something with an object:

* **Info & settings → Explanation** — select the **User** and the **Object** and click
  **Explain**. The answer lists the user's groups, the assignments for the object's Type with
  **Applies to** *Met* / *Not met*, the result per action, and under **Field access** each field
  with its access and the rule that sets it. Needs ``base.user-management.user.view``.
* In the object view, the icon **Who may do what here?** shows the same for every user group, with
  *Depends on the user* where a condition names the member. Needs ``base.access.view`` and
  ``base.user-management.group.view``.

.. figure:: ../img/access/access_explanation.png
   :width: 800

   **Explanation** for a user and a server: one assignment applies, the other's condition is not
   met (test data).

.. figure:: ../img/access/access_object_explain.png
   :width: 700

   **Who may do what here?** in the object view: the Administrator group holds everything, a group
   without an assignment has no access.

Explaining operator1 on a server in Kassel shows that the ``operator`` assignment does not apply —
its location condition is not met — so no action is allowed. For auditor1 on any server, **Field access** lists
``iso27001_checked`` as writable and ``hostname`` as read only.

Set up the person and group sync
================================

Scopes on *The member's own person* and fill values like *The person of the user making the change*
need each user to have a linked person.

#. Open **Info & settings → Sync settings** (needs ``base.user-management.sync.edit``).
#. Under **Person sync**, choose the **Default person Type** and, if needed, **Type overrides** for
   certain users.
#. Switch on **Person sync (users → persons, synced fields read-only)**. Each user gets a person;
   display name, first name, last name, email and the active state are copied and cannot be changed
   on the person.
#. Under **Group sync**, choose the **Default person group Type** and switch on **Group sync (mapped
   user groups → person groups, synced members read-only)**. This part saves as soon as you change
   it.
#. To use an existing person group for a user group, open **Settings → Groups** and use **Map** in
   the **Person group** column.

**Dry run** lists the persons new settings would move to another Type, without saving; **Run sync**
runs the sync again for all users.

In the example, after switching both on, auditor1's ticked ISO check names their person, and adding
auditor1 to *security* makes their person a member of the person group of *security*. The sync works
from users to persons only: adding a person to a mirrored person group in the CMDB gives that user
no group.

Typical messages
================

.. list-table::
   :header-rows: 1
   :widths: 48 52

   * - Message
     - Cause
   * - *You may not edit objects of Type 5!* (or *view*, *create*, *delete*)
     - No assignment of the user's groups grants the operation on the object — or, for an edit,
       on its state after the change.
   * - *You may not write the fields iso27001_checked of objects of Type 5!*
     - The user's roles do not write the field's class, or the field is regular and the role
       doesn't write regular fields.
   * - *'iso27001_checked' is required for whoever may write the field class 'compliance' - left
       empty*
     - A warning, not an error: the object was saved.
   * - *Value of field 'hostname' does not match the field's pattern '^[a-z0-9-]+$'*
     - The value breaks the field's pattern. Applies to everyone.
   * - *User group 1 is the administrator group - it holds every access without an assignment!*
     - Assignments for the Administrator group are not possible.
   * - *User group 4 holds scope role 2 with this scope already!*
     - The same assignment exists.
   * - *Scope role 3 would give a user group you are in more than you hold yourself: …*
     - Only administrators may widen their own groups' access.
   * - *Field class 'compliance' is the only field choice of scope roles 3 granting create or edit -
       give them another one first!*
     - Deleting the class would leave those roles without fields to write.
   * - *The field 'iso27001_checked' is set by the Field Rules 2 - no scope may compare it!*
     - Scopes cannot compare fields a field rule sets, and rules cannot set fields a scope compares.
   * - *The field class and the audit flag of the field 'hostname' are managed under Access & Data
       Rules - Field Protection: send them as stored, or leave them out!*
     - A Type was saved (for example through the REST API) with a changed class or audit flag.

Change history
==============

**Info & settings → Change History** lists every change to field classes, field protection, scope
roles, assignments and field rules, filterable by **User group** and **Kind**. The eye icon shows the
values before and after. With ``base.access.history.export`` you can **Export JSON**, **Export CSV**
and set the **Retention** (keep every entry, or 1 to 24855 days).

.. figure:: ../img/access/access_history.png
   :width: 800

   The change history (user names blurred).
