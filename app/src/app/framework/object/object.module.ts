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
import { NgModule } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule, ReactiveFormsModule } from '@angular/forms';
import { MatMenuModule } from '@angular/material/menu';
import { MatIconModule } from '@angular/material/icon';

import { NgSelectModule } from '@ng-select/ng-select';
import { NgbDropdownModule, NgbTooltipModule } from '@ng-bootstrap/ng-bootstrap';
import { FontAwesomeModule } from '@fortawesome/angular-fontawesome';
import { ArchwizardModule } from '@rg-software/angular-archwizard';
import { QRCodeComponent } from 'angularx-qrcode';
import { NgxPaginationModule } from 'ngx-pagination';

import { ObjectRoutingModule } from './object-routing.module';
import { LayoutModule } from '../../layout/layout.module';
import { RenderModule } from '../render/render.module';
import { AuthModule } from '../../modules/auth/auth.module';
import { UsersModule } from '../../management/users/users.module';
import { TableModule } from '../../layout/table/table.module';

import { ObjectComponent } from './object.component';
import { ObjectViewComponent } from './object-view/object-view.component';
import { ObjectHeaderComponent } from './components/object-header/object-header.component';
import { ObjectQrComponent } from './components/object-qr/object-qr.component';
import { ObjectSummaryComponent } from './components/object-summary/object-summary.component';
import { ObjectExternalsComponent } from './components/object-externals/object-externals.component';
import { ObjectAddComponent } from './object-add/object-add.component';
import { ObjectFooterComponent } from './object-view/object-footer/object-footer.component';
import { IpamSupernetOverviewComponent } from './object-view/ipam-overview/ipam-supernet-overview/ipam-supernet-overview.component';
import { IpamSubnetOverviewComponent } from './object-view/ipam-overview/ipam-subnet-overview/ipam-subnet-overview.component';
import { IpamIpTableComponent } from './object-view/ipam-overview/components/ipam-ip-table/ipam-ip-table.component';
import { IpamIpDistributionComponent } from './object-view/ipam-overview/components/ipam-ip-distribution/ipam-ip-distribution.component';
import { IpamTypeDistributionComponent } from './object-view/ipam-overview/components/ipam-type-distribution/ipam-type-distribution.component';
import { IpamSupernetSubnetTableComponent } from './object-view/ipam-overview/components/ipam-supernet-subnet-table/ipam-supernet-subnet-table.component';
import { IpamUnassignIpModalComponent } from './object-view/ipam-overview/components/ipam-unassign-ip-modal/ipam-unassign-ip-modal.component';
import { IpamAssignIpModalComponent } from './object-view/ipam-overview/components/ipam-assign-ip-modal/ipam-assign-ip-modal.component';
import { PortsOverviewComponent } from './object-view/ports-overview/ports-overview.component';
import { PatchPanelTableComponent } from './object-view/ports-overview/components/patch-panel-table/patch-panel-table.component';
import { PortsTableComponent } from './object-view/ports-overview/components/ports-table/ports-table.component';
import { PortFormModalComponent } from './object-view/ports-overview/components/port-form-modal/port-form-modal.component';
import { PortBulkEditModalComponent } from './object-view/ports-overview/components/port-bulk-edit-modal/port-bulk-edit-modal.component';
import { PortBulkDeleteModalComponent } from './object-view/ports-overview/components/port-bulk-delete-modal/port-bulk-delete-modal.component';
import { PortCreateWizardModalComponent } from './object-view/ports-overview/components/port-create-wizard-modal/port-create-wizard-modal.component';
import { ConnectionFormModalComponent } from './object-view/ports-overview/components/connection-form-modal/connection-form-modal.component';
import { InterfaceLinksModalComponent } from './object-view/ports-overview/components/interface-links-modal/interface-links-modal.component';
import { InterfaceCandidatePickerComponent } from './object-view/ports-overview/components/interface-candidate-picker/interface-candidate-picker.component';
import { ConnectionEndpointPickerComponent } from './object-view/ports-overview/components/connection-endpoint-picker/connection-endpoint-picker.component';
import { ChoiceCardGroupComponent } from './object-view/ports-overview/components/choice-card-group/choice-card-group.component';
import { ObjectOptionPickerComponent } from './object-view/ports-overview/components/object-option-picker/object-option-picker.component';
import { CableCiPickerComponent } from './object-view/ports-overview/components/cable-ci-picker/cable-ci-picker.component';
import { RackOverviewComponent } from './object-view/rack-overview/rack-overview.component';
import { RackElevationComponent } from './object-view/rack-overview/components/rack-elevation/rack-elevation.component';
import { RackInspectorComponent } from './object-view/rack-overview/components/rack-inspector/rack-inspector.component';
import { RackTrayComponent } from './object-view/rack-overview/components/rack-tray/rack-tray.component';
import { RackNotesComponent } from './object-view/rack-overview/components/rack-notes/rack-notes.component';
import { RackMountModalComponent } from './object-view/rack-overview/components/rack-mount-modal/rack-mount-modal.component';
import { RackPlacementComponent } from './object-view/rack-overview/components/rack-placement/rack-placement.component';
import { RackObjectPickerComponent } from './object-view/rack-overview/components/rack-object-picker/rack-object-picker.component';
import { ObjectActionsComponent } from './components/object-actions/object-actions.component';
import { ObjectViewMetaComponent } from './components/object-view-meta/object-view-meta.component';
import { ObjectEditComponent } from './object-edit/object-edit.component';
import { ObjectViewRenderComponent } from './components/object-view-render/object-view-render.component';
import { ObjectCopyComponent } from './object-copy/object-copy.component';
import { ObjectTypeLabelComponent } from './components/object-type-label/object-type-label.component';
import { ObjectLogListComponent } from './components/object-log-list/object-log-list.component';
import { ObjectLogComponent } from './object-log/object-log.component';
import { ObjectLogChangeViewComponent } from './components/object-log-list/object-log-change-view/object-log-change-view.component';
import { ObjectLogUserComponent } from './components/object-log-list/object-log-user/object-log-user.component';
import { ObjectLogTimelineComponent } from './components/object-log-list/object-log-timeline/object-log-timeline.component';
import { ObjectDocsComponent } from './components/object-docs/object-docs.component';
import { ObjectAttachmentsComponent } from './components/object-attachments/object-attachments.component';
import { ObjectsByTypeComponent } from './objects-by-type/objects-by-type.component';
import { ObjectDeleteModalComponent } from './modals/object-delete-modal/object-delete-modal.component';
import { ObjectsDeleteModalComponent } from './modals/objects-delete-modal/objects-delete-modal.component';
import { ObjectTableActionsComponent } from './components/object-table-actions/object-table-actions.component';
import { ObjectTableHeadComponent } from './components/object-table-head/object-table-head.component';
import { ObjectReferencesTableComponent } from './components/object-references/object-references-table/object-references-table.component';
import { ObjectReferencesComponent } from './components/object-references/object-references.component';
import { ObjectReferencesByTypeComponent } from './components/object-references/object-references-by-type/object-references-by-type.component';
import { ObjectReferencesTypeColumnComponent } from './components/object-references/object-references-type-column/object-references-type-column.component';
import { ObjectBulkChangeComponent } from './object-bulk-change/object-bulk-change.component';
import { ObjectBulkChangeEditorComponent } from './object-bulk-change/object-bulk-change-editor/object-bulk-change-editor.component';
import { ObjectBulkChangePreviewComponent } from './object-bulk-change/object-bulk-change-preview/object-bulk-change-preview.component';
import { ObjectBulkChangeFailedComponent } from './object-bulk-change/object-bulk-change-complete/object-bulk-change-failed/object-bulk-change-failed.component';
import { ObjectBulkChangeCompleteComponent } from './object-bulk-change/object-bulk-change-complete/object-bulk-change-complete.component';
import { CoreModule } from 'src/app/core/core.module';
import { RelationRoleDialogComponent } from './object-view/relation-role-dialog/relation-role-dialog.component';
import { ObjectRelationsComponent } from './object-view/object-relations/object-relations.component';
import { ObjectTabDirective } from './object-view/object-relations/object-tab.directive';
import { LinkValueComponent } from 'src/app/core/components/field-values/link-value/link-value.component';
import { IconValueComponent } from 'src/app/core/components/field-values/icon-value/icon-value.component';
import { ObjectRelationTabContentComponent } from './object-view/object-relations/object-relation-tab-content/object-relation-tab-content.component';
import { ObjectRelationSelectModalComponent } from './object-view/object-relations/object-relation-select-modal/object-relation-select-modal.component';
import { RelationLogListComponent } from './components/object-relation-log-list/relation-log-list.component';
import { ChangesModalComponent } from './modals/object-relation-changes-modal/changes-modal.component';
import { RiskAssessmentModule } from 'src/app/toolbox/isms/risk-assessment/risk-assesment.module';
import { GraphEditorComponent } from './object-view/graph-editor/graph-editor.component';
import { GraphCanvasComponent } from './object-view/graph-editor/components/graph-canvas/graph-canvas.component';
import { GraphToolbarComponent } from './object-view/graph-editor/components/graph-toolbar/graph-toolbar.component';
import { GraphFilterPanelComponent } from './object-view/graph-editor/components/graph-filter-panel/graph-filter-panel.component';
import { GraphNodeComponent } from './object-view/graph-editor/components/graph-node/graph-node.component';
import { GraphLegendComponent } from './object-view/graph-editor/components/graph-legend/graph-legend.component';
import { GraphMinimapComponent } from './object-view/graph-editor/components/graph-minimap/graph-minimap.component';
import { GraphContextMenuComponent } from './object-view/graph-editor/components/graph-context-menu/graph-context-menu.component';
import { NodeDetailsModalComponent } from './object-view/graph-editor/modals/node-details/node-details-modal.component';
import { ProfileManagerModalComponent } from './object-view/graph-editor/modals/profile-manager/profile-manager-modal.component';
import { ProfileDeleteModalComponent } from './object-view/graph-editor/modals/profile-delete/profile-delete-modal.component';
import { CiExplorerLabelModalComponent } from './object-view/graph-editor/modals/ci-explorer-label/ci-explorer-label-modal.component';
import { ConnectionDetailsModalComponent } from './object-view/graph-editor/modals/connection-details/connection-details-modal.component';
import { CablingViewComponent } from './object-view/cabling-view/cabling-view.component';
import { SyncedObjectNoteComponent } from './components/synced-object-note/synced-object-note.component';
import { PersonGroupsPanelComponent } from './object-view/person-groups-panel/person-groups-panel.component';
/* ------------------------------------------------------------------------------------------------------------------ */

