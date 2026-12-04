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
*
* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import { Injectable } from '@angular/core';

@Injectable({
  providedIn: 'root'
})
export class ObjectSearchFilterService {
  /**
   * Build the base match stage for a set of type IDs.
   */
  public buildTypeMatch(typeIds?: number[]): any[] {
    if (!typeIds || typeIds.length === 0) {
      return [];
    }

    return [{ $match: { type_id: { $in: typeIds } } }];
  }

  /**
   * Builds a lightweight search pipeline for pickers that read raw object: it matches the
   * public id or any stored field value. A summary line is composed on read and is not stored, so it
   * cannot be matched directly - the field values it is built from can.
   * An empty term returns no stages, which leaves the caller's own criteria untouched.
   */
  public buildFieldValueSearchPipeline(searchTerm: string): any[] {
    const normalizedTerm = (searchTerm ?? '').toString().trim();

    if (!normalizedTerm) {
      return [];
    }

    const pattern = this.escapeRegExp(normalizedTerm);

    return [
      {
        $addFields: {
          public_id_string: { $toString: '$public_id' }
        }
      },
      {
        $match: {
          $or: [
            { public_id_string: { $regex: pattern, $options: 'i' } },
            { fields: { $elemMatch: { value: { $regex: pattern, $options: 'i' } } } }
          ]
        }
      }
    ];
  }

  /** What the user types is a literal, so its metacharacters must not act as regex operators. */
  private escapeRegExp(value: string): string {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }
}
