/*
* DATAGERRY - OpenSource Enterprise CMDB
* Copyright (C) 2026 becon GmbH
*
* This program is free software: you can redistribute it and/or modify
* it under the terms of the GNU Affero General Public License as
* published by the Free Software Foundation, either version 3 of the
* License, or (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU Affero General Public License for more details.

* You should have received a copy of the GNU Affero General Public License
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/

import { CmdbDao } from '../../framework/models/cmdb-dao';
import { Right } from './right';
import {
  APIDeleteSingleResponse,
  APIInsertSingleResponse,
  APIUpdateSingleResponse
} from '../../services/models/api-response';

export class Group implements CmdbDao {

  public readonly public_id: number;
  public name: string;
  public label: string;
  public rights: Array<Right | any>;

}

/** A group the user form offers; disabled when it holds a right the caller lacks. */
export interface GroupSelectOption {
  public_id: number;
  label: string;
  disabled: boolean;
}

export interface GroupUsage {
  members: number;
  /** Members for whom this is their only group; a delete action applies only to them. */
  sole_members: number;
  ldap_default_group: boolean;
  /** Directory group DNs whose LDAP mapping names the group. */
  ldap_group_mappings: Array<string>;
  /** Assignments granting to the group; they are deleted with it. */
  assignment_ids: Array<number>;
  /** True while the LDAP settings name the group. */
  blocks_delete: boolean;
}

export interface GroupDeleteResponse extends APIDeleteSingleResponse<Group> {
  assignments_deleted?: number;
}

/** Changing a group's members writes the users' groups, so it needs the user edit right. */
export const GROUP_MEMBERS_EDIT_RIGHT = 'base.user-management.user.edit';

export interface GroupMembersChange {
  add?: number[];
  remove?: number[];
}

export interface GroupMembersChangeResponse {
  group_id: number;
  added: number[];
  removed: number[];
  /** Already where the change puts them: added but a member, removed but not one. */
  unchanged: number[];
  /** Changed users whose next LDAP login replaces this membership. */
  ldap_managed: number[];
}

/** A group create or update body; members carry only the changes. */
export type GroupSaveBody<T = Group> = T & { members?: GroupMembersChange };

/** The group create and update answers add the members block when members were sent. */
export interface GroupInsertResponse<T = Group> extends APIInsertSingleResponse<T> {
  members?: GroupMembersChangeResponse;
}

export interface GroupUpdateResponse<T = Group> extends APIUpdateSingleResponse<T> {
  members?: GroupMembersChangeResponse;
}

export interface GroupSaveResult<T = Group> {
  group: T;
  members: GroupMembersChangeResponse | null;
}

/** A user the group's Users field offers. */
export interface GroupMemberOption {
  public_id: number;
  label: string;
}

export interface GroupMembersChangeMessages {
  success: string;
  info: string;
  warning: string;
}