@NgModule({
    declarations: [
        ObjectViewComponent,
        ObjectHeaderComponent,
        ObjectQrComponent,
        ObjectSummaryComponent,
        ObjectExternalsComponent,
        ObjectAddComponent,
        ObjectFooterComponent,
        IpamSupernetOverviewComponent,
        IpamSubnetOverviewComponent,
        IpamIpTableComponent,
        IpamIpDistributionComponent,
        IpamTypeDistributionComponent,
        IpamSupernetSubnetTableComponent,
        IpamUnassignIpModalComponent,
        IpamAssignIpModalComponent,
        PortsOverviewComponent,
        PortsTableComponent,
        PatchPanelTableComponent,
        PortFormModalComponent,
        PortBulkEditModalComponent,
        PortBulkDeleteModalComponent,
        PortCreateWizardModalComponent,
        ConnectionFormModalComponent,
        InterfaceLinksModalComponent,
        RackOverviewComponent,
        RackElevationComponent,
        RackInspectorComponent,
        RackTrayComponent,
        RackNotesComponent,
        RackMountModalComponent,
        RackPlacementComponent,
        ObjectActionsComponent,
        ObjectViewRenderComponent,
        ObjectViewMetaComponent,
        ObjectEditComponent,
        ObjectCopyComponent,
        ObjectTypeLabelComponent,
        ObjectLogListComponent,
        ObjectLogComponent,
        ObjectLogChangeViewComponent,
        ObjectLogUserComponent,
        ObjectLogTimelineComponent,
        ObjectBulkChangeComponent,
        ObjectBulkChangePreviewComponent,
        ObjectBulkChangeEditorComponent,
        ObjectBulkChangePreviewComponent,
        ObjectDocsComponent,
        ObjectAttachmentsComponent,
        ObjectsByTypeComponent,
        ObjectTableActionsComponent,
        ObjectDeleteModalComponent,
        ObjectsDeleteModalComponent,
        ObjectTableHeadComponent,
        ObjectReferencesTableComponent,
        ObjectReferencesComponent,
        ObjectReferencesByTypeComponent,
        ObjectComponent,
        ObjectReferencesTypeColumnComponent,
        ObjectBulkChangeFailedComponent,
        ObjectBulkChangeCompleteComponent,
        RelationRoleDialogComponent,
        ObjectRelationsComponent,
        ObjectTabDirective,
        ObjectRelationTabContentComponent,
        ObjectRelationSelectModalComponent,
        RelationLogListComponent,
        ChangesModalComponent,
        GraphEditorComponent,
        GraphCanvasComponent,
        GraphToolbarComponent,
        GraphFilterPanelComponent,
        GraphNodeComponent,
        GraphMinimapComponent,
        GraphLegendComponent,
        GraphContextMenuComponent,
        NodeDetailsModalComponent,
        ProfileManagerModalComponent,
        ProfileDeleteModalComponent,
        CiExplorerLabelModalComponent,
        ConnectionDetailsModalComponent
       ],
    imports: [
        CommonModule,
        ObjectRoutingModule,
        AuthModule,
        LayoutModule,
        FormsModule,
        ReactiveFormsModule,
        NgSelectModule,
        NgbTooltipModule,
        NgbDropdownModule,
        FontAwesomeModule,
        ArchwizardModule,
        RenderModule,
        UsersModule,
        TableModule,
        NgxPaginationModule,
        MatMenuModule,
        MatIconModule,
        CoreModule,
        RiskAssessmentModule,
        QRCodeComponent,
        RackObjectPickerComponent,
        ConnectionEndpointPickerComponent,
        ChoiceCardGroupComponent,
        ObjectOptionPickerComponent,
        CableCiPickerComponent,
        SyncedObjectNoteComponent,
        PersonGroupsPanelComponent,
        InterfaceCandidatePickerComponent,
        CablingViewComponent,
        LinkValueComponent,
        IconValueComponent],
    exports: [
        ObjectViewRenderComponent,
        ObjectTableActionsComponent,
        ObjectLogChangeViewComponent,
        ObjectLogUserComponent
    ]
})
export class ObjectModule {}
