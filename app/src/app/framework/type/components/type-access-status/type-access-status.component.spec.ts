import { ComponentFixture, TestBed, fakeAsync, tick } from '@angular/core/testing';
import { provideRouter } from '@angular/router';

import { TypeAccessStatusComponent } from './type-access-status.component';
import { AccessOperation } from 'src/app/core/models/access-operation.model';

describe('TypeAccessStatusComponent', () => {
    let fixture: ComponentFixture<TypeAccessStatusComponent>;
    let component: TypeAccessStatusComponent;
    let host: HTMLElement;

    function render(allowedOperations: AccessOperation[], canManageAssignments = false): void {
        fixture.componentRef.setInput('allowedOperations', allowedOperations);
        fixture.componentRef.setInput('canManageAssignments', canManageAssignments);
        fixture.detectChanges();
    }

    const chip = (): HTMLButtonElement => host.querySelector('app-button button');
    const card = (): HTMLElement => host.querySelector('.type-access-card');
    const rows = (): string[] => Array.from(host.querySelectorAll('li')).map(row => row.textContent.replace(/\s+/g, ' ').trim());

    beforeEach(async () => {
        await TestBed.configureTestingModule({
            imports: [TypeAccessStatusComponent],
            providers: [provideRouter([])]
        }).compileComponents();

        fixture = TestBed.createComponent(TypeAccessStatusComponent);
        component = fixture.componentInstance;
        host = fixture.nativeElement;
    });

    describe('chip', () => {
        it('says full access when every action is allowed', () => {
            render(['view', 'create', 'edit', 'delete']);

            expect(chip().textContent).toContain('Full access');
            expect(component.summary().tone).toBe('success');
        });

        it('says view only when only viewing is allowed', () => {
            render(['view']);

            expect(chip().textContent).toContain('View only');
            expect(component.summary().tone).toBe('warning');
        });

        it('says partial access for any other mix', () => {
            render(['view', 'edit']);

            expect(chip().textContent).toContain('Partial access');
        });

        it('says no access when nothing is allowed', () => {
            render([]);

            expect(chip().textContent).toContain('No access');
            expect(component.summary().tone).toBe('neutral');
        });
    });

    describe('card', () => {
        it('starts closed and lists each action as allowed or not', () => {
            render(['view', 'edit']);

            expect(card().hidden).toBeTrue();
            expect(chip().getAttribute('aria-expanded')).toBe('false');
            expect(rows()).toEqual([
                'See them: allowed',
                'Add new ones: not allowed',
                'Change them: allowed',
                'Delete them: not allowed'
            ]);
        });

        it('opens on hover and stays open while the pointer crosses to it', fakeAsync(() => {
            render(['view']);

            host.dispatchEvent(new MouseEvent('mouseenter'));
            fixture.detectChanges();
            expect(card().hidden).toBeFalse();

            host.dispatchEvent(new MouseEvent('mouseleave'));
            tick(100);
            host.dispatchEvent(new MouseEvent('mouseenter'));
            tick(300);
            fixture.detectChanges();
            expect(card().hidden).toBeFalse();
        }));

        it('closes a short moment after the pointer leaves', fakeAsync(() => {
            render(['view']);

            host.dispatchEvent(new MouseEvent('mouseenter'));
            host.dispatchEvent(new MouseEvent('mouseleave'));
            tick(300);
            fixture.detectChanges();

            expect(card().hidden).toBeTrue();
        }));

        it('stays open after a click until Escape', fakeAsync(() => {
            render(['view']);

            chip().click();
            host.dispatchEvent(new MouseEvent('mouseleave'));
            tick(300);
            fixture.detectChanges();
            expect(card().hidden).toBeFalse();
            expect(chip().getAttribute('aria-expanded')).toBe('true');

            document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
            fixture.detectChanges();
            expect(card().hidden).toBeTrue();
        }));

        it('closes on a click outside', () => {
            render(['view']);

            chip().click();
            fixture.detectChanges();
            document.body.click();
            fixture.detectChanges();

            expect(card().hidden).toBeTrue();
        });

        it('offers the assignments link only to users who may view the access rules', () => {
            render(['view']);
            expect(host.querySelector('a')).toBeNull();

            render(['view'], true);
            expect(host.querySelector('a')?.textContent).toContain('Manage assignments');
            expect(host.querySelector('a')?.getAttribute('href')).toBe('/settings/access-data-rules/assignments');
        });

        it('closes on Escape from inside the card and returns focus to the chip', () => {
            document.body.appendChild(host);
            render(['view'], true);
            fixture.autoDetectChanges();
            chip().focus();
            (host.querySelector('a') as HTMLElement).focus();

            document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
            fixture.detectChanges();

            expect(document.activeElement).toBe(chip());
            expect(card().hidden).toBeTrue();
            host.remove();
        });

        it('hides who has access until the assignments are known', () => {
            render(['view'], true);
            expect(host.textContent).not.toContain('Who has access');
        });

        it('lists each assignment reaching the Type with its group and role', () => {
            fixture.componentRef.setInput('typeAccess', [
                { assignmentId: 1, groupLabel: 'Operations', roleName: 'Server editors', operations: 'view, edit' }
            ]);
            render(['view'], true);

            const entry = host.querySelector('.type-access-card__entry') as HTMLElement;

            expect(host.textContent).toContain('Who has access');
            expect(entry.querySelector('.type-access-card__group')?.textContent?.trim()).toBe('Operations');
            expect(entry.querySelector('.type-access-card__role')?.textContent?.trim()).toBe('Server editors: view, edit');
        });

        it('says only administrators reach the Type when no assignment names it', () => {
            fixture.componentRef.setInput('typeAccess', []);
            render(['view'], true);

            expect(host.textContent).toContain('Only administrators reach these objects');
        });
    });
});
