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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/

/** Mirrors the backend's export kinds. */
export enum ExportKind {
    Objects = 'objects',
    Types = 'types',
    CsvTemplate = 'csv_template',
    Document = 'document',
    Ipam = 'ipam',
    Configuration = 'configuration',
    AccessHistory = 'access_history'
}


/** Names a download when the server sends no filename. */
export interface ExportFallbackName {
    kind: ExportKind;

    /** Without the leading dot. Optional: the format list it comes from can miss. */
    extension?: string;
}
