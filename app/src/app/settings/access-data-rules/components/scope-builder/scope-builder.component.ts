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
import { FormArray, ReactiveFormsModule } from '@angular/forms';
import { NgbDropdownModule } from '@ng-bootstrap/ng-bootstrap';

import { CoreModule } from 'src/app/core/core.module';
import {
    SCOPE_BLOCK_KINDS,
    SCOPE_OPERATOR_LABELS,
    SCOPE_ROW_KIND_HINTS,
    SCOPE_ROW_KIND_ICONS,
    SCOPE_ROW_KIND_LABELS,
    ScopeCatalogue,
    ScopeFieldOption,
    ScopeOption,
    ScopeOptionCacheEntry,
    ScopeRowForm,
    ScopeRowKind,
    ScopeValueShape,
    USER_TOKEN_LABELS
} from '../../models/scope-condition.model';
import {
    createScopeRowForm,
    isCheckboxKind,
    isDateKind,
    isOptionKind,
    operatorsFor,
    tokensFor,
    valueShapeOf
} from '../../utils/scope-condition.utils';
import { ScopeValuesInputComponent } from '../scope-values-input/scope-values-input.component';
/* ------------------------------------------------------------------------------------------------------------------ */

const CHECKBOX_ITEMS: ScopeOption[] = [{ value: 'true', label: 'Checked' }, { value: 'false', label: 'Not checked' }];

/** Edits the condition rows of an assignment scope; the parent owns the form array. */
@Component({
    selector: 'app-scope-builder',
    imports: [CoreModule, ReactiveFormsModule, NgbDropdownModule, ScopeValuesInputComponent],
    templateUrl: './scope-builder.component.html',
    styleUrls: ['./scope-builder.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class ScopeBuilderComponent {
    public readonly rows = input.required<FormArray<ScopeRowForm>>();
    public readonly fields = input.required<ScopeFieldOption[]>();
    public readonly catalogue = input.required<ScopeCatalogue>();
    public readonly disabled = input(false);

    public readonly rowKindLabels = SCOPE_ROW_KIND_LABELS;
    public readonly rowKindHints = SCOPE_ROW_KIND_HINTS;
    public readonly rowKindIcons = SCOPE_ROW_KIND_ICONS;
    public readonly isAddMenuOpen = signal(false);

    /** Field rows always; a block row only when the catalogue lists the block. */
    public readonly addableKinds = computed<ScopeRowKind[]>(() => [
        'field',
        ...SCOPE_BLOCK_KINDS.filter(kind => this.catalogue().blocks.includes(kind))
    ]);

    public readonly kindItems = computed<ScopeOption[]>(() => this.addableKinds()
        .map(kind => ({ value: kind, label: SCOPE_ROW_KIND_LABELS[kind] })));

    private readonly fieldsByName = computed(() => new Map(this.fields().map(field => [field.name, field])));
    private readonly addButton = viewChild.required('addButton', { read: ElementRef<HTMLElement> });
    private readonly document = inject(DOCUMENT);
    private readonly host = inject<ElementRef<HTMLElement>>(ElementRef);
    private readonly injector = inject(Injector);
    private readonly changeDetector = inject(ChangeDetectorRef);
    /** ng-select rebuilds its options on every new array, which drops a click mid-hover. */
    private readonly optionCache = new WeakMap<ScopeRowForm, Map<string, ScopeOptionCacheEntry>>();

    /** The parent replaces rows in the same array (a check, a loaded filter), which OnPush alone would not redraw. */
    constructor() {
        effect(onCleanup => {
            const subscription = this.rows().valueChanges.subscribe(() => this.changeDetector.markForCheck());

            onCleanup(() => subscription.unsubscribe());
        });
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onAddRow(kind: ScopeRowKind): void {
        if (this.isAtLimit()) {
            return;
        }

        this.rows().push(createScopeRowForm(kind));
    }


    public onAddMenuOpenChange(isOpen: boolean): void {
        this.isAddMenuOpen.set(isOpen);

        if (!isOpen) {
            this.restoreFocusFromMenu();
        }
    }


    /** Moves focus only after a keyboard removal, so a click draws no focus ring. */
    public onRemoveRow(index: number): void {
        const fromKeyboard = this.document.activeElement?.matches(':focus-visible') ?? false;

        this.rows().removeAt(index);

        if (fromKeyboard) {
            afterNextRender(() => this.focusAfterRemoval(index), { injector: this.injector });
        }
    }


    /** Every other value belongs to the previous kind. */
    public onKindChange(row: ScopeRowForm): void {
        row.patchValue({
            field: null,
            op: null,
            valueMode: 'value',
            value: '',
            upper: '',
            listOptions: [],
            token: null,
            target: '',
            relation: ''
        });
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


    public onOperatorChange(row: ScopeRowForm): void {
        if (row.controls.valueMode.value === 'token' && !this.tokenItems(row).length) {
            row.patchValue({ valueMode: 'value', token: null });
        }
    }

/* ---------------------------------------------------- FUNCTIONS --------------------------------------------------- */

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

        return this.cachedOptions(row, 'valueModes', [field, row.controls.op.value, this.catalogue()],
            () => this.buildValueModeItems(row, field));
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

        return this.cachedOptions(row, 'values', [field],
            () => (field?.options ?? []).map(option => ({ value: option, label: option })));
    }


    public usesValueSelect(row: ScopeRowForm): boolean {
        const kind = this.fieldOf(row)?.kind;

        return isOptionKind(kind) || isCheckboxKind(kind);
    }


    /** The HTML input type of a typed value. */
    public inputType(row: ScopeRowForm): string {
        const kind = this.fieldOf(row)?.kind;

        if (row.controls.valueMode.value === 'days_ago' || kind === 'number') {
            return 'number';
        }

        return isDateKind(kind) ? 'date' : 'text';
    }


    public valueHint(row: ScopeRowForm): string {
        const kind = this.fieldOf(row)?.kind;

        if (row.controls.valueMode.value === 'days_ago') {
            return `0 means today; at most ${this.catalogue().limits.days_ago}.`;
        }

        return kind === 'ref' || kind === 'person' || kind === this.catalogue().multiple_person_kind
            ? 'The public ID of the object.'
            : '';
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    /** ngb refocuses its anchor, the button's host, which cannot take focus; a click elsewhere keeps its focus. */
    private restoreFocusFromMenu(): void {
        const active = this.document.activeElement;

        if (active && active !== this.document.body && !active.closest('.scope-add__menu')) {
            return;
        }

        this.addButton().nativeElement.querySelector('button')?.focus();
    }


    /** The removed row took the focused button with it; the next row's remove button, or Add, takes over. */
    private focusAfterRemoval(index: number): void {
        const removeButtons = this.host.nativeElement.querySelectorAll<HTMLButtonElement>('.scope-line__remove button');
        const target = removeButtons[Math.min(index, removeButtons.length - 1)]
            ?? this.addButton().nativeElement.querySelector('button');

        target?.focus();
    }


    private buildValueModeItems(row: ScopeRowForm, field: ScopeFieldOption | undefined): ScopeOption[] {
        if (this.tokenItems(row).length) {
            return [{ value: 'value', label: 'A fixed value' }, { value: 'token', label: 'The signed-in member' }];
        }

        if (isDateKind(field?.kind) && this.shapeOf(row) !== 'list') {
            return [{ value: 'value', label: 'A date' }, { value: 'days_ago', label: 'Days before today' }];
        }

        return [];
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
