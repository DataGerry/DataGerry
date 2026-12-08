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
import { DOCUMENT } from '@angular/common';
import {
    ChangeDetectionStrategy,
    ChangeDetectorRef,
    Component,
    ElementRef,
    Injector,
    afterNextRender,
    computed,
    effect,
    inject,
    input,
    signal,
    viewChild
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormArray, FormsModule, ReactiveFormsModule } from '@angular/forms';
import { finalize } from 'rxjs';

import { ButtonSize, ButtonVariant } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import {
    SCOPE_BLOCK_KINDS,
    SCOPE_FIELD_OPTION_PREFIX,
    SCOPE_OBJECT_KEY_GROUP,
    SCOPE_OPERATOR_LABELS,
    SCOPE_ROW_KIND_LABELS,
    ScopeCatalogue,
    ScopeConditionOption,
    ScopeFieldOption,
    ScopeOption,
    ScopeOptionCacheEntry,
    ScopeRowForm,
    ScopeRowKind,
    ScopeRowValue,
    ScopeValueShape,
    USER_TOKEN_LABELS
} from '../../models/scope-condition.model';
import { ScopeUserOptionsService } from '../../services/scope-user-options.service';
import { createScopeRowForm, operatorsFor, tokensFor, valueModesFor, valueShapeOf } from '../../utils/scope-condition.utils';
import { withStoredUsers } from '../../utils/scope-field-options.utils';
import {
    isCheckboxKind,
    isDateKind,
    isOptionKind,
    isUserKind,
    scopeListProblem,
    scopeTargetProblem,
    scopeValueProblem
} from '../../utils/scope-value.utils';
import { ScopeRelatedToComponent } from '../scope-related-to/scope-related-to.component';
import { ScopeValuesInputComponent } from '../scope-values-input/scope-values-input.component';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
/* ------------------------------------------------------------------------------------------------------------------ */

const CHECKBOX_ITEMS: ScopeOption[] = [{ value: 'true', label: 'Checked' }, { value: 'false', label: 'Not checked' }];

/** A row's values besides kind and field, cleared. */
function emptyRowValues(): Partial<ScopeRowValue> {
    return { op: null, valueMode: 'value', value: '', upper: '', listOptions: [], token: null, target: '', relation: '' };
}

