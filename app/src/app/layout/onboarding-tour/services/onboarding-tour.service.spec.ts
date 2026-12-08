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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/

import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';

import { PermissionService } from '../../../modules/auth/services/permission.service';
import { PRODUCT_TOUR } from '../models/onboarding-tour-steps';
import { TourDefinition } from '../models/onboarding-tour.model';
import { OnboardingTourService } from './onboarding-tour.service';
/* ------------------------------------------------------------------------------------------------------------------ */

describe('OnboardingTourService', () => {

    let service: OnboardingTourService;
    let router: { url: string; navigateByUrl: jasmine.Spy };
    let permissions: jasmine.SpyObj<PermissionService>;

    const guide: TourDefinition = {
        duration: 'About 1 minute',
        chapters: [
            { title: 'First', text: 'One', icon: 'fas fa-1' },
            { title: 'Unused', text: 'No step', icon: 'fas fa-2' }
        ],
        steps: [
            { id: 'intro', kind: 'intro', chapter: 'Guide', icon: 'fas fa-a', title: 'Intro', text: 'Hi', route: '/a' },
            { id: 'one', kind: 'spotlight', chapter: 'First', icon: 'fas fa-b', title: 'One', text: 'Step', route: '/b' },
            {
                id: 'locked', kind: 'spotlight', chapter: 'First', icon: 'fas fa-c', title: 'Locked', text: 'Hidden',
                right: 'base.secret'
            },
            { id: 'done', kind: 'outro', chapter: 'Guide', icon: 'fas fa-d', title: 'Done', text: 'Bye' }
        ]
    };

    beforeEach(() => {
        router = { url: '/', navigateByUrl: jasmine.createSpy('navigateByUrl') };
        permissions = jasmine.createSpyObj<PermissionService>('PermissionService', ['hasRight', 'hasExtendedRight']);
        permissions.hasRight.and.callFake(right => right !== 'base.secret');
        permissions.hasExtendedRight.and.returnValue(false);

        TestBed.configureTestingModule({
            providers: [
                { provide: Router, useValue: router },
                { provide: PermissionService, useValue: permissions }
            ]
        });

        service = TestBed.inject(OnboardingTourService);
    });


    it('runs the product tour by default', () => {
        service.start();

        expect(service.isActive()).toBeTrue();
        expect(service.duration()).toBe(PRODUCT_TOUR.duration);
        expect(service.currentStep()?.id).toBe(PRODUCT_TOUR.steps[0].id);
    });


    it('runs a given tour with its own chapters and duration', () => {
        service.start(guide);

        expect(service.duration()).toBe('About 1 minute');
        expect(service.steps().map(step => step.id)).toEqual(['intro', 'one', 'done']);
        expect(service.chapters().map(chapter => chapter.title)).toEqual(['First']);
        expect(router.navigateByUrl).toHaveBeenCalledWith('/a');
    });


    it('opens the route of the next step', () => {
        service.start(guide);
        service.next();

        expect(service.currentStep()?.id).toBe('one');
        expect(router.navigateByUrl).toHaveBeenCalledWith('/b');
    });


    it('switches from one tour to another', () => {
        service.start(guide);
        service.next();
        service.start();

        expect(service.currentIndex()).toBe(0);
        expect(service.duration()).toBe(PRODUCT_TOUR.duration);
        expect(service.chapters().map(chapter => chapter.title))
            .toEqual(PRODUCT_TOUR.chapters.map(chapter => chapter.title));
    });


    it('ends on the last step', () => {
        service.start(guide);
        service.next();
        service.next();
        service.next();

        expect(service.isActive()).toBeFalse();
        expect(service.currentStep()).toBeNull();
    });
});
