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
/* ------------------------------------------------------------------------------------------------------------------ */

/** Holds every access without an assignment; cannot be deleted. */
export const ADMIN_GROUP_ID = 1;

/** Joined by new users; deletable on premise only. */
export const USER_GROUP_ID = 2;

/** Shown on an empty list to a user outside the Administrator group. */
export const NOTHING_SHARED_MESSAGE = 'No data is shared with you yet. Ask an administrator for access.';
