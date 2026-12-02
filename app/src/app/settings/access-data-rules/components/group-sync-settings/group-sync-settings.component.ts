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
import { ChangeDetectionStrategy, Component, DestroyRef, computed, effect, inject, input, output, signal, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { FormControl, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { finalize, forkJoin, merge } from 'rxjs';

import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { TypeService } from 'src/app/framework/services/type.service';
import { SpecialType } from 'src/app/framework/models/special-type';
import { PersonSyncService } from 'src/app/management/services/person-sync.service';
import {
    GroupSyncRequest,
    GroupSyncSettings,
    SyncPassCounts,
    SyncPassResult,
    SyncSelectOption
} from 'src/app/management/models/person-sync';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The user group sync switch and its default person group Type; usable only while the person sync is on. */
@Component({
    selector: 'app-group-sync-settings',
    standalone: true,
    imports: [CoreModule, ReactiveFormsModule, RouterLink],
    templateUrl: './group-sync-settings.component.html',
    styleUrls: ['./group-sync-settings.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class GroupSyncSettingsComponent {

    private readonly personSyncService = inject(PersonSyncService);
    private readonly typeService = inject(TypeService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);

    /** The stored person sync state, null until it is loaded; switching it off also switches the group sync off. */
    public readonly userSyncActive = input<boolean | null>(null);

    public readonly passCompleted = output<SyncPassCounts>();

    protected readonly settings = signal<GroupSyncSettings | null>(null);
    protected readonly typeOptions = signal<SyncSelectOption[]>([]);
    protected readonly isBusy = signal(false);

    protected readonly mappingCount = computed(() => this.settings()?.mappings?.length ?? 0);

    protected readonly form = new FormGroup({
        active: new FormControl(false, { nonNullable: true }),
        default_type_id: new FormControl<number | null>(null)
    });

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    constructor() {
        effect(() => {
            const userSyncActive = this.userSyncActive();

            untracked(() => this.onUserSyncChange(userSyncActive));
        });

        effect(() => this.syncControls());

        merge(this.form.controls.active.valueChanges, this.form.controls.default_type_id.valueChanges)
            .pipe(takeUntilDestroyed())
            .subscribe(() => this.saveSettings(this.form.getRawValue()));
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /**
     * Read once when the person sync state is known. Switching the person sync off also switches the group sync off
     * server side, so that is mirrored here instead of read again through the short-lived GET cache.
     */
    private onUserSyncChange(userSyncActive: boolean | null): void {
        const settings = this.settings();

        if (userSyncActive === null) {
            return;
        }

        if (!settings) {
            this.loadSettings();
            return;
        }

        if (!userSyncActive && settings.active) {
            this.settings.set({ ...settings, active: false });
        }
    }


    private loadSettings(): void {
        this.loaderService.show();

        forkJoin({
            settings: this.personSyncService.getGroupSync(),
            types: this.typeService.getTypes({
                filter: { special_type: SpecialType.PERSON_GROUP },
                limit: 0,
                sort: 'label',
                order: 1,
                page: 1
            }, true)
        })
            .pipe(
                takeUntilDestroyed(this.destroyRef),
                finalize(() => this.loaderService.hide())
            )
            .subscribe({
                next: ({ settings, types }) => {
                    this.typeOptions.set((types?.results ?? []).map(type => ({
                        public_id: type.public_id,
                        label: type.label || type.name
                    })));
                    this.settings.set(settings);
                },
                error: (error: HttpErrorResponse) => this.toastService.error(error?.error?.message)
            });
    }


    private saveSettings(request: GroupSyncRequest): void {
        this.isBusy.set(true);
        this.loaderService.show();

        this.personSyncService.updateGroupSync(request)
            .pipe(
                takeUntilDestroyed(this.destroyRef),
                finalize(() => {
                    this.isBusy.set(false);
                    this.loaderService.hide();
                })
            )
            .subscribe({
                next: (pass) => {
                    this.settings.set(pass.result);
                    this.passCompleted.emit(pass);
                    this.toastService.success(this.successMessage(pass));
                },
                error: (error: HttpErrorResponse) => this.toastService.error(error?.error?.message)
            });
    }


    private successMessage(pass: SyncPassResult<GroupSyncSettings>): string {
        const message = 'The group sync was updated!';

        return pass.created ? `${ message } ${ pass.created } person group(s) created.` : message;
    }


    /**
     * Mirrors the stored settings without re-sending them; a refused write falls back to them. The switch goes on
     * only with a stored default Type, and can always go off.
     */
    private syncControls(): void {
        const { active, default_type_id: defaultType } = this.form.controls;
        const settings = this.settings();
        const isBusy = this.isBusy();
        const isEditable = this.userSyncActive() === true && !isBusy && !!settings;

        if (!isBusy) {
            active.setValue(settings?.active === true, { emitEvent: false });
            defaultType.setValue(settings?.default_type_id ?? null, { emitEvent: false });
        }

        if (isEditable && (settings.active || settings.default_type_id !== null)) {
            active.enable({ emitEvent: false });
        } else {
            active.disable({ emitEvent: false });
        }

        if (!isBusy && settings) {
            defaultType.enable({ emitEvent: false });
        } else {
            defaultType.disable({ emitEvent: false });
        }
    }
}
