.. _access-rules-anchor:

#######################
How access works in 3.4
#######################

|since-340|

.. contents::
   :local:

DataGerry 3.4 replaces the type ACLs of 3.3 with **Access & Data Rules**: rules that decide, per
object and per field, who may view, create, edit and delete. This page explains the model with one
running example. The tasks are in :doc:`../guides/access-and-data-rules`; users and groups are
covered in :doc:`permissions` and :doc:`../guides/users-and-groups`.

.. admonition:: Cloud and self-hosted
   :class: edition

   Access & Data Rules are part of DataGerry 3.4, which is released in the cloud. Self-hosted
   installations still run 3.3 with one group per user and type ACLs
   (:doc:`../guides/access-control`); they get Access & Data Rules with the self-hosted 3.4 release.
   The upgrade converts the old configuration, see `What the upgrade to 3.4 does`_.

Three questions
===============

Every access decision answers three questions, each with its own building block:

.. list-table::
   :header-rows: 1
   :widths: 22 30 48

   * - Question
     - Building block
     - Where you set it
   * - **What** may the user do?
     - **Permissions** (system rights) such as ``base.framework.object.edit``
     - On the user group, as in 3.3 (:doc:`permissions`).
   * - **Which objects** may the user do it on?
     - **Assignments**: a **scope role** given to a user group, limited to a **scope**
     - **Settings → Access & Data Rules → Scope Roles** and **Assignments**.
   * - **Which fields** may the user write?
     - **Field classes** on fields, and the field classes a scope role may write
     - **Field Classes** and **Field Protection**; **Field Rules** fill fields automatically.

An action succeeds only if every layer allows it. A user without ``base.framework.object.edit``
cannot edit any object, whatever their assignments say; a user with the right edits only the
objects an assignment of one of their groups gives them for **Edit**.

**Deny by default.** Outside the **Administrator** group, a user reaches only the objects of Types
that an assignment of one of their groups names. A Type no assignment names is visible to the
administrators only — its objects, and the Type itself, are hidden from everyone else.

.. figure:: ../img/access/access_object_explain.png
   :width: 700

   Deny by default: the *user* group has no assignment for this server, so it has no access.

**The Administrator group** holds every access without any assignment: every operation on every
Type, every regular field and every field class. You cannot create assignments for it. An
assignment that the upgrade to 3.4 translated from an old type ACL may still name it in the list;
it has no effect and can be deleted. The only fields
an administrator cannot write are fields of the built-in class ``system`` (see `Field classes`_).

The running example
===================

The rest of this page follows one setup: an operations team in **Fulda** and **Kassel** that keeps
an ISO 27001 check on its servers and switches.

* **Locations:** Fulda (with RZ1 and Lager below it) and Kassel.
* **Types:** ``server`` and ``switch``, both with

  * ``hostname`` — required, pattern ``^[a-z0-9-]+$``, audit relevant,
  * ``mgmt_ip`` — required, audit relevant,
  * ``responsible_person`` — a person selector.

* **Global section template "ISO check"**, used in both Types, with

  * ``iso27001_checked`` — checkbox, field class ``compliance``, required,
  * ``iso27001_checked_on`` (date) and ``iso27001_checked_by`` (person selector) — field class
    ``system``, so only the server writes them.

* **Users:** ``admin``, ``operator1`` (groups *staff* and *inventory*) and ``auditor1`` (groups
  *staff* and *security*).

.. list-table:: Groups, permissions and assignments
   :header-rows: 1
   :widths: 14 16 30 40

   * - Group
     - Members
     - Permissions
     - Assignments (scope role → scope)
   * - **Administrator**
     - admin
     - ``base.*``
     - None needed: the group holds every access.
   * - **staff**
     - operator1, auditor1
     - ``base.framework.object.view``, ``.add``, ``.edit`` and the read rights of the predefined
       **User** group
     - ``directory`` → every object (view persons and person groups)
   * - **inventory**
     - operator1
     - none
     - ``operator`` → objects within location Fulda
   * - **security**
     - auditor1
     - none
     - ``security-auditor`` → every object

