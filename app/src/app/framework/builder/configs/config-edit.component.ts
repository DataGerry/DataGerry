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
import {
  AfterViewInit,
  Component,
  ComponentRef,
  Input, OnDestroy,
  OnInit,
  inject,
  Output,
  ViewChild,
  EventEmitter,
  ViewContainerRef,
  ChangeDetectionStrategy
} from '@angular/core';
import { UntypedFormGroup } from '@angular/forms';

import { ReplaySubject, Subscription } from 'rxjs';
import { takeUntil } from 'rxjs/operators';

import { configComponents } from './configs.list';
import { ExtendableOptionManagerService } from 'src/app/core/services/extendable-option-manager.service';
import { ManageableOptionType } from 'src/app/core/components/extendable_option_manager/manageable-option-types';
import { CmdbType } from '../../models/cmdb-type';
import { CmdbMode } from '../../modes.enum';
import { ConfigEditBaseComponent } from './config.edit';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';
import { ACCESS_VIEW_RIGHT } from 'src/app/settings/access-data-rules/models/access-rights.model';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
    selector: 'cmdb-config-edit',
    templateUrl: './config-edit.component.html',
    styleUrls: ['./config-edit.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ConfigEditComponent implements OnInit, AfterViewInit, OnDestroy {

    public modes: typeof CmdbMode = CmdbMode;

    private subscriber: ReplaySubject<void> = new ReplaySubject<void>();

    public form: UntypedFormGroup;

    @Input() public mode: CmdbMode = CmdbMode.Create;
    @Input() public data: any;

    @Input() public fields: Array<any> = [];
    @Input() public sections: Array<any> = [];
    @Input() public types: Array<CmdbType> = [];
    @Input() public fieldSectionType: string;
    @Input() public hiddenStatus: boolean;
    @Input() public isDisabled: boolean = false;

    /** Renders the editor read-only, for a field the builder does not allow editing. */
    @Input() public isReadOnly: boolean = false;

    private readonly optionManager = inject(ExtendableOptionManagerService);
    private readonly permissionService = inject(PermissionService);

    public readonly fieldProtectionLink = '/settings/access-data-rules/field-protection';

    public readonly canOpenFieldProtection = this.permissionService.hasRight(ACCESS_VIEW_RIGHT)
        || this.permissionService.hasExtendedRight(ACCESS_VIEW_RIGHT);

    @ViewChild('configContainer', { read: ViewContainerRef, static: true }) container: ViewContainerRef;

    private component: any;
    private componentRef: ComponentRef<any>;

    fieldChangesSubscription: Subscription;

    // Changed values emitter of components created
    @Output() valuesChanged: EventEmitter<any> = new EventEmitter();

    /* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */
    constructor() {
        this.form = new UntypedFormGroup({});
    }


    public ngOnInit(): void {
        this.component = configComponents[this.data?.type];

        // No editor for this field type: render nothing rather than throwing in the resolver.
        if (!this.component) {
            return;
        }

        this.container.clear();

        this.componentRef = this.container.createComponent<ConfigEditBaseComponent>(this.component);
        this.componentRef.instance.mode = this.mode;
        this.componentRef.instance.data = this.data;
        this.componentRef.instance.form = this.form;
        this.componentRef.instance.sections = this.sections;
        this.componentRef.instance.fields = this.fields;
        this.componentRef.instance.fieldSectionType = this.fieldSectionType;
        this.componentRef.instance.hiddenStatus = this.hiddenStatus;
        this.componentRef.instance.isReadOnly = this.isReadOnly;

        this.fieldChangesSubscription = this.componentRef.instance.fieldChanges$.subscribe(
            (data: any) => this.fieldValueChanged(data)
        );
    }


    /** The editor registers its controls in its own ngOnInit, so the model lock follows the DOM one. */
    public ngAfterViewInit(): void {
        if (this.isReadOnly) {
            this.form.disable({ emitEvent: false });
        }
    }


    /**
     * The manage action lives outside the fieldset on purpose: it edits the option catalog, not the
     * field, and a disabled fieldset would otherwise disable it along with everything else.
     */
    public get manageableOption(): ManageableOptionType | null {
        return this.optionManager.descriptorOf(this.data?.option_type);
    }


    public openOptionManager(): void {
        this.optionManager.open(this.data?.option_type)
            .pipe(takeUntil(this.subscriber))
            .subscribe();
    }


    public ngOnDestroy(): void {
        this.subscriber?.next();
        this.subscriber?.complete();
        this.fieldChangesSubscription?.unsubscribe();
        this.componentRef?.destroy();
    }

    /* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    /**
     * Emits changes of values
     * @param data new values
     */
    public fieldValueChanged(data: any) {
        this.valuesChanged.emit(data);
    }
}
