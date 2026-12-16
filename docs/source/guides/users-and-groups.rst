################
Users and groups
################

.. contents::
   :local:

This page shows how to create users and user groups and how to give a group its
rights. It assumes you know how users, groups and rights relate
(:doc:`../concepts/permissions`). All rights are listed in :doc:`../reference/rights`.

User management is under the **Settings** menu (gear icon), section
**User Management**: **Groups**, **ACL**, **Users** and **Rights**. In 3.4 the section
holds **Groups** and **Users**; the rights list is **Settings → System → Permissions**,
and **ACL** is replaced by **Access & Data Rules** (:doc:`access-and-data-rules`).

.. admonition:: Cloud and self-hosted
   :class: edition

   DataGerry 3.4 (in the cloud now; self-hosted with the 3.4 release) lets a user belong to
   several groups and keeps persons in sync with users. Self-hosted 3.3 installations have
   one group per user. The differences are marked below |since-340|.

.. _users-anchor:

Users
=====

.. admonition:: Cloud and self-hosted
   :class: edition

   In the cloud, users come from the Service Portal: you invite and remove them
   there, and they appear in DataGerry after their first login. The **Users** list
   shows them, but there is no **Add** button and no password change. In 3.3 the user
   form is read-only; in 3.4 you can still change a cloud user's **Groups** (and
   whether the user is active) — user name and email are *Managed in the DataGerry
   Service Portal*. See :doc:`../cloud/users`. The rest of this section applies to
   self-hosted installations.

**Settings → Users** lists all users with their basic details and group. Each row
has actions to edit the user, change the password and delete the user.

Create a user
-------------

#. Open **Settings → Users** and click **Add**.
#. Fill in the form and click **Save**.

.. figure:: ../img/users/user_create.png
   :width: 600

   The form for a new user.

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Field
     - Meaning
   * - **Username**
     - Required. The unique name the user logs in with.
   * - **Email**
     - Optional contact address.
   * - **Password**
     - Required for local users. It must pass the strength check shown below the
       field.
   * - **Firstname**, **Lastname**
     - Optional. Used to display the user.
   * - **Authenticator**
     - Required. How the user logs in: ``LocalAuthenticationProvider`` (user name and
       password stored in DataGerry) or ``LdapAuthenticationProvider`` (password
       checked against an LDAP directory, self-hosted only). See
       :doc:`authentication`.
   * - **Group** (3.3) / **Groups** (3.4)
     - Required. The user group whose rights the user gets. New users default to
       **User**. In 3.4 this is a multi-select: pick one or more groups; the user gets
       the rights and assignments of all of them. Groups that hold rights you don't hold
       yourself cannot be added.

Users authenticated by LDAP usually don't need to be created by hand: the LDAP
provider creates them at their first login (:doc:`authentication`).

Edit a user
-----------

Click the edit icon in the user list. Below the form, the edit page also lists the
object ACLs of the user's group (see :doc:`access-control`), if you hold
``base.framework.type.edit``. In 3.4 it lists the **Access & Data Rules assignments** of
each of the user's groups instead, if you hold ``base.access.view``.

.. figure:: ../img/users/user_edit_groups.png
   :width: 800

   A cloud user in 3.4: the multi-select **Groups** with a second group added (not yet saved),
   and the assignments of the saved group. The email address is blurred.

To change a password, use the key icon in the user list or **Change Password?** on
the user's own page. Passwords of LDAP users are managed in the directory and cannot
be changed in DataGerry.

Users without ``base.user-management.user.edit`` can still change their own first
name, last name, email and picture, but not their user name, group or authenticator.

User restrictions
-----------------

* The initial **admin** user (public ID 1) cannot be deleted. Its delete icon is
  hidden. In 3.4 it also always stays in the **Administrator** group.
* In 3.3 a user belongs to exactly one group. In 3.4 a user belongs to one or more
  groups and must keep at least one.
* In 3.4 only an administrator may add users to the **Administrator** group or change an
  administrator's groups, password or other administrative fields, and the last active
  administrator cannot be deactivated, deleted or removed from the group.

.. _user-groups-anchor:

User groups
===========

**Settings → Groups** lists all groups. From the list you can see a group's users,
edit it and delete it.

.. figure:: ../img/user_groups/user_groups_overview.png
   :width: 600

   The list of user groups.

The two predefined groups, **Administrator** and **User**, cannot be deleted (in 3.4 on
a self-hosted installation only **Administrator** is protected). The
**Administrator** group always keeps the master right ``base.*``; saving it without
that right is refused *(3.3)*.

Create a group
--------------