.. list-table:: Scope roles
   :header-rows: 1
   :widths: 20 24 18 38

   * - Scope role
     - Types
     - Operations
     - Field access
   * - ``operator``
     - server, switch
     - View, Create
     - Write all regular fields; no field class.
   * - ``security-auditor``
     - Every Type
     - View, Edit
     - No regular fields; field class ``compliance``.
   * - ``directory``
     - Person, Person group
     - View
     - — (needed only for Create or Edit)

*staff* gives its members the permissions, *inventory* and *security* give them objects. Neither
alone is enough: *staff* has no assignment for servers, and *inventory* has no permission. Together
they decide what each user reaches:

.. list-table:: Who may do what with a server
   :header-rows: 1
   :widths: 22 26 26 26

   * -
     - Server in Fulda
     - Server in Kassel
     - ``iso27001_checked``
   * - **admin**
     - view, create, edit, delete
     - view, create, edit, delete
     - write
   * - **operator1**
     - view, create
     - not visible
     - read only (cannot set it)
   * - **auditor1**
     - view, edit
     - view, edit
     - write — and nothing else

The two field rules of the example, ``iso27001-stamp`` and ``iso27001-invalidate``, are described
in `Field rules`_.

Users in several groups
=======================

In 3.4 a user belongs to **one or more** user groups, all of equal standing; there is no primary
group. What a user may do is the **union** of their groups:

* **Permissions** add up. A right is held when any group holds it, directly or through a ``.*``
  wildcard.
* **Assignments** add up. An object is reachable for an operation when any assignment of any of
  the user's groups grants it.
* Nothing denies. A further group can only add access, never take it away.

This makes it possible to split *what* from *where*, as in the example: a group like *inventory*
that carries only assignments and no permissions narrows nothing on its own, but combined with
*staff* it decides which objects operator1 reaches.

A user must keep at least one group. Only an administrator may put a user into the
**Administrator** group, and nobody can put users into groups that hold more than they hold
themselves. See :doc:`../guides/users-and-groups`.

Scope roles and assignments
===========================

A **scope role** describes a job, independent of who does it and where:

* **Types** — a list of Types, or **Every Type** (including Types created later).
* **Operations** — any of **View**, **Create**, **Edit** and **Delete**; one set for all its
  Types.
* **Field access** — needed when the role grants Create or Edit: **Write all regular fields**
  (fields without a field class), the **field classes** it may write, or both.

An **assignment** gives a scope role to one user group, for a **scope**:

* **Every object** of the role's Types, or
* **Only matching objects** — a list of conditions an object must all match.

The same group, role and scope can be stored only once. Several assignments for one group add up,
so "Fulda *or* Kassel" is two assignments, or one assignment without a location condition.

The scope language
------------------

A scope is a list of conditions; an object must match **all** of them. There is no "or" inside one
scope — use a second assignment. A scope holds at most 50 conditions.

.. list-table:: Condition kinds
   :header-rows: 1
   :widths: 26 74

   * - Condition
     - Matches
   * - **Within a location**
     - The location (given by its object ID) and every object placed in it or below it. "Within
       Fulda" includes Fulda, RZ1, Lager and everything placed there.
   * - **In a network**
     - Objects with an IPAM interface row in the network: a subnet or supernet (by object ID), or
       a CIDR range such as ``10.20.0.0/16`` (IPv4 or IPv6). Plain IP text fields such as
       ``mgmt_ip`` do not count — only IPAM interfaces do.
   * - **Related to an object**
     - Objects linked to that object by an object relation, in either direction; optionally only
       by one relation.
   * - **Field value**
     - A comparison on one field of the role's Types.
   * - **Author**, **Last editor**, **Created**, **Last edited**
     - A comparison on the object's own keys.

