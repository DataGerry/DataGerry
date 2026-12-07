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
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { AssignmentSimulationRequest, SimulationState } from '../../models/assignment-simulation.model';
import { AssignmentService } from '../../services/assignment.service';
import { lockGuardHint } from '../../utils/assignment.utils';
import { AssignmentSimulationComponent } from '../assignment-simulation/assignment-simulation.component';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Which objects an assignment reaches, counted within the caller's own view. */
@Component({
    selector: 'app-assignment-explain-modal',
    imports: [CoreModule, AssignmentSimulationComponent],
    templateUrl: './assignment-explain-modal.component.html',
    styleUrls: ['./assignment-explain-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class AssignmentExplainModalComponent implements OnInit {
    public request: AssignmentSimulationRequest;
    /** "<group> - <scope role>". */
    public title = '';
    public subtitle = 'The objects this assignment gives the group, counted within what you may see yourself.';
    public scopeText = '';
    public typeLabels: ReadonlyMap<number, string> = new Map();

    public readonly activeModal = inject(NgbActiveModal);
    private readonly assignmentService = inject(AssignmentService);
    private readonly loaderService = inject(LoaderService);
    private readonly destroyRef = inject(DestroyRef);

    public readonly simulation = signal<SimulationState>({ status: 'counting', result: null, requestKey: '', error: '' });

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.loaderService.show();

        this.assignmentService.simulate(this.request).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: result => this.simulation.set({ status: 'done', result, requestKey: '', error: '' }),
            error: (error: unknown) => this.simulation.set(this.toFailedState(error))
        });
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private toFailedState(error: unknown): SimulationState {
        if (error instanceof HttpErrorResponse && error.status === 503) {
            return { status: 'timeout', result: null, requestKey: '', error: '' };
        }

        const message = error instanceof HttpErrorResponse && typeof error.error?.message === 'string'
            ? error.error.message
            : '';

        if (!message) {
            return { status: 'failed', result: null, requestKey: '', error: 'The objects could not be counted.' };
        }

        const hint = lockGuardHint(message, this.request.scope);

        return { status: 'failed', result: null, requestKey: '', error: hint ? `${message} ${hint}` : message };
    }
}
