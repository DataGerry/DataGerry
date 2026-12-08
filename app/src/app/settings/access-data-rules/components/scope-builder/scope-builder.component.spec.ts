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
import { Component, input, ChangeDetectionStrategy } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormArray } from '@angular/forms';
import { of } from 'rxjs';

import {
    ScopeCatalogue,
    ScopeConditionOption,
    ScopeFieldOption,
    ScopeRowForm,
    ScopeRowKind
} from '../../models/scope-condition.model';
import { ScopeUserOptionsService } from '../../services/scope-user-options.service';
import { createScopeRowForm } from '../../utils/scope-condition.utils';
import { ScopeRelatedToComponent } from '../scope-related-to/scope-related-to.component';
import { ScopeBuilderComponent } from './scope-builder.component';
/* ------------------------------------------------------------------------------------------------------------------ */

/** Stands in for the picker, which loads objects and relations. */
@Component({ selector: 'app-scope-related-to', template: '', changeDetection: ChangeDetectionStrategy.Eager })
class RelatedToStubComponent {
    public readonly row = input.required<ScopeRowForm>();
    public readonly disabled = input(false);
    public readonly dropdownHost = input('');
}

const CATALOGUE: ScopeCatalogue = {
    operators: ['equals', 'not_equals', 'in', 'exists', 'is_empty'],
    kind_operators: { text: ['equals', 'not_equals', 'in', 'exists', 'is_empty'] },
    multiple_person_kind: 'person-multiple',
    no_value_operators: ['exists', 'is_empty'],
    list_operators: ['in', 'not_in'],
    pair_operators: ['between'],
    blocks: ['within', 'in_network', 'related_to'],
    related_to_filter: 'relation',
    tokens: [],
    token_operators: [],
    person_tokens: [],
    me_operators: [],
    object_keys: [],
    date_tokens: [],
    now_operators: [],
    relative_date_key: 'days_ago',
    limits: { conditions: 3, list_values: 1000, text_length: 1000, days_ago: 36500 }
};

const FIELDS: ScopeFieldOption[] = [
    { name: 'status', label: 'Status', kind: 'text', options: [], selectable: [] },
    { name: 'size', label: 'Size', kind: 'number', options: [], selectable: [] }
];

const option = (value: string): ScopeConditionOption => ({ value, label: value, group: '' });

