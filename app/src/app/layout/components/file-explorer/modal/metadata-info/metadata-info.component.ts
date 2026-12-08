import { Component, inject, Input, OnInit, ChangeDetectionStrategy } from '@angular/core';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { FileElement } from '../../model/file-element';
import { BehaviorSubject } from 'rxjs';
import { ObjectService } from '../../../../../framework/services/object.service';
import { TypeService } from '../../../../../framework/services/type.service';
import { UserService } from '../../../../../management/services/user.service';

@Component({
    selector: 'cmdb-metadata-info',
    templateUrl: './metadata-info.component.html',
    styleUrls: ['./metadata-info.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class MetadataInfoComponent implements OnInit {

  /**
   * Data sharing between components
   */
  @Input() folderTree: FileElement[] = [];
  @Input() fileElement: FileElement;

  public selectedFileFolder: BehaviorSubject<any> = new BehaviorSubject<any>(null);
  public username: string;
  public refId: number[];

  public readonly activeModal = inject(NgbActiveModal);
  private readonly objectService = inject(ObjectService);
  private readonly typeService = inject(TypeService);
  private readonly userService = inject(UserService);

  ngOnInit(): void {
    const tempFile: any = Object.assign({}, this.fileElement);
    tempFile.public_id = this.fileElement.metadata.parent;
    this.selectedFileFolder.next(tempFile);

    const authorId = this.fileElement.metadata.author_id;

    this.userService.getUser(authorId).subscribe({
      next: user => this.username = `${user.user_name}`,
      error: () => this.username = `User #${authorId}`
    });

    const tempId = this.fileElement.metadata.reference;
    this.refId = typeof tempId === 'number' ? [tempId] : tempId;
  }

}
