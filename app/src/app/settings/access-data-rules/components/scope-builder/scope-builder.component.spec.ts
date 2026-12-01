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
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { FormArray } from '@angular/forms';

import { ScopeCatalogue, ScopeFieldOption, ScopeRowForm, ScopeRowKind } from '../../models/scope-condition.model';
import { createScopeRowForm } from '../../utils/scope-condition.utils';
import { ScopeBuilderComponent } from './scope-builder.component';
/* ------------------------------------------------------------------------------------------------------------------ */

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
    relative_date_key: 'days_ago',
    limits: { conditions: 3, list_values: 1000, text_length: 1000, days_ago: 36500 }
};

const FIELDS: ScopeFieldOption[] = [{ name: 'status', label: 'Status', kind: 'text', options: [], selectable: [] }];

describe('ScopeBuilderComponent', () => {

    let fixture: ComponentFixture<ScopeBuilderComponent>;
    let rows: FormArray<ScopeRowForm>;

    const element = (): HTMLElement => fixture.nativeElement;
    const addButton = (): HTMLButtonElement => element().querySelector('.scope-add app-button button');
    const removeButtons = (): HTMLButtonElement[] =>
        Array.from(element().querySelectorAll<HTMLButtonElement>('.scope-line__remove button'));
    const menuItems = (): HTMLButtonElement[] =>
        Array.from(document.querySelectorAll<HTMLButtonElement>('.scope-add__menu .scope-add__item'));

    function render(kinds: ScopeRowKind[], catalogue: ScopeCatalogue = CATALOGUE): void {
        rows = new FormArray<ScopeRowForm>(kinds.map(kind => createScopeRowForm(kind)));
        fixture.componentRef.setInput('rows', rows);
        fixture.componentRef.setInput('fields', FIELDS);
        fixture.componentRef.setInput('catalogue', catalogue);
        fixture.detectChanges();
    }

    function press(target: HTMLElement, key: string): void {
        target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
        fixture.detectChanges();
    }

    beforeEach(() => {
        TestBed.configureTestingModule({ imports: [ScopeBuilderComponent] });
        fixture = TestBed.createComponent(ScopeBuilderComponent);
    });

    afterEach(() => fixture.destroy());

    it('draws one line per condition, joined by "and"', () => {
        render(['field', 'within']);

        const joins = Array.from(element().querySelectorAll('.scope-line__join')).map(join => join.textContent.trim());

        expect(joins).toEqual(['Where', 'and']);
        expect(element().querySelectorAll('fieldset.scope-line legend')[1].textContent).toContain('Condition 2');
    });


    it('shows the empty hint and no indent without conditions', () => {
        render([]);

        expect(element().querySelector('.scope-empty')).not.toBeNull();
        expect(element().querySelector('.scope-toolbar--indented')).toBeNull();
    });


    it('offers only the blocks the catalogue lists', () => {
        render([], { ...CATALOGUE, blocks: ['within'] });

        expect(fixture.componentInstance.kindItems().map(item => item.value)).toEqual(['field', 'within']);
    });

    it('clears every value of the previous kind but keeps the new kind', () => {
        render(['field']);
        const row = rows.at(0);
        row.patchValue({ kind: 'within', field: 'status', op: 'equals', value: 'Active', target: '12', relation: '4' });

        fixture.componentInstance.onKindChange(row);

        expect(row.getRawValue()).toEqual(jasmine.objectContaining({
            kind: 'within', field: null, op: null, value: '', target: '', relation: '', valueMode: 'value'
        }));
    });

    it('adds a condition of the picked kind from the menu', async () => {
        render([]);

        addButton().click();
        fixture.detectChanges();
        // ngb listens for a full mouse press on the next tick and closes one tick after mouseup.
        await new Promise(resolve => setTimeout(resolve));
        const item = menuItems()[2];
        item.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
        item.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
        item.click();
        await new Promise(resolve => setTimeout(resolve));
        fixture.detectChanges();

        expect(rows.length).toBe(1);
        expect(rows.at(0).controls.kind.value).toBe('in_network');
        expect(fixture.componentInstance.isAddMenuOpen()).toBeFalse();
        expect(document.activeElement).toBe(addButton());
    });


    it('opens the menu and moves into it with the arrow keys', () => {
        render([]);

        press(addButton(), 'ArrowDown');
        expect(fixture.componentInstance.isAddMenuOpen()).toBeTrue();
        expect(addButton().getAttribute('aria-expanded')).toBe('true');

        press(addButton(), 'ArrowDown');
        expect(document.activeElement).toBe(menuItems()[0]);
    });


    it('closes the menu on Tab', () => {
        render([]);
        addButton().click();
        fixture.detectChanges();

        press(addButton(), 'Tab');

        expect(fixture.componentInstance.isAddMenuOpen()).toBeFalse();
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
