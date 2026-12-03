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
import { ChangeDetectionStrategy, Component, ElementRef, ViewChild } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { NgSelectComponent, NgSelectModule } from '@ng-select/ng-select';

import { CloseOnScrollOutDirective } from './close-on-scroll-out.directive';
/* ------------------------------------------------------------------------------------------------------------------ */

@Component({
  template: `
    <div #scroller style="height: 100px; overflow: auto">
      <div style="height: 40px"></div>
      <ng-select dgCloseOnScrollOut [items]="items" style="display: block; height: 38px"></ng-select>
      <div style="height: 400px"></div>
    </div>
    <div #other style="height: 50px; overflow: auto"><div style="height: 200px"></div></div>
  `,
  imports: [NgSelectModule, CloseOnScrollOutDirective],
  changeDetection: ChangeDetectionStrategy.Eager
})
class ScrollHostComponent {
  public readonly items = ['Rack', 'Server'];
  @ViewChild(NgSelectComponent) public select!: NgSelectComponent;
  @ViewChild('scroller') public scroller!: ElementRef<HTMLElement>;
  @ViewChild('other') public other!: ElementRef<HTMLElement>;
}


describe('CloseOnScrollOutDirective', () => {
  let fixture: ComponentFixture<ScrollHostComponent>;
  let host: ScrollHostComponent;

  function scroll(element: HTMLElement, top: number): void {
    element.scrollTop = top;
    element.dispatchEvent(new Event('scroll'));
  }

  beforeEach(() => {
    TestBed.configureTestingModule({ imports: [ScrollHostComponent] });
    fixture = TestBed.createComponent(ScrollHostComponent);
    fixture.detectChanges();
    host = fixture.componentInstance;
    host.select.open();
  });

  afterEach(() => fixture.destroy());


  it('closes the list once the container scrolls the select out of view', () => {
    scroll(host.scroller.nativeElement, 200);

    expect(host.select.isOpen()).toBeFalse();
  });


  it('keeps the list open while part of the select is still visible', () => {
    scroll(host.scroller.nativeElement, 60);

    expect(host.select.isOpen()).toBeTrue();
  });


  it('ignores a container that does not hold the select', () => {
    scroll(host.other.nativeElement, 150);

    expect(host.select.isOpen()).toBeTrue();
  });


  it('stops watching once the list is closed', () => {
    host.select.close();
    const close = spyOn(host.select, 'close');

    scroll(host.scroller.nativeElement, 200);

    expect(close).not.toHaveBeenCalled();
  });
});
