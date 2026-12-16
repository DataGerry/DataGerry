# Documentation screenshots

`capture.mjs` regenerates the DataGerry 3.3 and 3.4 screenshots in `docs/source/img/`
from a running DataGerry instance with sample data, so they can be refreshed
after a UI change instead of being re-shot by hand.

```sh
npm i playwright-core
npx playwright-core install chromium        # or point CHROMIUM at a Chrome binary

DG_BASE=https://cloud.example.com \
DG_USER=admin@example.com DG_PASS='...' \
DG_SUBSCRIPTION=Medium \
node capture.mjs                             # every shot -> ./out

ONLY=racks,ports node capture.mjs            # some groups (or single steps: ONLY=ports/table)
ONLY=access,dg_assistant/new node capture.mjs   # 3.4 shots (see "3.4 shots" below)
OUT=/tmp/shots node capture.mjs              # other output directory
STATE=/tmp/dg-login.json node capture.mjs    # cache the login between runs
```

| Variable          | Meaning |
|-------------------|---------|
| `DG_BASE`         | Frontend URL of the instance (no trailing slash). |
| `DG_USER`         | Login: a user name, or the e-mail address on a cloud instance. |
| `DG_PASS`         | Password. Never commit it; pass it from the environment. |
| `DG_SUBSCRIPTION` | Cloud only: the subscription to pick after login. |
| `DG_IDS`          | JSON that overrides the public IDs of the sample objects, e.g. `{"rack":12}`. |
| `DG_IDS34`        | The same for the 3.4 shots (`ID34` block), e.g. `{"location":1076}`. |
| `DG_USER_LABEL`   | 3.4 `users/edit_groups`: user name of the row to open in the user list (default: the last row). |
| `DG_MASK`         | Regular expression; text and input values matching it are blurred in every shot (names of real people on a shared test system). Keep the expression out of the repository. |
| `LOCALE`          | Browser locale, default `en-US`. |
| `CHROMIUM`        | Path to the Chromium/Chrome binary (default: the one `playwright-core install` put in place). |

The output has the same layout as `docs/source/img/`, so

```sh
cp -r out/* ../../source/img/
```

puts every file in place. Look at every image before committing it.

## Safety

The script is read-only. A route guard aborts every request that is not
`GET`, `HEAD` or `OPTIONS` (except the login) and prints it as `BLOCKED`, so even
an accidental click on *Save* cannot change the instance. Forms and dialogs are
only opened, sometimes filled in for the picture, and then cancelled; a type
builder or bulk change is never saved.

The only `POST` requests let through are dry runs that judge or preview and
write nothing (`PREVIEW_POSTS` in `capture.mjs`; checked against the 3.4 code
in `cmdb/interface/rest_api/routes/`):

| Route | Used by | Why it is read-only |
|-------|---------|---------------------|
| `POST /access/assignments/check` | assignment dialog, **Check conditions** | `check_assignment_scope` only judges the scope against the role's Types and returns it. |
| `POST /access/assignments/simulate` | assignment **Preview** | `simulate_assignment` counts what the assignment would reach; documented as "nothing written". |
| `POST /access/rules/check` | rule wizard, review step | `check_rule`: the save's validation (`judge_rule`) plus the simulation; the write is a separate `write_rule` used only by `POST /access/rules`. |
| `POST /access/field_rules/check` | field rule dialog, **Check rule** | `judged_rule` + `rule_reach`, "storing nothing". |
| `POST /access/field_protection/regex_test` | field protection dialog, **Test** | `test_pattern` matches sample values against the pattern. |
| `POST /start_assistant/models/preview` | start assistant, model selection | `build_selection_preview`: combines and judges the models, "nothing written". |

`POST /start_assistant/decision`, `POST /start_assistant/models` (apply) and
every create, update and delete stay blocked. The start assistant step answers
`GET /start_assistant/offer` in the browser (see below); that changes nothing on
the server either.

## Sample data the shots expect

The defaults in the `ID` block at the top of `capture.mjs` match the *Medium*
sample subscription on the becon test system (a German "Nordlicht Logistik"
data set). On another instance, pass `DG_IDS` or edit the block:

* `typeServer` — a type with several sections (type builder steps, ACL);
  `typeCompany` — a type with a custom multi data section; `typeClient` — a type
  with 10+ objects (search, filter, bulk change); `typeRouter`, `typeSwitch`.
