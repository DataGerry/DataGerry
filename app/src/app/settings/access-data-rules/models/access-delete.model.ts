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
/* ------------------------------------------------------------------------------------------------------------------ */

export interface AccessDeleteConfig {
    title: string;
    /** Lowercase, e.g. "field class" */
    itemType: string;
    itemName: string;
    warningTitle?: string;
    warningMessage?: string;
    /** What the backend changes or deletes along with it. */
    consequencesTitle?: string;
    consequences?: string[];
    /** Typed by the user and sent as `?confirm=`, where the route asks for it; exact, case included */
    confirmText?: string;
}

/** What a confirmed delete sends besides the id. */
export interface AccessDeleteConfirmation {
    comment: string;
    confirm: string;
}
