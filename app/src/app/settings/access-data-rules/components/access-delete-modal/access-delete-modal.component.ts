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
import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
import { AccessDeleteConfig, AccessDeleteConfirmation } from '../../models/access-delete.model';
import { ACCESS_COMMENT_HINT, commentError, createCommentControl } from '../../utils/access-comment.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The delete confirmation of the access rules; closes with the typed confirmation and the optional comment. */
@Component({
    selector: 'app-access-delete-modal',
    imports: [CoreModule, ReactiveFormsModule],
    templateUrl: './access-delete-modal.component.html',
    styleUrls: ['./access-delete-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AccessDeleteModalComponent {
    public config: AccessDeleteConfig;

    public readonly activeModal = inject(NgbActiveModal);
    public readonly comment = createCommentControl();
    public readonly commentHint = ACCESS_COMMENT_HINT;
    public readonly confirmation = new FormControl('', { nonNullable: true });
    public readonly acknowledged = signal(false);
    private readonly typed = toSignal(this.confirmation.valueChanges, { initialValue: '' });

    public get isConfirmed(): boolean {
        return (!this.config.confirmText || this.typed() === this.config.confirmText)
            && (!this.config.acknowledgeLabel || this.acknowledged());
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onAcknowledgeChange(checked: boolean): void {
        this.acknowledged.set(checked);
    }


    public onConfirm(): void {
        if (this.comment.invalid || !this.isConfirmed) {
            this.comment.markAsTouched();
            this.confirmation.markAsTouched();
            return;
        }

        const confirmation: AccessDeleteConfirmation = {
            comment: this.comment.value.trim(),
            confirm: this.config.confirmText ?? ''
        };

        this.activeModal.close(confirmation);
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public commentError(): string {
        return commentError(this.comment);
    }


    public confirmationError(): string {
        return this.confirmation.touched && this.typed() !== this.config.confirmText
            ? `Type ${this.config.confirmText} exactly as shown.`
            : '';
    }
}
