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
import { Injectable, inject } from '@angular/core';
import { HttpErrorResponse } from '@angular/common/http';
import { NgbModal } from '@ng-bootstrap/ng-bootstrap';
import { Observable, from, of, throwError } from 'rxjs';
import { catchError, switchMap } from 'rxjs/operators';

import { ButtonTone } from 'src/app/core/components/base/button/app-button.types';
import { CoreConfirmationModalComponent } from 'src/app/core/components/dialog/confirmation/core-confirmation-modal.component';
import { FullscreenModalService } from 'src/app/core/services/fullscreen-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { opensTypesMessage } from '../utils/access-types.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The backend asks for this flag when a write would open restricted Types to every group. */
const UNRESTRICT_HINT = 'unrestrict=true';
/** Reads the ids out of "...would open Types [7, 8] to every user group...". */
const OPENED_TYPES_PATTERN = /open Types \[([\d,\s]*)\]/;

@Injectable({ providedIn: 'root' })
export class AccessSafeguardService {
    private readonly modalService = inject(NgbModal);
    private readonly fullscreenModalService = inject(FullscreenModalService);
    private readonly loaderService = inject(LoaderService);

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /**
     * Sends the write and, when it would open Types, repeats it with unrestrict after the user confirms.
     * Emits null on cancel. Expects the caller to hold the loader around the call.
     */
    public withUnrestrictConfirm<T>(
        send: (unrestrict: boolean) => Observable<T>,
        typeLabels: ReadonlyMap<number, string> = new Map()
    ): Observable<T | null> {
        return send(false).pipe(
            catchError((error: unknown) => {
                if (!this.asksToUnrestrict(error)) {
                    return throwError(() => error);
                }

                this.loaderService.hide();

                const message = `${opensTypesMessage(this.openedTypeIds(error.error.message), typeLabels)} Continue?`;

                return from(this.confirm('Open Types to every user group', message, 'Continue')).pipe(
                    switchMap(confirmed => {
                        if (!confirmed) {
                            return of(null);
                        }

                        this.loaderService.show();
                        return send(true);
                    })
                );
            })
        );
    }


    /** Asks in the core confirm dialog; resolves false on cancel or dismiss. */
    public confirm(
        title: string,
        message: string,
        confirmButtonText: string,
        confirmTone: ButtonTone = 'brand'
    ): Promise<boolean> {
        const modalRef = this.modalService.open(
            CoreConfirmationModalComponent,
            this.fullscreenModalService.withFullscreenContainer({
                windowClass: 'dg-modal-window',
                backdropClass: 'dg-modal-window-backdrop',
                ariaLabelledBy: 'confirmation-title'
            })
        );

        modalRef.componentInstance.title = title;
        modalRef.componentInstance.message = message;
        modalRef.componentInstance.confirmButtonText = confirmButtonText;
        modalRef.componentInstance.confirmTone = confirmTone;
        modalRef.componentInstance.maximizable = true;

        return modalRef.result.then(result => result === 'confirmed', () => false);
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private asksToUnrestrict(error: unknown): error is HttpErrorResponse {
        return error instanceof HttpErrorResponse
            && error.status === 400
            && typeof error.error?.message === 'string'
            && error.error.message.includes(UNRESTRICT_HINT);
    }


    private openedTypeIds(message: string): number[] {
        const match = OPENED_TYPES_PATTERN.exec(message);

        return match
            ? match[1].split(',').map(id => Number(id.trim())).filter(id => Number.isInteger(id) && id > 0)
            : [];
    }
}
