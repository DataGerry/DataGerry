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
import { Component, inject, OnInit, TemplateRef, ViewChild, ChangeDetectionStrategy } from '@angular/core';
import { WebhookService } from '../../services/webhook.service';
import { WebhookRow } from '../../models/webhook.model';
import { WebhookOwnerService } from '../../services/webhook-owner.service';
import { Router } from '@angular/router';
import { ToastService } from 'src/app/layout/toast/toast.service';
import { DeleteModalService } from 'src/app/core/services/delete-modal.service';
import { LoaderService } from 'src/app/core/services/loader.service';
import { debounceTime, finalize, Subject, Subscription, switchMap } from 'rxjs';
import { FilterBuilderService } from 'src/app/core/services/filter-builder.service';
import { PermissionService } from 'src/app/modules/auth/services/permission.service';

@Component({
    selector: 'app-webhook-overview',
    templateUrl: './webhook-overview.component.html',
    styleUrls: ['./webhook-overview.component.scss'],
    changeDetection: ChangeDetectionStrategy.Eager,
    standalone: false
})
export class WebhookOverviewComponent implements OnInit {
    private readonly webhookService = inject(WebhookService);
    private readonly router = inject(Router);
    private readonly toast = inject(ToastService);
    private readonly deleteModalService = inject(DeleteModalService);
    private readonly loaderService = inject(LoaderService);
    private readonly filterBuilderService = inject(FilterBuilderService);
    private readonly permissionService = inject(PermissionService);
    private readonly webhookOwnerService = inject(WebhookOwnerService);

    public webhooks: WebhookRow[] = [];
    public totalWebhooks: number = 0;
    public page: number = 1;
    public limit: number = 10;
    public loading = false;
    public filter: string;
    private searchSubject: Subject<string> = new Subject<string>();
    private searchSubscription: Subscription;

    @ViewChild('actionsTemplate', { static: true }) actionsTemplate: TemplateRef<any>; // Reference the actions template
    @ViewChild('statusTemplate', { static: true }) statusTemplate: TemplateRef<any>; // Reference the template
    @ViewChild('ownerTemplate', { static: true }) ownerTemplate: TemplateRef<any>;


    public columns: Array<any>;
    public isLoading$ = this.loaderService.isLoading$;


    private searchableFields = [
        { name: 'public_id' },
        { name: 'url' },
    ];

    /** Keeps the actions column out of the table when no row action is available */
    private readonly canUseRowActions =
        this.hasWebhookRight('base.framework.webhook.edit') || this.hasWebhookRight('base.framework.webhook.delete');

    /* --------------------------------------------------- LIFECYCLE METHODS -------------------------------------------------- */

    ngOnInit(): void {
        this.searchSubscription = this.searchSubject.pipe(debounceTime(700)).subscribe(search => {
            this.filter = search || undefined;
            this.page = 1;
            this.loadWebhooks();
        })

        this.columns = [
            { display: 'ID', name: 'public_id_str', data: 'public_id', searchable: true, sortable: true, style: { width: '80px', 'text-align': 'center' } },
            { display: 'Name', name: 'name', data: 'name', sortable: true },
            { display: 'URL', name: 'url', data: 'url', sortable: true },
            { display: 'Owner', name: 'owner', data: 'owner_id', sortable: false, template: this.ownerTemplate, style: { width: '200px' } },
            { display: 'Status', name: 'active', data: 'active', sortable: false, template: this.statusTemplate, style: { width: '140px', 'text-align': 'center' } }
        ];

        if (this.canUseRowActions) {
            this.columns.push(
                { display: 'Actions', name: 'actions', template: this.actionsTemplate, sortable: false, style: { width: '80px', 'text-align': 'center' } }
            );
        }

        this.loadWebhooks();
    }


    ngOnDestroy(): void {
        this.searchSubscription?.unsubscribe();
    }

    /* --------------------------------------------------- API METHODS -------------------------------------------------- */

    /**
     * Loads all webhooks with the current pagination settings.
     * Sets the loading state, retrieves webhooks from the service, and updates component state.
     */
    private loadWebhooks(): void {
        this.loading = true;
        this.loaderService.show();

        const filterQuery = this.filterBuilderService.buildFilter(this.filter, this.searchableFields);
        this.webhookService.getAllWebhooks({
            filter: filterQuery,
            limit: this.limit,
            page: this.page,
            sort: 'name',
            order: 1,
        }).pipe(
            switchMap((data) => {
                this.totalWebhooks = data.total;
                return this.webhookOwnerService.withOwners(data.results ?? []);
            }),
            finalize(() => this.loaderService.hide())
        ).subscribe({
            next: (rows) => {
                this.webhooks = rows;
            },
            error: (error) => {
                this.webhooks = [];
                this.totalWebhooks = 0;
                this.toast.error(error?.error?.message)
            },
            complete: () => (this.loading = false),
        });
    }

    /* --------------------------------------------------- ACTIONS -------------------------------------------------- */


    /**
     * Navigates to the edit page for the specified webhook.
     * @param publicId - The public ID of the webhook to edit.
     */
    public editWebhook(publicId: number): void {
        this.router.navigate([`/webhooks/edit`, publicId]);
    }


    /**
     * Initiates the deletion process for the specified webhook.
     * @param publicId - The public ID of the webhook to delete.
     */
    public deleteWebhook(publicId: number): void {
        this.loaderService.show();

        this.webhookService.deleteWebhook(publicId).pipe(finalize(() => this.loaderService.hide())).subscribe({
            next: (res) => {
                this.toast.success('Webhook deleted Sucessfully')
                this.loadWebhooks()
            },
            error: (err) => {
                this.toast.error(err?.error?.message)
            }
        })
    }


    /**
     * Handles the page change event for pagination and reloads webhooks.
     * @param newPage - The new page number to load.
     */
    public onPageChange(newPage: number): void {
        this.page = newPage;
        this.loadWebhooks();
    }


    /**
     * Handles the change in page size, resets to the first page, and reloads webhooks.
     * @param newLimit - The new number of items per page.
     */
    public onPageSizeChange(newLimit: number): void {
        this.limit = newLimit;
        this.page = 1;
        this.loadWebhooks();
    }

    /**
     * Handles changes to the search input, updates the filter, resets to the first page, and reloads the webhooks.
     * @param search - The search query string.
     */
    public onSearchChange(search: string): void {
        this.searchSubject.next(search);
    }


    /**
     * Opens the delete confirmation modal and deletes the webhook once confirmed.
     * @param webhook - The webhook to delete.
     */
    public onDeleteWebhook(webhook: any): void {
        this.deleteModalService.confirmDelete({
            title: 'Delete Webhook',
            itemType: 'Webhook',
            itemName: webhook.name,
            warningMessage: 'This will delete this webhook and its associated data. This action cannot be undone!',
            warningIconClass: 'fas fa-exclamation-triangle',
            onConfirm: () => this.deleteWebhook(webhook.public_id)
        });
    }

    /* --------------------------------------------------- PRIVATE FUNCTIONS -------------------------------------------------- */

    private hasWebhookRight(right: string): boolean {
        return this.permissionService.hasRight(right) || this.permissionService.hasExtendedRight(right);
    }
}