* `server` — an object with relations, a location and several interface rows.
* `rack` — a rack with mounts, a reservation and blockers.
* `switch` — a standard device with cabled ports; `patchPanel` — a patch panel;
  `portless` — an object whose type has the Ports section (opens the Add ports
  assistant).
* `relation`, `relationTab` — a relation type and its tab label on `server`.
* ISMS: risks, controls with assignments, a risk assessment (`ismsAssessment`).

## 3.4 shots

Groups `access`, `users/edit_groups`, `user_groups/*` (3.4), `dg_assistant/new`,
`isms/catalogs`, `persons/object_34`, `types/person_field`,
`types/link_icon_fields`, `reports/create_34`. IDs are in the `ID34` block.

* Most need the *Medium* sample data: a location for the rule wizard's
  *Within a location* condition (`location`), a server (`server`) and a person
  (`person`).
* Steps marked `[ADR]` in the code need Access & Data Rules test data — user
  groups, scope roles, assignments with conditions, a stamping field rule and a
  type with Link and Icon fields. On the becon test system that is the *small*
  subscription:
  `DG_SUBSCRIPTION=small ONLY=access/overview,access/assignment,access/field_rule,access/explanation,access/history,user_groups/edit_assignments,types/person_field,types/link_icon_fields node capture.mjs`
* `access/history` shows the user names of whoever changed the rules; set
  `DG_MASK` to blur names of real people.
* `users/edit_groups` adds a second group to the user's **Groups** without
  saving and always blurs the e-mail field (a cloud user's login).
* `dg_assistant/new` (start assistant of 3.3.1): the assistant only opens on an
  empty workspace. The step answers `GET /start_assistant/offer` in the browser
  with "available" so the wizard opens on a workspace with data, walks
  Welcome → Your plan → Data model (two models, *Which models do I need?*,
  model details) → Review and closes it. **Set up now** is never clicked.
* The rule wizard is filled with the running example (role *operator*, View and
  Create on Server and Switch, within a location, all regular fields) and
  cancelled on the review step.

## Steps that skip themselves

Some shots need content the sample data may not have. The step then fails with
a message and leaves the existing image alone:

* **Start Assistant of 3.3** (`dg_assistant/wizard`) — only offered on a new,
  empty workspace; elsewhere the dialog says *You're already set up*. For the
  3.4 assistant use `dg_assistant/new`.
* **User form** (`users/create`) — read-only in the cloud, where users are
  managed in the Service Portal. Shoot it on a self-hosted instance.
* **Risk matrix / risk assessments** (`isms/configure_risk_matrix`,
  `isms/risk_assessment_open`, `isms/risk_assessment_form`) — need a fully
  configured ISMS (every matrix cell assigned to a risk class).
* **Reports, webhooks, automations, connectors, document templates** — need at
  least one entry each. On the test system, webhooks exist only in the *small*
  subscription: `DG_SUBSCRIPTION=small ONLY=webhooks/overview node capture.mjs`.

## Not automated

* `img/license_management/*`, `img/authentification/*` — self-hosted only.
* `img/service_portal/*` — a different application.
* `img/ipam/*` — annotated by hand (callouts); re-shoot manually if the IPAM UI
  changes.
* `objects/objects_bulk_changed.png` — shows the result of a saved bulk change.

## Things that will bite you

* **Tall elements** are shot by growing the viewport to the document height
  instead of scrolling; otherwise the fixed top bar covers the top of the image.
  Canvas views (CI Explorer, Cabling View) are shot full screen instead, because
  their canvas grows with the viewport.
* **The sidebar is collapsed** (`wide()`) for wide tables so the columns do not
  wrap. The state lives in the browser only.
* **Type builder drag and drop** needs `dragTo(..., { force: true })` onto the
  `.empty-section` drop zone; later fields are dropped on the lower edge of the
  last field, or they land above it.
* **Leaving an edit page** can raise *Do you want to save the changes …?*. Never
  answer it with *Save*; the next navigation discards it.
* **Personal data**: object lists show the author's display name. Check every
  image before committing; mask (`DG_MASK`) or crop anything that is not
  sample data.
* **3.3 steps on a 3.4 instance** shoot the 3.4 UI under the 3.3 file names
  (e.g. `reports/create` → `reports_create.png`, captioned "in 3.3"). Run only
  the steps you mean to refresh.
* **Tall dialogs**: 3.4 dialogs scroll inside; the steps make the window
  taller first (`tall()`), and the rule wizard is maximised for its review.
