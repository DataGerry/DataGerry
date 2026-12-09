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
import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';

import { PermissionService } from '../services/permission.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Opens the route when the user holds at least one of the rights, otherwise shows the forbidden page. */
export const anyRightGuard = (rightNames: readonly string[]): CanActivateFn => () => {
    if (inject(PermissionService).canAccessAny(rightNames)) {
        return true;
    }

    return inject(Router).parseUrl('/error/403');
};


/** Opens the route only when the user holds every one of the rights, otherwise shows the forbidden page. */
export const allRightsGuard = (rightNames: readonly string[]): CanActivateFn => () => {
    if (inject(PermissionService).canAccess([...rightNames])) {
        return true;
    }

    return inject(Router).parseUrl('/error/403');
};
