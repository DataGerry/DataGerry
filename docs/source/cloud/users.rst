##################
Users in the cloud
##################

.. contents::
   :local:

|cloud| In the cloud, user accounts live in the **Service Portal**: that is where people are
created, invited, assigned to subscriptions and removed, and where their passwords are checked.
What a user may *do* inside DataGerry is still decided in DataGerry, by groups, rights and — since
3.4 — Access & Data Rules; see :doc:`../concepts/permissions` and :doc:`../concepts/access-rules`.

On a self-hosted installation users are managed in DataGerry instead; see
:doc:`../guides/users-and-groups`.

Roles in the Service Portal
===========================

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Role
     - Can
   * - **Cloud**
     - Sign in to DataGerry Cloud, to the subscriptions selected for them. Cannot sign in to the
       portal.
   * - **Service Portal**
     - Everything a Cloud user can, plus sign in to the Service Portal and manage company settings
       — subscriptions, users, invoices, API tokens.
   * - **Company admin**
     - One Service Portal user per company is the company admin. The role can be transferred to
       another user; the company admin cannot be deleted before transferring it.

Add a user
==========

1. In the Service Portal, open **Users** and click **Create user**.
2. Enter first name, last name and e-mail address.
3. Under **Access**, choose:

   * **Invite by email** — the user receives a link to set their own password, or
   * **Set password** — you set an initial password and pass it on; the user can change it later.

4. Choose at least one **role**.
5. Under **Subscription access**, select the subscriptions the user may sign in to, or **All
   subscriptions**.
6. Click **Create**.

Each plan allows a certain number of active users per subscription; when it is reached, the portal
shows *User limit for this subscription reached*.

Change roles and access, resend the invitation, or delete the user from the actions in the user
list. A deleted user loses access to all subscriptions immediately.

What happens in DataGerry
=========================

The first time a user signs in to a subscription, DataGerry creates a matching user record in that
instance. From then on:

* The user signs in with their **e-mail address** and portal password.
* Their name, e-mail address and password are maintained in the portal. In DataGerry's user list
  there is no **Add** button and no password change; user name and email are marked *Managed in the
  DataGerry Service Portal*.
* **Groups, rights and access rules are managed in DataGerry**: groups under **Settings → Groups**,
  rights under **Settings → Permissions**, and which objects and fields a group reaches under
  **Settings → Access & Data Rules** (:doc:`../guides/access-and-data-rules`).

Groups of cloud users
---------------------

|since-340| Since DataGerry 3.4:

* On their first sign-in, a user joins the **Administrator** group if the Service Portal marks
  them as an administrator of the subscription, otherwise the **User** group. Afterwards the
  portal no longer changes their groups.
* An administrator can change a cloud user's **Groups** in DataGerry — **Settings → Users**, edit
  the user — and put them into several groups, as on a self-hosted installation.
* Members of **User** or your own groups only reach objects that Access & Data Rules assignments
  give their groups. Until you create assignments, they see no objects.
* The **Administrator** and **User** groups cannot be deleted in the cloud.

.. admonition:: Before 3.4
   :class: edition

   In 3.3, every cloud user was placed in the **Administrator** group on their first sign-in, and
   the user form — including the group — was read-only, so every cloud user had full rights in the
   subscriptions they could access. Users who signed in before the upgrade keep the groups they
   had, so they are still administrators until you change their groups.

Use **Subscription access** in the portal to control *which* instances someone can open.

Sign-in methods such as LDAP are not available in the cloud; the portal is the only identity
source. Two-factor authentication for the Service Portal is set up in each user's portal profile.
