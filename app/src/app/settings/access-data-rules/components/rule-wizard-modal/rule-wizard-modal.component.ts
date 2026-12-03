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
* along with this program.  If not, see <https://www.gnu.org/licenses/>.
*/
import { DOCUMENT } from '@angular/common';
import {
    ChangeDetectionStrategy,
    Component,
    DestroyRef,
    ElementRef,
    Injector,
    OnInit,
    afterNextRender,
    computed,
    effect,
    inject,
    untracked,
    viewChild
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ReactiveFormsModule } from '@angular/forms';
import { NgbActiveModal } from '@ng-bootstrap/ng-bootstrap';
import { finalize } from 'rxjs';

import { ButtonSize } from 'src/app/core/components/base/button/app-button.types';
import { CoreModule } from 'src/app/core/core.module';
import { LoaderService } from 'src/app/core/services/loader.service';
import { isTouchScreen } from 'src/app/core/utils/touch-screen.utils';
import { ToastService } from 'src/app/layout/toast/toast.service';
import {
    AccessRuleSaveResult,
    RULE_WIZARD_STEP_ORDER,
    RULE_WIZARD_STEP_TEXTS,
    RuleCheckStatus,
    RuleWizardOptions,
    RuleWizardStep
} from '../../models/rule-wizard.model';
import { AccessRuleService } from '../../services/access-rule.service';
import { AccessSafeguardService } from '../../services/access-safeguard.service';
import { RuleWizardCheckService } from '../../services/rule-wizard-check.service';
import { RuleWizardOptionsService } from '../../services/rule-wizard-options.service';
import { RuleWizardStateService } from '../../services/rule-wizard-state.service';
import { accessErrorMessage } from '../../utils/access-error.utils';
import { RuleWizardAccessStepComponent } from '../rule-wizard-access-step/rule-wizard-access-step.component';
import { RuleWizardDetailsStepComponent } from '../rule-wizard-details-step/rule-wizard-details-step.component';
import { RuleWizardFieldsStepComponent } from '../rule-wizard-fields-step/rule-wizard-fields-step.component';
import { RuleWizardGroupStepComponent } from '../rule-wizard-group-step/rule-wizard-group-step.component';
import { RuleWizardObjectsStepComponent } from '../rule-wizard-objects-step/rule-wizard-objects-step.component';
import { RuleWizardRailComponent } from '../rule-wizard-rail/rule-wizard-rail.component';
import { RuleWizardReviewStepComponent } from '../rule-wizard-review-step/rule-wizard-review-step.component';
/* ------------------------------------------------------------------------------------------------------------------ */

/** The second click of a double click would otherwise skip the step that just opened. */
const STEP_CHANGE_GUARD_MS = 400;

/** Builds a scope role and its assignment step by step; the backend writes both together or neither. */
@Component({
    selector: 'app-rule-wizard-modal',
    imports: [
        CoreModule,
        ReactiveFormsModule,
        RuleWizardRailComponent,
        RuleWizardDetailsStepComponent,
        RuleWizardGroupStepComponent,
        RuleWizardAccessStepComponent,
        RuleWizardObjectsStepComponent,
        RuleWizardFieldsStepComponent,
        RuleWizardReviewStepComponent
    ],
    providers: [RuleWizardStateService, RuleWizardCheckService],
    templateUrl: './rule-wizard-modal.component.html',
    styleUrls: ['./rule-wizard-modal.component.scss'],
    changeDetection: ChangeDetectionStrategy.OnPush
})
export class RuleWizardModalComponent implements OnInit {
    public options: RuleWizardOptions = { groups: [], scopeRoles: [], typeOptions: [] };
    /** Frontend hints only; the backend judges every save. */
    public canSave = false;
    public canCreateRole = false;

    public readonly activeModal = inject(NgbActiveModal);
    public readonly state = inject(RuleWizardStateService);
    public readonly check = inject(RuleWizardCheckService);
    private readonly optionsService = inject(RuleWizardOptionsService);
    private readonly ruleService = inject(AccessRuleService);
    private readonly safeguardService = inject(AccessSafeguardService);
    private readonly loaderService = inject(LoaderService);
    private readonly toastService = inject(ToastService);
    private readonly destroyRef = inject(DestroyRef);
    private readonly document = inject(DOCUMENT);
    private readonly injector = inject(Injector);

    public readonly Step = RuleWizardStep;
    public readonly firstStep = RULE_WIZARD_STEP_ORDER[0];
    public readonly stepCount = RULE_WIZARD_STEP_ORDER.length;
    /** Touch screens get the 44px button size. */
    public readonly footerButtonSize: ButtonSize = isTouchScreen() ? 'lg' : 'md';

