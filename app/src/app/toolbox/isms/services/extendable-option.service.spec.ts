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
import { HttpErrorResponse } from '@angular/common/http';

import { of, throwError } from 'rxjs';

import { ExtendableOptionService } from './extendable-option.service';
import { ApiCallService } from 'src/app/services/api-call.service';
import { ExtendableOption } from 'src/app/framework/models/object-group.model';
/* ------------------------------------------------------------------------------------------------------------------ */

const OPEN: ExtendableOption = { public_id: 2, value: 'Open', option_type: 'IMPLEMENTATION_STATE', predefined: true };

describe('ExtendableOptionService.getOptionLabelsByType', () => {
    let service: ExtendableOptionService;

    const labels = (): { value?: ExtendableOption[]; error?: unknown } => {
        const outcome: { value?: ExtendableOption[]; error?: unknown } = {};
        service.getOptionLabelsByType('IMPLEMENTATION_STATE').subscribe({
            next: value => outcome.value = value,
            error: error => outcome.error = error
        });

        return outcome;
    };

    beforeEach(() => {
        service = new ExtendableOptionService({} as ApiCallService);
    });

    it('returns the options of the type', () => {
        const fetch = spyOn(service, 'getExtendableOptionsByType').and.returnValue(of({ results: [OPEN] } as never));

        expect(labels().value).toEqual([OPEN]);
        expect(fetch).toHaveBeenCalledWith('IMPLEMENTATION_STATE');
    });

    it('returns an empty list when the user may not read options', () => {
        spyOn(service, 'getExtendableOptionsByType').and.returnValue(
            throwError(() => new HttpErrorResponse({ status: 403 }))
        );

        expect(labels()).toEqual({ value: [] });
    });

    it('passes other errors on', () => {
        const serverError = new HttpErrorResponse({ status: 500 });
        spyOn(service, 'getExtendableOptionsByType').and.returnValue(throwError(() => serverError));

        expect(labels().error).toBe(serverError);
    });
});