describe('ScopeBuilderComponent', () => {

    let fixture: ComponentFixture<ScopeBuilderComponent>;
    let rows: FormArray<ScopeRowForm>;

    const component = (): ScopeBuilderComponent => fixture.componentInstance;
    const element = (): HTMLElement => fixture.nativeElement;
    const addButton = (): HTMLButtonElement => element().querySelector('.scope-toolbar app-button button');
    const removeButtons = (): HTMLButtonElement[] =>
        Array.from(element().querySelectorAll<HTMLButtonElement>('.scope-line__remove button'));
    const conditionInputs = (): HTMLInputElement[] =>
        Array.from(element().querySelectorAll<HTMLInputElement>('.scope-line__condition input'));

    function render(kinds: ScopeRowKind[], catalogue: ScopeCatalogue = CATALOGUE): void {
        rows = new FormArray<ScopeRowForm>(kinds.map(kind => createScopeRowForm(kind)));
        fixture.componentRef.setInput('rows', rows);
        fixture.componentRef.setInput('fields', FIELDS);
        fixture.componentRef.setInput('catalogue', catalogue);
        fixture.detectChanges();
    }

    beforeEach(() => {
        TestBed.configureTestingModule({
            imports: [ScopeBuilderComponent],
            providers: [{ provide: ScopeUserOptionsService, useValue: { getUserOptions: () => of([]) } }]
        });
        TestBed.overrideComponent(ScopeBuilderComponent, {
            remove: { imports: [ScopeRelatedToComponent] },
            add: { imports: [RelatedToStubComponent] }
        });
        fixture = TestBed.createComponent(ScopeBuilderComponent);
    });

    afterEach(() => fixture.destroy());

    it('heads the rows with Condition, Operator and Value', () => {
        render(['field', 'within']);

        const headings = Array.from(element().querySelectorAll('.scope-head span')).map(span => span.textContent.trim());

        expect(headings).toEqual(['Condition', 'Operator', 'Value']);
        expect(element().querySelectorAll('fieldset.scope-line legend')[1].textContent).toContain('Condition 2');
    });


    it('shows the empty hint and no heading without conditions', () => {
        render([]);

        expect(element().querySelector('.scope-empty')).not.toBeNull();
        expect(element().querySelector('.scope-head')).toBeNull();
    });


    it('lists the fields, then only the blocks the catalogue offers', () => {
        render([], { ...CATALOGUE, blocks: ['within'] });

        expect(component().conditionItems()).toEqual([
            { value: 'field:status', label: 'Status', group: 'Field value' },
            { value: 'field:size', label: 'Size', group: 'Field value' },
            { value: 'within', label: 'Within a location', group: 'Placement' }
        ]);
    });


    it('groups the object keys apart from the Type fields', () => {
        rows = new FormArray<ScopeRowForm>([]);
        fixture.componentRef.setInput('rows', rows);
        fixture.componentRef.setInput('fields', [
            { name: 'author_id', label: 'Author', kind: 'user', options: [], selectable: [], objectKey: true },
            ...FIELDS
        ]);
        fixture.componentRef.setInput('catalogue', { ...CATALOGUE, blocks: [] });
        fixture.detectChanges();

        expect(component().conditionItems().map(item => item.group)).toEqual(['Every object', 'Field value', 'Field value']);
    });


    it('reads the condition of a field row and a block row', () => {
        render(['field', 'within']);
        rows.at(0).patchValue({ field: 'status' });

        expect(component().conditionOf(rows.at(0))).toBe('field:status');
        expect(component().conditionOf(rows.at(1))).toBe('within');
        expect(component().conditionOf(createScopeRowForm())).toBeNull();
    });


    it('turns a block row into a field row with the field\'s first operator', () => {
        render(['within']);
        rows.at(0).patchValue({ target: '12' });

        component().onConditionChange(rows.at(0), option('field:status'));

        expect(rows.at(0).getRawValue()).toEqual(jasmine.objectContaining({
            kind: 'field', field: 'status', op: 'equals', value: '', target: ''
        }));
    });


    it('turns a field row into a block row and drops its values', () => {
        render(['field']);
        rows.at(0).patchValue({ field: 'status', op: 'equals', value: 'Active', listOptions: ['a'] });

        component().onConditionChange(rows.at(0), option('related_to'));

        expect(rows.at(0).getRawValue()).toEqual(jasmine.objectContaining({
            kind: 'related_to', field: null, op: null, value: '', listOptions: [], target: '', relation: ''
        }));
    });


    it('empties the row when the condition is cleared', () => {
        render(['in_network']);
        rows.at(0).patchValue({ target: '10.0.0.0/8' });

        component().onConditionChange(rows.at(0), null);

        expect(rows.at(0).getRawValue()).toEqual(jasmine.objectContaining({ kind: 'field', field: null, op: null, target: '' }));
    });


    it('spans a location and the related object picker across Operator and Value', () => {
        render(['within', 'related_to']);

        const [within, related] = Array.from(element().querySelectorAll('fieldset.scope-line'));

        expect(within.querySelector('.scope-line__wide input').getAttribute('aria-label')).toBe('Location object ID');
        expect(related.querySelector('app-scope-related-to.scope-line__wide')).not.toBeNull();
    });


    it('flags a NUL character and a number beyond int64 on the row', () => {
        render(['field', 'field', 'within']);
        rows.at(0).patchValue({ field: 'status', op: 'equals', value: 'a\u0000b' });
        rows.at(1).patchValue({ field: 'size', op: 'in', listOptions: ['4', '9223372036854775808'] });
        rows.at(2).patchValue({ target: '9223372036854775808' });
        fixture.detectChanges();

        expect(component().valueError(rows.at(0), 'value')).toContain('NUL');
        expect(component().listError(rows.at(1))).toContain('"9223372036854775808"');
        expect(component().targetError(rows.at(2))).toContain('too large');
        expect(element().querySelectorAll('.invalid-feedback').length).toBe(3);
    });


    it('adds an empty row and focuses its condition', async () => {
        render(['within']);

        addButton().click();
        fixture.detectChanges();
        await fixture.whenStable();

        expect(rows.length).toBe(2);
        expect(rows.at(1).getRawValue()).toEqual(jasmine.objectContaining({ kind: 'field', field: null }));
        expect(document.activeElement).toBe(conditionInputs()[1]);
    });


    it('disables Add at the catalogue limit', () => {
        render(['field', 'field', 'field']);

        expect(addButton().disabled).toBeTrue();
        expect(element().querySelector('.scope-limit')).not.toBeNull();
    });


    it('moves focus to the next remove button after a keyboard removal', async () => {
        render(['field', 'within', 'in_network']);

        removeButtons()[1].focus();
        removeButtons()[1].click();
        fixture.detectChanges();
        await fixture.whenStable();

        expect(rows.length).toBe(2);
        expect(rows.at(1).controls.kind.value).toBe('in_network');
        expect(document.activeElement).toBe(removeButtons()[1]);
    });


    it('moves focus to Add after the last condition is removed by keyboard', async () => {
        render(['field']);

        removeButtons()[0].focus();
        removeButtons()[0].click();
        fixture.detectChanges();
        await fixture.whenStable();

        expect(rows.length).toBe(0);
        expect(document.activeElement).toBe(addButton());
    });


    it('leaves focus alone after a mouse removal', async () => {
        render(['field', 'within']);
        (document.activeElement as HTMLElement | null)?.blur();

        removeButtons()[0].click();
        fixture.detectChanges();
        await fixture.whenStable();

        expect(rows.length).toBe(1);
        expect(removeButtons()).not.toContain(document.activeElement as HTMLButtonElement);
    });
});