#. Open **Settings → Groups** and click **Add**.
#. Enter the fields below and select the group's rights.
#. Click **Save**.

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Field
     - Meaning
   * - **Name**
     - Required. The internal identifier of the group.
   * - **Label**
     - The display name shown in lists and selections.
   * - **Rights** (3.4: **Permissions**)
     - The system rights the members get. See :ref:`group-rights`. In 3.4 you cannot
       grant rights you do not hold yourself; they are marked *Not held by you*.
   * - **Users** (3.4)
     - The members of the group. Changing members here needs
       ``base.user-management.user.edit``.

.. figure:: ../img/user_groups/user_groups_create.png
   :width: 600

   The form for a new user group in 3.3.

.. figure:: ../img/user_groups/user_groups_edit_assignments.png
   :width: 800

   A group in 3.4: its **Permissions**, its **Users** and its Access & Data Rules assignments
   (test data).

Delete a group
--------------

When you delete a group that still has members, choose what happens to them:

* **Move users to group** — the members move to the group you select.
* **Delete all users in this group** — the members are deleted. Not possible if the
  initial **admin** user is a member.

In 3.4 members who are also in other groups simply lose this group. The choice applies
only to the users for whom it is their **only** group: **Move users to group** or
**Delete these users**. The group's Access & Data Rules assignments are deleted with it
(which needs ``base.access.assignment.edit``), and a person group mapped to it stays,
with its name and members, but is no longer mapped.

The delete is refused while the group is still needed elsewhere:

* it is the only group an active type ACL grants access to (3.3 only; the type and its
  objects would become unreachable for everyone), or
* it is the default group or part of a group mapping of the LDAP provider.

In 3.3, if the group appears in a type ACL next to other groups, only its ACL entry is
removed.

.. _person-sync-users-anchor:

Persons for users and groups
============================

|since-340| In 3.4 DataGerry can keep a person object for every user and a person group
for every user group, so that access rules and field rules can refer to "the person of
the signed-in user". Switch it on under **Settings → Access & Data Rules → Info &
settings → Sync settings** (``base.user-management.sync.edit``); the steps are in
:doc:`access-and-data-rules`.

With the sync on:

* The user's page links to their person (**Person #N**); a **Sync pending** badge means
  the person is not up to date yet.
* The person's name, email and active state come from the user and cannot be changed
  on the person. A deactivated user's person is deactivated; a deleted user's person
  stays as a deactivated former user, unlinked and out of every mapped person group.
* With the group sync on, adding a user to a group in **Settings → Users** or on the
  group page adds their person to the mapped person group. The **Groups** list has a
  **Person group** column to **Map** a user group to an existing person group. The sync
  works from users to persons only: adding a person to a person group gives the user no
  group.

LDAP and several groups
-----------------------

|since-340| On each LDAP login, DataGerry replaces only the groups that the LDAP group
mapping (or the LDAP default group) decides; groups you added by hand stay. The
**Administrator** group is never taken this way from the initial admin user or from the
last active administrator.

.. _group-rights:

Choose the rights of a group
============================

Rights are named hierarchically. Granting a right that ends in ``.*`` grants every
right below it:

::

   base.*                          all rights
   base.framework.*                the whole framework
   base.framework.object.*         everything about objects
   base.framework.object.view      viewing objects only
   base.framework.object.add       adding objects only

**Settings → Rights** (3.4: **Settings → System → Permissions**) lists every right with
its description, its level (3.3 only) and the groups that hold it. The full list is also in :doc:`../reference/rights`.

.. figure:: ../img/user_groups/settings_menu.png
   :width: 250

   The Settings menu in 3.4 (cloud): **Access & Data Rules** and **Permissions** under
   **System**.

.. figure:: ../img/user_groups/permissions_list.png
   :width: 800

   **Permissions** in 3.4: each right with its description and the number of groups holding it.

Minimum rights for the web interface
------------------------------------

A group needs a few read rights for the web interface to work. The predefined
**User** group is a good starting point; it holds:

::

   base.framework.object.*
   base.framework.type.view
   base.framework.category.view
   base.framework.log.view
   base.framework.rack.view
   base.framework.relation.view
   base.framework.objectRelation.view
   base.user-management.user.view
   base.user-management.group.view
   base.docapi.template.view

For a read-only group, replace ``base.framework.object.*`` with
``base.framework.object.view``.

In 3.4 rights are not enough to see objects: outside the **Administrator** group, a group
also needs assignments under **Access & Data Rules** for the Types its members work with
— including the Person and Person group Types, or person names and pickers stay empty.
See :doc:`access-and-data-rules`. The 3.4 **User** group holds a different default set,
listed in :doc:`../concepts/permissions`.

Some menu entries need specific rights: **Users** needs ``base.user-management.user.*``,
**Groups** and **Rights** need ``base.user-management.group.view``, **ACL** needs
``base.framework.type.view`` and **Object Logs** needs ``base.framework.log.view``.
