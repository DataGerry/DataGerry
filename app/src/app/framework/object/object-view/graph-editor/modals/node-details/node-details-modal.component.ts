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

* You should have received a copy of the GNU Affero General Public License
* along with this program. If not, see <https://www.gnu.org/licenses/>.
*/
import {
    Component,
    inject,
    ChangeDetectionStrategy,
    ChangeDetectorRef,
    AfterViewInit,
    Input,
} from '@angular/core';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { GraphNode, NodeDetailsField } from '../../interfaces/graph.interfaces';
import { isIconField, toSafeIconSrc } from 'src/app/core/utils/icon-value.util';
import { LAYOUT_CONFIG } from '../../constants/graph.constants';

function normalise(v: unknown): unknown {
    return v === null || v === undefined || v === '' ? 'N/A' : v;
}

@Component({
    selector: 'app-node-details-modal',
    templateUrl: './node-details-modal.component.html',
    styleUrls: ['./node-details-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class NodeDetailsModalComponent implements AfterViewInit {
    @Input() nodeTypeConfigs:
        | Map<string, { icon: string; gradient: string }>
        | null = null;


    readonly LAYOUT_CONFIG = LAYOUT_CONFIG;

    /** always-rendered array; we fill it in loadNode() */
    customFields: NodeDetailsField[] = [];
    private viewInit = false;
    private _node: GraphNode | null = null;

    public readonly activeModal = inject(NgbActiveModal);
    private readonly cdr = inject(ChangeDetectorRef);

    ngAfterViewInit(): void {
        this.viewInit = true;
    }


    /**
     *  Load a GraphNode into the modal.
     * @param n the GraphNode to load
     */
    loadNode(n: GraphNode | null): void {
        this._node = n;

        // Always start fresh - clear any existing fields
        this.customFields = [];


        // Create a map of field names to labels from type_info
        const fieldLabelMap = new Map<string, string>();
        const iconFieldNames = new Set<string>();
        if (n?.ciNode?.type_info?.fields) {
            n.ciNode.type_info.fields.forEach(typeField => {
                fieldLabelMap.set(typeField.name, typeField.label);

                if (isIconField(typeField)) {
                    iconFieldNames.add(typeField.name);
                }
            });
        }


        const built: NodeDetailsField[] = [];

        // ONLY process fields from ciNode.linked_object.fields
        if (n?.ciNode?.linked_object?.fields) {
            const processedLabels = new Map<string, any>();

            n.ciNode.linked_object.fields.forEach((field) => {

                const fieldLabel = fieldLabelMap.get(field.name);
                if (!fieldLabel) {
                    return;
                }

                if (processedLabels.has(fieldLabel)) {
                    return;
                }

                processedLabels.set(fieldLabel, field.value);

                const iconSrc = iconFieldNames.has(field.name) ? toSafeIconSrc(field.value) : null;

                built.push({
                    key: fieldLabel,
                    value: iconFieldNames.has(field.name) && !iconSrc ? 'N/A' : normalise(field.value),
                    iconSrc
                });

            });
        }

        // Set new reference to force change detection
        this.customFields = [...built];

        if (this.viewInit) {
            this.cdr.detectChanges();
        }
    }


    /**
     * Returns the icon for a node type.
     * @param type The type of the node.
     * @returns The icon string or an empty string if no icon is found.
     */
    getNodeTypeIcon(type?: string | null): string {
        return (
            this.nodeTypeConfigs?.get(type!)?.icon
        );
    }


    get node(): GraphNode | null {
        return this._node;
    }


    trackByKey(_: number, f: { key: string }): string {
        return f.key;
    }
}
