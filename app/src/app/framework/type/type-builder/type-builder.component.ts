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
import { Component, inject, ChangeDetectorRef, Input, OnDestroy, OnInit, signal, ChangeDetectionStrategy } from '@angular/core';
import { Router } from '@angular/router';

import { finalize, ReplaySubject, takeUntil } from 'rxjs';

import { NgbModal } from '@ng-bootstrap/ng-bootstrap';

import { TypeService } from '../../services/type.service';
import { UserService } from '../../../management/services/user.service';
import { ToastService } from '../../../layout/toast/toast.service';
import { SidebarService } from '../../../layout/services/sidebar.service';
import { ValidationService } from 'src/app/framework/builder/services/validation.service';

import { CmdbType, CmdbTypeSection } from '../../models/cmdb-type';
import { CmdbMode } from '../../modes.enum';
import { User } from '../../../management/models/user';
import { CollectionParameters } from '../../../services/models/api-parameter';
import { APIGetMultiResponse } from '../../../services/models/api-response';
import { LoaderService } from 'src/app/core/services/loader.service';
import { BuilderWizardBlockingState } from 'src/app/framework/builder/wizard/builder-wizard-blocking.state';
import { withPortsFlagOnly } from './utils/ports-type-payload.util';
import { findPersonSelectorNarrowings, snapshotPersonSelectors } from './utils/person-selector-narrowing.util';
import { PersonSelectorDefinition } from '../../models/person-field-usage';
import { PersonFieldUsageService } from '../services/person-field-usage.service';
import { CoreWarningModalComponent } from 'src/app/core/components/dialog/core-warning-modal/core-warning-modal.component';
import { CoreConfirmationModalComponent } from 'src/app/core/components/dialog/confirmation/core-confirmation-modal.component';
import { findResettingKindChanges, snapshotFieldKinds } from './utils/field-kind-change.util';
import { FieldKindEntry } from '../../models/field-kind-change';
import { isAdministrator } from 'src/app/core/utils/administrator.util';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-type-builder',
    templateUrl: './type-builder.component.html',
    styleUrls: ['./type-builder.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class TypeBuilderComponent implements OnInit, OnDestroy {
    private readonly router = inject(Router);
    private readonly typeService = inject(TypeService);
    private readonly toast = inject(ToastService);
    private readonly userService = inject(UserService);
    private readonly sidebarService = inject(SidebarService);
    private readonly validationService = inject(ValidationService);
    private readonly changeDetector = inject(ChangeDetectorRef);
    private readonly loaderService = inject(LoaderService);
    private readonly personFieldUsage = inject(PersonFieldUsageService);
    private readonly modalService = inject(NgbModal);

    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    /** Person selectors as stored, to spot a narrowing the stored objects would break. */
    private storedPersonSelectors: PersonSelectorDefinition[] = [];

    /** Field kinds as stored, to warn before a save that empties a field on every object. */
    private storedFieldKinds: FieldKindEntry[] = [];

    /** Canvas states that block Next and Save. */
    public readonly blocking = new BuilderWizardBlockingState(this.validationService);

    @Input() public typeInstance: CmdbType;

    // Selected render mode
    @Input() public mode: CmdbMode = CmdbMode.Create;

    // Index of start step
    @Input() public stepIndex: number = 0;

    // Possible render modes
    public modes = CmdbMode;

    // List of possible users
    public users: Array<User> = [];
    // List of possible types
    public types: Array<CmdbType> = [];

    // Basic step valid
    public basicValid: boolean = true;
    // Content step valid
    public contentValid: boolean = true;
    // Meta step valid
    public metaValid: boolean = true;

    // 1-based failing step positions; a signal since the content step reports from ngDoCheck
    public readonly invalidSteps = signal<Array<number>>([], {
        equal: (previous, next) => previous.length === next.length && previous.every((step, i) => step === next[i])
    });

    isNameValid = true;
    isLabelValid = true;

    public isLoading$ = this.loaderService.isLoading$;

    /* ------------------------------------------------------------------------------------------------------------------ */
    /*                                                     LIFE CYCLE                                                     */
    /* ------------------------------------------------------------------------------------------------------------------ */

    public ngOnInit(): void {
        if (this.mode === CmdbMode.Create) {
            this.typeInstance = new CmdbType();
            this.typeInstance.active = true;
            this.typeInstance.version = '1.0.0';
            this.typeInstance.author_id = this.userService?.getCurrentUser()?.public_id;
            this.typeInstance.render_meta = {
                icon: undefined,
                sections: [],
                externals: [],
                summary: {
                    fields: []                
                }
            };
            this.typeInstance.ci_explorer_label = null;
        } else {
            this.storedPersonSelectors = snapshotPersonSelectors(this.typeInstance?.fields);
            this.storedFieldKinds = snapshotFieldKinds(this.typeInstance?.fields);
        }

        const typesCallParameters: CollectionParameters = {
            filter: undefined,
            limit: 0,
            sort: 'public_id',
            order: 1,
            page: 1,
            projection: { public_id: 1, name: 1, label: 1, render_meta: 1 }
        };
        this.typeService.getTypes(typesCallParameters).pipe(takeUntil(this.subscriber))
            .subscribe((response: APIGetMultiResponse) => {
                this.types = response?.results as Array<CmdbType>;
                this.changeDetector.detectChanges();
            });

        this.changeDetector.detectChanges();
    }


    public ngOnDestroy(): void {
        this.subscriber?.next();
        this.subscriber?.complete();
        this.blocking.destroy();
    }

    /* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onBasicValidityChange(valid: boolean): void {
        this.basicValid = valid;
        this.refreshInvalidSteps();
    }


    public onContentValidityChange(valid: boolean): void {
        this.contentValid = valid;
        this.refreshInvalidSteps();
    }


    /* ----------------------------------------------- CSS CLASS HANDLERS ------------------------------------------------ */


    get isSaveButtonDisabled(): boolean {
        return !this.basicValid || !this.contentValid || !this.metaValid
            || !this.isLabelValid || !this.isNameValid || this.blocking.blocked;
    }


    /* ------------------------------------------------- HELPER METHODS ------------------------------------------------- */

    /**
     * Collects the failing steps for the stepper, by the position the wizard renders them in:
     * basic information, content, meta.
     */
    private refreshInvalidSteps(): void {
        const failing: Array<number> = [];

        if (!this.basicValid) {
            failing.push(1);
        }

        if (!this.contentValid) {
            failing.push(2);
        }

        if (!this.metaValid) {
            failing.push(3);
        }

        this.invalidSteps.set(failing);
    }


    public saveType() {
        if(this.isSaveButtonDisabled){
            this.toast.error('Form is invalid or incomplete. Cannot save.');
            return;
        }
        const saveTypeInstance: CmdbType = Object.assign({}, this.typeInstance) as CmdbType;
        const sections: Array<CmdbTypeSection> = [];
        const typeFieldNames = new Set((saveTypeInstance?.fields ?? []).map(field => field?.name));

        for (const section of saveTypeInstance?.render_meta.sections) {
            const fields = [];

            for (const field of section?.fields) {
                if (typeof field === 'object' && field !== null) {
                    fields.push(field?.name);
                } else {
                    fields.push(field);
                }
            }

            // A name without a field definition breaks the object view
            section.fields = fields.filter(fieldName => typeFieldNames.has(fieldName));
            sections.push(section);
        }

        saveTypeInstance.render_meta.sections = sections;

        // The ports section is not part of the stored type.
        const payload: CmdbType = withPortsFlagOnly(saveTypeInstance);

        if (this.mode === CmdbMode.Create) {
            this.loaderService.show();
            let newTypeID = null;
            payload.editor_id = undefined;

            this.typeService?.postType(payload)?.pipe(finalize(() => this.loaderService.hide())).subscribe({
                next: (typeIDResp: CmdbType) => {
                    newTypeID = +typeIDResp?.public_id;
                    this.router.navigate(['/framework/type/'], { queryParams: { typeAddSuccess: newTypeID } });
                    this.sidebarService?.loadCategoryTree();
                    this.toast.success(`Type was successfully created: TypeID: ${newTypeID}`);

                    if (!isAdministrator(this.userService?.getCurrentUser()?.group_ids)) {
                        this.toast.info('Only administrators see a new Type until an assignment names it.');
                    }
                },
                error: (e) => {
                    this.toast.error(e?.error?.message);
                }
            });
        } else if (this.mode === CmdbMode.Edit) {
            payload.editor_id = this.userService?.getCurrentUser()?.public_id;
            this.confirmKindChangesAndUpdate(payload);
        }
    }


    private confirmKindChangesAndUpdate(payload: CmdbType): void {
        const changed = findResettingKindChanges(this.storedFieldKinds, payload.fields);

        if (!changed.length) {
            this.checkPersonSelectorsAndUpdate(payload);
            return;
        }

        const modalRef = this.modalService.open(CoreConfirmationModalComponent, {
            centered: true,
            windowClass: 'dg-modal-window',
            backdropClass: 'dg-modal-window-backdrop',
            ariaLabelledBy: 'confirmation-title'
        });
        const names = changed.map(field => `"${field.label}"`).join(', ');

        modalRef.componentInstance.title = 'Reset field values?';
        modalRef.componentInstance.message = `The kind of ${names} changes. Saving empties `
            + `${changed.length === 1 ? 'this field' : 'these fields'} on every object of this Type; `
            + 'the old values are not converted.';
        modalRef.componentInstance.confirmButtonText = 'Save and reset';
        modalRef.componentInstance.confirmTone = 'danger';

        modalRef.result.then(
            result => {
                if (result === 'confirmed') {
                    this.checkPersonSelectorsAndUpdate(payload);
                }
            },
            () => undefined
        );
    }


    private checkPersonSelectorsAndUpdate(payload: CmdbType): void {
        const narrowings = findPersonSelectorNarrowings(this.storedPersonSelectors, payload.fields);

        if (!narrowings.length) {
            this.updateType(payload);
            return;
        }

        this.loaderService.show();
        this.personFieldUsage.findConflicts(payload.public_id, narrowings)
            .pipe(finalize(() => this.loaderService.hide()), takeUntil(this.subscriber))
            .subscribe(problems => {
                if (problems.length) {
                    this.showPersonSelectorConflicts(problems);
                } else {
                    this.updateType(payload);
                }
            });
    }


    private updateType(payload: CmdbType): void {
        this.loaderService.show();
        this.typeService.putType(payload).pipe(finalize(() =>  this.loaderService.hide())).subscribe({
            next: (updateResp: CmdbType) => {
                this.toast.success(`Type was successfully edited: TypeID: ${updateResp?.public_id}`);
                this.sidebarService.loadCategoryTree();
                this.router.navigate(['/framework/type/'],
                    { queryParams: { typeEditSuccess: updateResp?.public_id } });
            },
            error: (error) => {
                this.toast.error(error?.error?.message);
            }
        });
    }


    private showPersonSelectorConflicts(problems: string[]): void {
        const modalRef = this.modalService.open(CoreWarningModalComponent, {
            centered: true,
            windowClass: 'dg-modal-window',
            backdropClass: 'dg-modal-window-backdrop'
        });

        modalRef.componentInstance.title = 'Objects still use this field';
        modalRef.componentInstance.warningTitle = 'The Type was not saved.';
        modalRef.componentInstance.message = problems.join(' ');
    }

}
