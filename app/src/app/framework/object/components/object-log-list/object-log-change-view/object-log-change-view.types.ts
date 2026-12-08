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

export interface FieldChangeEntry {
    name: string;
    value?: unknown;
}

export interface FieldChangeRow {
    name: string;
    oldValue: unknown;
    newValue: unknown;
    added: boolean;
    removed: boolean;
    oldEmpty: boolean;
    newEmpty: boolean;
    /** Image sources when the values are icons; history keeps them as image data. */
    oldIconSrc: string | null;
    newIconSrc: string | null;
    /** The Field Rules that wrote the value. */
    ruleNames?: string[];
}