A field condition compares with an operator that fits the field's kind:

.. list-table:: Operators by field kind
   :header-rows: 1
   :widths: 34 66

   * - Field kind
     - Operators
   * - Text, text area, link
     - is, is not, is one of, is none of, contains, starts with, is set, is empty
   * - Select, radio, reference, person (single), Author, Last editor
     - is, is not, is one of, is none of, is set, is empty
   * - Number
     - is, is not, is one of, is none of, is less than, is at most, is greater than, is at least,
       is between, is set, is empty
   * - Date, Created, Last edited
     - is, is not, is less than, is at most, is greater than, is at least, is between, is set,
       is empty
   * - Checkbox
     - is, is not (Checked / Not checked), is set, is empty
   * - Person (several)
     - contains, is set, is empty

Password and location fields, and fields inside a multi-data section, cannot be compared. The
Types of a role must agree on the kind of a compared field.

Instead of a fixed value, a condition can compare with something that depends on the user or the
day:

* **The member's own person** / **The member's person groups** — on a person selector. They resolve
  for each member of the group to the person linked to their user and to the person groups
  mirrored from their user groups (see `Person and group sync`_). A member without a linked person
  matches nothing.
* **Me, the signed-in user** — on Author and Last editor.
* **Days before today** (0 is today) and **Now** — on dates.

Missing values never grant access: **is not** and **is none of** do not match an empty or missing
field, nor a value stored with the wrong type.

In the example, ``operator`` within Fulda is one condition, **Within a location** = Fulda. A scope
"objects I am responsible for" would be ``responsible_person`` **is** *The member's own person*.

Create, edit, move and delete
-----------------------------

Each operation is judged on the state of the object it affects:

.. list-table::
   :header-rows: 1
   :widths: 18 82

   * - Operation
     - Judged on
   * - View
     - The stored object. Lists, search, exports and counts filter in the database before
       paginating, so pages stay full and totals are correct.
   * - Create
     - The object as it would be saved.
   * - Edit
     - The object **before and after** the change. Both states must be in a scope that grants
       Edit — nobody can move an object out of their reach or into someone else's.
   * - Delete
     - The stored object.

For Create and Edit, every **changed** field must also be writable (see `Field classes`_). Only
fields whose value really changes count, so a form that sends all other fields unchanged is fine;
an edit that only fills an empty field with its default value does not count as writing it either.

Field classes
=============

A **field class** is a named protection class, such as ``compliance``. A field carrying it can only
be written through a scope role that lists the class. A field without a class is a **regular
field**, written by roles with **Write all regular fields**.

The built-in class ``system`` cannot be granted at all: no user, not even an administrator, writes a
``system`` field. Only the server writes it — through field rules or the person sync. Only an
administrator may move a field into or out of ``system``.

Field classes are set per field under **Field Protection**, where each field appears once, where it
is defined: on its Type or on its global section template (a template field applies to every Type
using it). Field Protection also sets

* **Audit relevant** — a flag field rules can react to,
* **Required** — the field must have a value, and
* **Pattern** — a regular expression the whole value must match.

The field class and the audit flag are set only here; the type builder shows them read-only with
a pointer to Field Protection. Required and pattern can still also be set in the type builder.

Field validation
----------------

Validation runs on every write, for everyone:

* **Pattern** — a new or changed value must match, also for administrators. A value the object
  already had is not judged again.
* **Required** on a regular field — saving without a value is refused.
* **Required** on a classed field — enforced only for users who may write that class. Others save
  without it and get a warning instead: *'iso27001_checked' is required for whoever may write the
  field class 'compliance' - left empty*.
* **Required** on a ``system`` field — never required of a user.

Field rules
===========

A **field rule** lets the server fill fields when a user changes other fields. A rule has

