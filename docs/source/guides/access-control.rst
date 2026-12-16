.. _access-control-list-anchor:

##############
Access control
##############

.. contents::
   :local:

An access control list (ACL) restricts the objects of a type to certain user groups.
This page shows how to set one up. How ACLs and system rights work together is
explained in :doc:`../concepts/permissions`; types are configured as described in
:doc:`model-types`.

.. admonition:: Cloud and self-hosted
   :class: edition

   Type ACLs are the 3.3 model: they apply to self-hosted installations until the
   self-hosted 3.4 release. DataGerry 3.4 (in the cloud now) has no type ACLs. They are
   replaced by **Access & Data Rules**, which restrict objects not only per type but per
   location, network, field value or person, and protect individual fields
   (:doc:`access-and-data-rules`, :doc:`../concepts/access-rules`). The upgrade to 3.4
   turns every activated ACL into scope roles and assignments that grant the same access,
   then removes the ACLs. In 3.4 a type no assignment names is visible to administrators
   only — unlike a 3.3 type without an ACL, which every group could reach.

.. list-table:: From 3.3 to 3.4
   :header-rows: 1
   :widths: 40 60

   * - 3.3
     - 3.4
   * - ACL step in the type builder
     - **Settings → Access & Data Rules → Scope Roles** and **Assignments**
   * - ACL permissions Create, Read, Update, Delete
     - Scope role operations **Create**, **View**, **Edit**, **Delete**
   * - Group listed in a type's ACL
     - Assignment of a scope role to the group, for every object or only matching objects
   * - ACL off: every group has access
     - No assignment: only the Administrator group has access
   * - ACL applies to Administrator too
     - The Administrator group always has full access
   * - **Settings → ACL** for one group
     - The group's page lists its assignments; **Explanation** shows why a user may
       (not) do something

ACL vs. system rights
=====================

ACLs refine system rights; they don't replace them. A group needs both:

* the system right for the action, for example ``base.framework.object.view``, and
* if the type's ACL is active, the matching ACL permission, here **Read**.

A group without the system right cannot perform the action even if the ACL lists
it. The ACL only adds restrictions.

An ACL grants four permissions, after the four basic operations on stored data:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Permission
     - Allows
   * - **Create**
     - Creating objects of the type.
   * - **Read**
     - Seeing objects of the type, in lists, the object view, search and exports.
       Without it the group also doesn't see the type itself *(3.3)*.
   * - **Update**
     - Changing objects of the type.
   * - **Delete**
     - Deleting objects of the type.

.. _acl-type-anchor:

Type ACL
========

Large CMDBs often hold information that only some teams may see. A type ACL makes
the objects of one type visible to certain groups and hides them from others. It
covers every kind of access to the objects, including search and export.

.. list-table:: Access to the objects of a type
   :header-rows: 1
   :widths: 60 40

   * - Configuration
     - Access
   * - No ACL defined
     - Every group has access.
   * - ACL deactivated
     - Every group has access.
   * - ACL active, group not listed
     - No access.
   * - ACL active, group listed without the permission for the operation
     - No access for that operation.
   * - ACL active, group listed with the permission for the operation
     - Access.

The ACL applies to every group, including **Administrator**.

Configure a type ACL
--------------------

#. Open the type in the type builder and go to the **ACL** step.
#. Turn on **ACL activated**. While it is off, the settings are greyed out.

   .. figure:: ../img/acl/object_type_builder_acl_protected.png
      :width: 600

      The ACL step with the ACL deactivated.

#. Add groups and select the permissions for each.

   .. figure:: ../img/acl/object_type_builder_acl_setup.png
      :width: 600

      Adding a group to the ACL.

#. The added groups appear in the list below, where you can change their
   permissions. Save the type.

   .. figure:: ../img/acl/object_type_builder_acl_example.png
      :width: 600

      A type ACL with groups.

A group can appear only once in an ACL; you cannot list the same group twice with
different permissions.

If you deactivate the ACL later, its entries are kept but no longer applied.

.. warning::

   An active ACL without any group grants nobody access. DataGerry refuses to delete
   a group if it is the only group an active ACL grants access to, because the type
   and its objects would then be unreachable for everyone.

Check the ACLs of a group
=========================

In 3.4 this page is replaced: editing a group shows **Access & Data Rules assignments of**
the group, and editing a user shows them for each of the user's groups.


**Settings → ACL** (Object ACL Management) shows, for one group, every type with
whether its ACL is active and which permissions the group has. Select the group at
the top. With ``base.framework.type.edit`` you can open a type's ACL from there. The
same table is shown when you edit a user, for the user's group.