    public readonly stepText = computed(() => RULE_WIZARD_STEP_TEXTS[this.state.stepIndex()]);
    public readonly isLastStep = computed(() => this.state.stepIndex() === RuleWizardStep.Review);
    /** Only a lasting block disables it; a focused button that turns disabled drops focus out of the dialog. */
    public readonly isPrimaryDisabled = computed(() => this.isLastStep() && !!this.check.saveBlockedReason());

    private readonly primaryButton = viewChild('primaryButton', { read: ElementRef<HTMLElement> });
    private readonly stepPane = viewChild<ElementRef<HTMLElement>>('stepPane');
    private readonly stepTitle = viewChild<ElementRef<HTMLElement>>('stepTitle');
    private lastStepChange = 0;

    /** "Check again" leaves the view while it is focused; focus then goes back to the primary action. */
    constructor() {
        let previousStatus: RuleCheckStatus = 'idle';

        effect(() => {
            const status = this.check.current().status;

            if (previousStatus === 'checking' && status !== 'checking') {
                untracked(() => this.restoreLostFocus());
            }

            previousStatus = status;
        });
    }

/* --------------------------------------------------- LIFE CYCLE --------------------------------------------------- */

    public ngOnInit(): void {
        this.state.init(this.options, { canSave: this.canSave, canCreateRole: this.canCreateRole });
        this.loadOptions();
    }

/* ---------------------------------------------------- EVENTS ------------------------------------------------------ */

    public onStepSelect(step: RuleWizardStep): void {
        this.goToStep(step);
    }


    public onBack(): void {
        if (this.state.stepIndex() > this.firstStep) {
            this.goToStep(this.state.stepIndex() - 1);
        }
    }


    /** The footer carries one primary action: Next until the review, then Create rule. */
    public onPrimary(): void {
        const step = this.state.stepIndex();

        if (performance.now() - this.lastStepChange < STEP_CHANGE_GUARD_MS) {
            return;
        }

        if (step === RuleWizardStep.Review) {
            this.onSave();
            return;
        }

        if (!this.state.isStepValid(step)) {
            this.state.markStepTouched(step);
            return;
        }

        this.goToStep(step + 1);
    }


    public onSave(): void {
        if (this.state.isSaving() || this.check.saveBlockedReason()) {
            return;
        }

        const invalidStep = this.state.firstInvalidStep();

        if (invalidStep !== undefined) {
            this.state.markStepTouched(invalidStep);

            if (invalidStep !== this.state.stepIndex()) {
                this.goToStep(invalidStep);
            }

            return;
        }

        const request = this.state.buildRequest();

        if (!request || !this.check.isCurrent()) {
            this.check.run();
            return;
        }

        this.state.isSaving.set(true);
        this.loaderService.show();

        this.safeguardService.withUnrestrictConfirm(
            unrestrict => this.ruleService.saveRule(request, unrestrict),
            this.state.typeLabels
        ).pipe(
            finalize(() => {
                this.loaderService.hide();
                this.state.isSaving.set(false);
            }),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: saved => {
                if (saved) {
                    this.toastService.success(this.savedMessage(saved));
                    this.activeModal.close('saved');
                }
            },
            error: error => this.toastService.error(accessErrorMessage(error, 'The rule could not be saved.'))
        });
    }

/* ------------------------------------------------ PRIVATE FUNCTIONS ----------------------------------------------- */

    private loadOptions(): void {
        this.loaderService.show();

        this.optionsService.load(this.options.groups).pipe(
            finalize(() => this.loaderService.hide()),
            takeUntilDestroyed(this.destroyRef)
        ).subscribe({
            next: loaded => this.state.applyLoadedOptions(loaded),
            error: error => this.toastService.error(accessErrorMessage(error, 'The rule options could not be loaded.'))
        });
    }


    /** Opens a step at its top and moves focus to its heading. */
    private goToStep(step: RuleWizardStep): void {
        this.lastStepChange = performance.now();
        this.state.goTo(step);

        if (step === RuleWizardStep.Review) {
            this.check.run();
        }

        afterNextRender(() => {
            const pane = this.stepPane()?.nativeElement;

            if (pane) {
                pane.scrollTop = 0;
            }

            this.stepTitle()?.nativeElement.focus({ preventScroll: true });
        }, { injector: this.injector });
    }


    private restoreLostFocus(): void {
        afterNextRender(() => {
            const active = this.document.activeElement;

            if (!active || active === this.document.body) {
                this.primaryButton()?.nativeElement.querySelector('button')?.focus();
            }
        }, { injector: this.injector });
    }


    private savedMessage(saved: AccessRuleSaveResult): string {
        const label = this.state.groupLabel();
        const group = label ? `"${label}"` : 'the user group';

        return saved.role_reused
            ? `The rule was saved: ${group} holds the existing scope role "${saved.result.role.name}".`
            : `The rule was saved: ${group} holds the new scope role "${saved.result.role.name}".`;
    }
}