* **Types** — a list, or every Type; it may only set fields all of them have,
* **Start when** — *one of these fields changes*, *any audit-relevant field changes* or *any field
  of a field class changes*,
* an optional **Exception** — skip the rule when the same change also touches certain fields,
* **Fill** — fields with a fixed value, **Empty**, **The time of the change** or **The person of the
  user making the change**.

Rules run after the access check, as the server: they may write ``system`` fields and fields the
user could not write. Their values must still pass validation, so a rule never empties a required
field or breaks a pattern. Rules run in the order of their IDs, each at most once, and only on the
user's own change — what one rule sets never starts another (no chaining). Two active rules cannot
set the same field on the same Types, and no rule may set location or network fields or a field an
assignment's scope compares. The object log records which rule changed which field.

The example uses two rules:

``iso27001-stamp``
   Start when ``iso27001_checked`` changes. Fill ``iso27001_checked_on`` with *The time of the
   change* and ``iso27001_checked_by`` with *The person of the user making the change*.

``iso27001-invalidate``
   Start when any audit-relevant field changes, except when the same change touches
   ``iso27001_checked``. Fill ``iso27001_checked`` with *Not checked*.

When ``hostname`` or ``mgmt_ip`` changes, the check is withdrawn; the date and person stay as the
record of the last check. (The invalidation rule cannot also empty them: the stamp rule already
sets those fields on the same Types.)

What happens when …
===================

Each case below is the running example, checked against the 3.4 code. Messages are quoted as the
server returns them; ``<id>`` stands for the Type's public ID.

Access
------

**operator1 creates a server in Fulda/RZ1.** Allowed. *staff* gives the permission, the ``operator``
assignment of *inventory* gives Create within Fulda, and the new object lies there.

**operator1 creates a server with** ``iso27001_checked`` **set.** Refused — ``operator`` writes no
field class: *You may not write the fields iso27001_checked of objects of Type <id>!*

**operator1 edits a server.** Refused, even in Fulda — ``operator`` has no Edit: *You may not edit
objects of Type <id>!*

**auditor1 ticks** ``iso27001_checked`` **and saves the whole form.** Allowed. Only the changed field
counts, and ``security-auditor`` writes ``compliance``. The stamp rule fills the date and person.

**auditor1 changes** ``hostname``. Refused — ``security-auditor`` writes no regular fields:
*You may not write the fields hostname of objects of Type <id>!*

**A user who may edit objects within Fulda moves a server to Kassel.** Refused. The state after the
change is outside the scope: *You may not edit objects of Type <id>!*

**operator1 opens the server list with 50 rows per page.** Only Fulda servers appear; pages are full
and the total counts only what operator1 may view. Kassel servers do not appear in search, exports
or reports either, and opening one directly is refused.

Field rules and validation
--------------------------

**auditor1 ticks the ISO check.** ``iso27001_checked_on`` gets today's date and
``iso27001_checked_by`` auditor1's person — if the person sync links a person to auditor1;
otherwise it stays empty. Unticking it also counts as a change and stamps again.

**admin changes** ``mgmt_ip`` **on a checked server.** ``iso27001-invalidate`` runs and clears
``iso27001_checked``. The object log names the rule and what it changed.

**operator1 creates a server and leaves** ``iso27001_checked`` **empty.** Saved, with the warning that
the field is required for whoever may write ``compliance``.

**Anyone, admin included, saves** ``hostname`` **= "SRV_01".** Refused: *Value of field 'hostname'
does not match the field's pattern '^[a-z0-9-]+$'*

Several groups
--------------

**operator1 is in staff and inventory.** staff supplies the permissions, inventory the objects —
operator1 reaches servers and switches in Fulda only, plus the persons through ``directory``.

**A user in two groups with different permissions** holds both sets.

Person and group sync
=====================

Scopes and field rules can refer to "the person of the user". That link comes from the **person
sync**, set up under **Access & Data Rules → Info & settings → Sync settings**:

