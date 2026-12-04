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

/** `unavailable`: the user may not search locations; `failed`: the location search did not answer. */
export type LocationLookupStatus = 'resolved' | 'unavailable' | 'failed';

/** Location ids whose name contains each term. A term too short to search has no entry. */
export interface LocationTermLookup {
    status: LocationLookupStatus;
    idsByTerm: Map<string, number[]>;
}
