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
import { HttpErrorResponse } from '@angular/common/http';

import { of, OperatorFunction, throwError } from 'rxjs';
import { catchError } from 'rxjs/operators';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Replaces a 403 with the fallback so an optional lookup cannot fail the requests loaded beside it. */
export function fallbackOnForbidden<T>(fallback: T): OperatorFunction<T, T> {
    return catchError((error: unknown) =>
        error instanceof HttpErrorResponse && error.status === 403 ? of(fallback) : throwError(() => error)
    );
}