* **Person sync** (users → persons) keeps one person object for each user, in a default person
  Type (with per-user overrides). It creates a new person for a user without one — it does not
  match existing persons by name or email. Display name, first name, last name and email are copied
  from the user and are read-only on the person, as is its active state: the person is active
  exactly while its user is. A deleted user's person is deactivated and unlinked; references to it
  stay.
* **Group sync** (user groups → person groups) needs the person sync. It keeps a person group for
  each user group, whose members are the persons of the group's users. You can map a user group to
  an existing person group on the **Groups** page; there is no automatic matching by name. Persons
  added to a mirrored person group by hand stay, but get no user group from it — the sync works in
  one direction only.

In the example, with both syncs on:

* operator1 and auditor1 each have a linked person, so the stamp rule can name auditor1 and a scope
  on *The member's own person* resolves.
* Adding auditor1 to *security* under **Settings → Users** makes their person a member of the person
  group mirroring *security*. Adding a person to that person group in the CMDB gives the user
  nothing.
* Removing auditor1 from their last group is refused: *it is the user's only group*.
* A person without a user account (an external contractor) can be a member of a mirrored person
  group; the sync leaves it alone, and it gets no access.
* Deleting the *security* user group leaves its person group with its name and members, no longer
  mapped and editable again.

History, explanation and preview
================================

* **Change History** records every change to the rules — who, when, what, before and after, and an
  optional comment. Entries cannot be changed. With ``base.access.history.export`` you can export
  them as JSON or CSV and set how long they are kept.
* **Explanation** answers, for one user and one object, what the user may do and why: the user's
  groups, the assignments that apply, whether each condition is met, and the access to each field.
  In the object view, **Who may do what here?** shows the same per user group.
* **Preview** counts, before you save an assignment or a rule, the objects it would give the group,
  per Type, with examples, what the group gains and loses and warnings such as *The scope matches no
  object*. It counts only objects you may view yourself.

.. figure:: ../img/access/access_explanation.png
   :width: 800

   An explanation: the user's group, the two assignments for the object's Type — one applies, one
   does not — and the result per action (test data).

Who may change the rules
========================

Editing the rules has its own permissions under ``base.access`` (see :doc:`../reference/rights`):
``view``, and ``edit`` rights for field classes, field protection, scope roles, assignments and
field rules. Two safeguards keep people from granting themselves more:

* Nobody but an administrator can give a group they belong to more than they hold themselves.
* ``base.access.assignment.delegate`` allows assignments only within one's own access — for example
  a team lead handing out what their own team may do.

A field rule writes as the server, so its author must be able to write the fields it sets.

What the upgrade to 3.4 does
============================

The 3.4 update converts the 3.3 configuration when DataGerry starts:

* **Groups per user** — every user's single group becomes their list of groups; effective rights
  stay the same.
* **Type ACLs** — every *activated* type ACL becomes scope roles (named like *view, edit on 3
  Types (translated from the type ACL)*) and assignments for every object, given to the groups the
  ACL listed. The update checks that every group keeps exactly the access the ACLs gave it and
  stops otherwise. Afterwards the ACL settings are removed from the Types; type ACLs no longer exist.
* **Rights** — groups that could edit Types (``base.framework.type.edit`` or a wildcard above it)
  get ``base.access.view``, because they used to manage ACLs. Rights without effect and the person
  rights are removed; persons and person groups are objects and use the object rights. The
  predefined **User** group gets the new default rights if its rights were unchanged.

.. warning::

   **Deny by default changes what non-administrators see.** In 3.3 a Type without an activated ACL
   was open to every group. In 3.4 such a Type is visible to the **Administrator** group only, until
   an assignment names it — this includes the Person and Person group Types, without which person
   names and pickers stay empty. After the upgrade, create assignments for every group that needs
   objects, for example one role with **View** on **Every Type** for a read-only group. The
   DataGerry log lists the Types concerned.
