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
import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, input, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { finalize } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { ScopeOption, ScopeRowForm } from '../../models/scope-condition.model';
import { AccessRelationOptionsService } from '../../services/access-relation-options.service';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The object and optional relation of a related_to condition row. */
@Component({
    selector: 'app-scope-related-to',
    imports: [CoreModule, FormsModule],
    templateUrl: './scope-related-to.component.html',
    styleUrls: ['./scope-related-to.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeRelatedToComponent implements OnInit {
    public readonly row = input.required<ScopeRowForm>();
    public readonly disabled = input(false);
    /** Selector the relation list renders into; empty keeps it inline. */
    public readonly dropdownHost = input('');

    public readonly relationItems = signal<ScopeOption[]>([]);
    public readonly selectedIds = signal<number[]>([]);

    /** Ties the visually hidden label to the picker's search input; unique per instance. */
    public readonly objectInputId = `scope-related-object-${++ScopeRelatedToComponent.instances}`;

    private static instances = 0;

    private readonly relationOptions = inject(AccessRelationOptionsService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        const target = Number(this.row().controls.target.value);

        this.selectedIds.set(Number.isSafeInteger(target) && target > 0 ? [target] : []);
        this.relationItems.set(this.withStoredRelation([]));
        this.loadRelations();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onObjectChange(ids: number[]): void {
        const { target } = this.row().controls;

        this.selectedIds.set(ids.slice(0, 1));
        target.setValue(ids.length ? String(ids[0]) : '');
        target.markAsTouched();
    }


    public onRelationChange(option: ScopeOption | null): void {
        this.row().controls.relation.setValue(option?.value ?? '');
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadRelations(): void {
        if (!this.relationOptions.canListRelations()) {
            return;
        }

        this.loaderService.show();

        this.relationOptions.getRelationOptions().pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: items => this.relationItems.set(this.withStoredRelation(items)),
            error: () => this.toastService.error('The relations could not be loaded.')
        });
    }


    /** Keeps a stored relation selectable when the list does not hold it. */
    private withStoredRelation(items: ScopeOption[]): ScopeOption[] {
        const relation = this.row().controls.relation.value;

        return !relation || items.some(item => item.value === relation)
            ? items
            : [...items, { value: relation, label: `Relation ${relation}` }];
    }
}
