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

import { CmdbDao } from './cmdb-dao';

export class CmdbLog implements CmdbDao {
  public readonly public_id: number;
  /** Null when the stored object picture cannot be read for this user. */
  public render_state: string | null;
  public user_name: string;
  public user_id: number;
  public version: string;
  public comment: string;
  public action: number;
  public action_name: string;
  public log_time: any;
  public changes: any;
  /** Only on an entry a Field Rule changed. */
  public rule_changes?: ObjectLogRuleChange[];
}

/** One value a Field Rule wrote on the logged write. */
export interface ObjectLogRuleChange {
  rule_id: number;
  rule_name: string;
  field: string;
  before: unknown;
  after: unknown;
}
