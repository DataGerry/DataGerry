import { ComponentFixture, TestBed } from '@angular/core/testing';
import { SidebarComponent } from './sidebar.component';
import { SidebarService } from '../../services/sidebar.service';
import { TypeService } from '../../../framework/services/type.service';
import { UserService } from '../../../management/services/user.service';
import { By } from '@angular/platform-browser';
import { Renderer2, ElementRef, NO_ERRORS_SCHEMA } from '@angular/core';
import { of, ReplaySubject } from 'rxjs';
import { CmdbCategoryTree } from '../../../framework/models/cmdb-category';
import { APIGetMultiResponse } from '../../../services/models/api-response';
import { CmdbType } from 'src/app/framework/models/cmdb-type';
import { provideHttpClient, withInterceptorsFromDi, withXhr } from '@angular/common/http';
import { provideHttpClientTesting } from '@angular/common/http/testing';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';

class MockElementRef extends ElementRef {
    constructor() {
        super(null);
    }
}

describe('SidebarComponent', () => {
    let component: SidebarComponent;
    let fixture: ComponentFixture<SidebarComponent>;
    let sidebarService: SidebarService;
    let typeService: TypeService;
    let userService: UserService;

    beforeEach(async () => {
        const sidebarServiceMock = {
            loadCategoryTree: jasmine.createSpy('loadCategoryTree'),
            clearCache: jasmine.createSpy('clearCache'),
            categoryTree: new ReplaySubject<CmdbCategoryTree>(1),
            selectedMenu: 'categories'
        };

        const typeServiceMock = {
            getUncategorizedTypes: jasmine.createSpy('getUncategorizedTypes').and.returnValue(of({
                results: []
            } as APIGetMultiResponse<CmdbType>)),
            getTypes: jasmine.createSpy('getTypes').and.returnValue(of({
                results: []
            } as APIGetMultiResponse<CmdbType>))
        };

        const userServiceMock = {
            getCurrentUser: jasmine.createSpy('getCurrentUser').and.returnValue({} as any)
        };

        await TestBed.configureTestingModule({
            declarations: [SidebarComponent],
            providers: [
                { provide: SidebarService, useValue: sidebarServiceMock },
                { provide: TypeService, useValue: typeServiceMock },
                { provide: UserService, useValue: userServiceMock },
                Renderer2,
                { provide: ElementRef, useClass: MockElementRef },
                provideHttpClient(withXhr(), withInterceptorsFromDi()),
                provideHttpClientTesting()
            ],
            schemas: [NO_ERRORS_SCHEMA]
        }).compileComponents();

        sidebarService = TestBed.inject(SidebarService);
        typeService = TestBed.inject(TypeService);
        userService = TestBed.inject(UserService);
    });


    beforeEach(() => {
        fixture = TestBed.createComponent(SidebarComponent);
        component = fixture.componentInstance;
        fixture.detectChanges();
    });


    it('should create', () => {
        expect(component).toBeTruthy();
    });


    it('should initialize and call loadCategoryTree', () => {
        expect(sidebarService.loadCategoryTree).toHaveBeenCalled();
    });


    it('should toggle sidebar expansion state', () => {
        const expandButton = fixture.debugElement.query(By.css('#expand-button'));
        if (expandButton) {
            expandButton.nativeElement.click();
            fixture.detectChanges();
            expect(component.isExpanded).toBeTrue();

            expandButton.nativeElement.click();
            fixture.detectChanges();
            expect(component.isExpanded).toBeFalse();
        }
    });


    it('should update selected menu on click', () => {
        const categoriesLabel = fixture.debugElement.query(By.css('.sidebar-menu-item[value="categories"]'));
        const locationsLabel = fixture.debugElement.query(By.css('.sidebar-menu-item[value="locations"]'));

        if (categoriesLabel) {
            categoriesLabel.nativeElement.click();
            fixture.detectChanges();
            expect(component.selectedMenu).toBe('categories');
            expect(sidebarService.selectedMenu).toBe('categories');
        }

        if (locationsLabel) {
            locationsLabel.nativeElement.click();
            fixture.detectChanges();
            expect(component.selectedMenu).toBe('locations');
            expect(sidebarService.selectedMenu).toBe('locations');
        }
    });


    it('should reset filter term', () => {
        component.filterTerm.setValue('test');
        fixture.detectChanges();
        const clearButton = fixture.debugElement.query(By.css('.fa-times'));
        if (clearButton) {
            clearButton.nativeElement.click();
            fixture.detectChanges();
            expect(component.filterTerm.value).toBe('');
        }
    });


    describe('Networks tab', () => {

        const networksTabs = (sidebar: ComponentFixture<SidebarComponent>) => sidebar.debugElement
            .queryAll(By.css('.sb-subtab'))
            .filter(tab => tab.nativeElement.textContent.includes('Networks'));

        const createSidebar = (canViewIpam: boolean, storedMenu = 'categories') => {
            spyOn(TestBed.inject(PermissionService), 'canAccess').and.returnValue(canViewIpam);
            sidebarService.selectedMenu = storedMenu;

            const sidebar = TestBed.createComponent(SidebarComponent);
            sidebar.detectChanges();
            sidebar.componentInstance.selectTopTab('navigation');
            sidebar.detectChanges();

            return sidebar;
        };

        it('is hidden without the IPAM view right', () => {
            expect(networksTabs(createSidebar(false)).length).toBe(0);
        });

        it('is shown with the IPAM view right', () => {
            expect(networksTabs(createSidebar(true)).length).toBe(1);
        });

        it('does not reopen a stored IPAM tab for a user without the right', () => {
            const sidebar = createSidebar(false, 'ipam');

            expect(sidebarService.selectedMenu).not.toBe('ipam');
            expect(sidebar.componentInstance.selectedMenu).not.toBe('ipam');
        });
    });

});
