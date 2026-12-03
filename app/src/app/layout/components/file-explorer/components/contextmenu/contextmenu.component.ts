import { Component, OnInit, ChangeDetectionStrategy } from '@angular/core';

@Component({
    selector: 'cmdb-contextmenu',
    templateUrl: './contextmenu.component.html',
    styleUrls: ['./contextmenu.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class ContextmenuComponent implements OnInit {

  constructor() { }

  ngOnInit() {
  }

}