/** Edits the condition rows of an assignment scope; the parent owns the form array. */
@Component({
    selector: 'app-scope-builder',
    imports: [CoreModule, FormsModule, ReactiveFormsModule, ScopeRelatedToComponent, ScopeValuesInputComponent],
    templateUrl: './scope-builder.component.html',
    styleUrls: ['./scope-builder.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeBuilderComponent {
    public readonly rows = input.required<FormArray<ScopeRowForm>>();
    public readonly fields = input.required<ScopeFieldOption[]>();
    public readonly catalogue = input.required<ScopeCatalogue>();
    public readonly disabled = input(false);
    /** Selector the option lists render into; empty keeps them inline. */
    public readonly dropdownHost = input('');

    /** Touch screens get the 44px button size. */
    private readonly isTouch = isTouchScreen();
    public readonly addButtonSize: ButtonSize = this.isTouch ? 'lg' : 'sm';
    public readonly removeButtonSize: ButtonSize = this.isTouch ? 'lg' : 'xs';
    /** A link button keeps a 24px height, so touch screens get the ghost one. */
    public readonly removeButtonVariant: ButtonVariant = this.isTouch ? 'ghost' : 'link';

    /** The users an author or last editor condition can pick; empty means the id is typed. */
    public readonly userItems = signal<ScopeOption[]>([]);

    /** Object keys and fields first, then the blocks the catalogue offers. */
    public readonly conditionItems = computed<ScopeConditionOption[]>(() => [
        ...this.fields().map(field => ({
            value: SCOPE_FIELD_OPTION_PREFIX + field.name,
            label: field.label,
            group: field.objectKey ? SCOPE_OBJECT_KEY_GROUP : SCOPE_ROW_KIND_LABELS.field
        })),
        ...SCOPE_BLOCK_KINDS
            .filter(kind => this.catalogue().blocks.includes(kind))
            .map(kind => ({ value: kind, label: SCOPE_ROW_KIND_LABELS[kind], group: 'Placement' }))
    ]);

    private readonly fieldsByName = computed(() => new Map(this.fields().map(field => [field.name, field])));
    private readonly addButton = viewChild.required('addButton', { read: ElementRef<HTMLElement> });
    private readonly document = inject(DOCUMENT);
    private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
    private readonly injector = inject(Injector);
    private readonly changeDetector = inject(ChangeDetectorRef);
    private readonly loaderService = inject(LoaderService);
    private readonly userOptionsService = inject(ScopeUserOptionsService);
    /** ng-select rebuilds its options on every new array, which drops a click mid-hover. */
    private readonly optionCache = new WeakMap<ScopeRowForm, Map<string, ScopeOptionCacheEntry>>();

    /** The parent replaces rows in the same array (a check, a loaded filter), which OnPush alone would not redraw. */
    constructor() {
        effect(onCleanup => {
            const subscription = this.rows().valueChanges.subscribe(() => this.changeDetector.markForCheck());

            onCleanup(() => subscription.unsubscribe());
        });

        this.loadUserItems();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    /** Focuses the new row's condition dropdown. */
    public onAddRow(): void {
        if (this.isAtLimit()) {
            return;
        }

        this.rows().push(createScopeRowForm());
        afterNextRender(() => this.focusConditionOf(this.rows().length - 1), { injector: this.injector });
    }


    /** Moves focus only after a keyboard removal, so a click draws no focus ring. */
    public onRemoveRow(index: number): void {
        const fromKeyboard = this.document.activeElement?.matches(':focus-visible') ?? false;

        this.rows().removeAt(index);

        if (fromKeyboard) {
            afterNextRender(() => this.focusAfterRemoval(index), { injector: this.injector });
        }
    }


    /** Another field or block clears the row's values. */
    public onConditionChange(row: ScopeRowForm, option: ScopeConditionOption | null): void {
        const value = option?.value ?? '';

        if (value.startsWith(SCOPE_FIELD_OPTION_PREFIX)) {
            row.patchValue({ kind: 'field', field: value.slice(SCOPE_FIELD_OPTION_PREFIX.length), target: '', relation: '' });
            this.onFieldChange(row);

            return;
        }

        row.patchValue({ ...emptyRowValues(), kind: (value || 'field') as ScopeRowKind, field: null });
    }


    /** A new field resets the operator and the value, since both depend on the field's kind. */
    public onFieldChange(row: ScopeRowForm): void {
        const operators = operatorsFor(this.fieldOf(row), this.catalogue());

        row.patchValue({
            op: operators[0] ?? null,
            valueMode: 'value',
            value: '',
            upper: '',
            listOptions: [],
            token: null
        });
    }


    /** A mode the new operator does not take falls back to a typed value. */
    public onOperatorChange(row: ScopeRowForm): void {
        const mode = row.controls.valueMode.value;

        if (mode !== 'value' && !this.valueModeItems(row).some(item => item.value === mode)) {
            row.patchValue({ valueMode: 'value', token: null });
        }
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

    public conditionOf(row: ScopeRowForm): string | null {
        const { kind, field } = row.controls;

        if (kind.value !== 'field') {
            return kind.value;
        }

        return field.value ? SCOPE_FIELD_OPTION_PREFIX + field.value : null;
    }


    public isAtLimit(): boolean {
        return this.rows().length >= this.catalogue().limits.conditions;
    }


    public fieldOf(row: ScopeRowForm): ScopeFieldOption | undefined {
        return this.fieldsByName().get(row.controls.field.value ?? '');
    }


    public operatorItems(row: ScopeRowForm): ScopeOption[] {
        const field = this.fieldOf(row);
        const catalogue = this.catalogue();

        return this.cachedOptions(row, 'operators', [field, catalogue], () => operatorsFor(field, catalogue)
            .map(op => ({ value: op, label: SCOPE_OPERATOR_LABELS[op] ?? op })));
    }


    public shapeOf(row: ScopeRowForm): ScopeValueShape {
        return valueShapeOf(row.controls.op.value, this.catalogue());
    }


    /** "A fixed value" plus a user token or a relative date where the field and operator take one. */
    public valueModeItems(row: ScopeRowForm): ScopeOption[] {
        const field = this.fieldOf(row);

        const op = row.controls.op.value;

        return this.cachedOptions(row, 'valueModes', [field, op, this.catalogue()],
            () => valueModesFor(field, op, this.catalogue()));
    }


    public tokenItems(row: ScopeRowForm): ScopeOption[] {
        const field = this.fieldOf(row);
        const op = row.controls.op.value;
        const catalogue = this.catalogue();

        return this.cachedOptions(row, 'tokens', [field, op, catalogue], () => tokensFor(field, op, catalogue)
            .map(token => ({ value: token, label: USER_TOKEN_LABELS[token] ?? token })));
    }


    public valueItems(row: ScopeRowForm): ScopeOption[] {
        const field = this.fieldOf(row);

        if (isCheckboxKind(field?.kind)) {
            return CHECKBOX_ITEMS;
        }

        if (isUserKind(field?.kind)) {
            const { value, listOptions } = row.controls;

            return this.cachedOptions(row, 'users', [this.userItems(), value.value, listOptions.value],
                () => withStoredUsers(this.userItems(), [value.value, ...listOptions.value]));
        }

        return this.cachedOptions(row, 'values', [field],
            () => (field?.options ?? []).map(option => ({ value: option, label: option })));
    }


    public usesValueSelect(row: ScopeRowForm): boolean {
        const kind = this.fieldOf(row)?.kind;

        return isOptionKind(kind) || isCheckboxKind(kind) || (isUserKind(kind) && this.userItems().length > 0);
    }


    /** Me and now stand alone; a range until now still needs its start. */
    public needsNoValue(row: ScopeRowForm): boolean {
        const mode = row.controls.valueMode.value;

        return mode === 'me' || (mode === 'now' && this.shapeOf(row) !== 'pair');
    }


    /** The HTML input type of a typed value. */
    public inputType(row: ScopeRowForm): string {
        const kind = this.fieldOf(row)?.kind;

        if (row.controls.valueMode.value === 'days_ago' || kind === 'number' || isUserKind(kind)) {
            return 'number';
        }

        return isDateKind(kind) ? 'date' : 'text';
    }


    public valueHint(row: ScopeRowForm): string {
        const kind = this.fieldOf(row)?.kind;

        if (row.controls.valueMode.value === 'days_ago') {
            return `0 means today; at most ${this.catalogue().limits.days_ago}.`;
        }

        if (isUserKind(kind)) {
            return 'The public ID of the user.';
        }

        return kind === 'ref' || kind === 'person' || kind === this.catalogue().multiple_person_kind
            ? 'The public ID of the object.'
            : '';
    }


    /** A relative date is checked as a day count, not as a value. */
    public valueError(row: ScopeRowForm, part: 'value' | 'upper'): string {
        return row.controls.valueMode.value !== 'days_ago'
            ? scopeValueProblem(row.controls[part].value ?? '', this.fieldOf(row)?.kind, this.catalogue())
            : '';
    }


    public listError(row: ScopeRowForm): string {
        return scopeListProblem(row.controls.listOptions.value ?? [], this.fieldOf(row)?.kind, this.catalogue());
    }


    public targetError(row: ScopeRowForm): string {
        return scopeTargetProblem(row.controls.target.value ?? '');
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private focusConditionOf(index: number): void {
        this.host.nativeElement.querySelectorAll<HTMLElement>('.scope-line__condition input')[index]?.focus();
    }


    /** The next remove button, or Add when no row is left. */
    private focusAfterRemoval(index: number): void {
        const removeButtons = this.host.nativeElement.querySelectorAll<HTMLButtonElement>('.scope-line__remove button');
        const target = removeButtons[Math.min(index, removeButtons.length - 1)]
            ?? this.addButton().nativeElement.querySelector('button');

        target?.focus();
    }


    private loadUserItems(): void {
        this.loaderService.show();

        this.userOptionsService.getUserOptions().pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed()
        ).subscribe(items => {
            this.userItems.set(items);
            this.changeDetector.markForCheck();
        });
    }


    /** The row's list from the last call while every dependency is the same value. */
    private cachedOptions(
        row: ScopeRowForm,
        list: string,
        deps: readonly unknown[],
        build: () => ScopeOption[]
    ): ScopeOption[] {
        let lists = this.optionCache.get(row);

        if (!lists) {
            lists = new Map();
            this.optionCache.set(row, lists);
        }

        const cached = lists.get(list);

        if (cached && cached.deps.length === deps.length && cached.deps.every((dep, index) => dep === deps[index])) {
            return cached.items;
        }

        const items = build();
        lists.set(list, { deps, items });

        return items;
    }
}
