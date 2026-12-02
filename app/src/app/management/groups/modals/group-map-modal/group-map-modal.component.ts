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
import { ChangeDetectionStrategy, Component, computed, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
import { DgModalComponent } from 'src/app/core/components/modal/dg-modal.component';
import { PersonPickerComponent } from 'src/app/core/components/person-picker/person-picker.component';
import { PersonKind } from 'src/app/framework/models/person-selector';
import { GroupMappingRequest } from '../../../models/person-sync';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Picks the existing person group a user group is mapped to; a mapped one keeps its previous group, unlinked. */
@Component({
    selector: 'app-group-map-modal',
    standalone: true,
    imports: [CoreModule, DgModalComponent, PersonPickerComponent, ReactiveFormsModule],
    changeDetection: ChangeDetectionStrategy.OnPush,
    templateUrl: './group-map-modal.component.html',
})
export class GroupMapModalComponent {

    public readonly activeModal = inject(NgbActiveModal);

    public readonly groupLabel = signal('');
    public readonly currentPersonGroupId = signal<number | null>(null);

    protected readonly personGroupKinds: ReadonlyArray<PersonKind> = ['PERSON_GROUP'];
    protected readonly personGroupControl = new FormControl<number | null>(null, Validators.required);

    private readonly personGroupId = toSignal(this.personGroupControl.valueChanges, { initialValue: null });

    protected readonly isMapped = computed(() => this.currentPersonGroupId() !== null);
    protected readonly canSubmit = computed(() => this.personGroupId() !== null);

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    protected onSubmit(): void {
        if (!this.canSubmit()) {
            return;
        }

        const request: GroupMappingRequest = { person_group_id: this.personGroupControl.value };

        this.activeModal.close(request);
    }
}
