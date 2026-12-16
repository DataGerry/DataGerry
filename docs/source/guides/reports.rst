.. _reports-anchor:

#######
Reports
#######

.. contents::
   :local:

A report is a saved query over the objects of one type: which fields to show and which
objects to include. You run it on demand and download the result as CSV. Reports are
under **Toolbox → Reporting**.

Access is controlled by the report rights *(3.3)*: ``base.framework.report.view`` shows the
menu entry and the list; ``add``, ``edit`` and ``delete`` gate the matching actions. See
:doc:`../reference/rights`.

The report list
===============

**Reports Overview** lists all reports with ID, name and category. Per report you can
**Run Report** (play icon), **Edit Report** or **Delete Report**. A report whose fields
are missing (for example after they were removed from the type) can't be run until you
edit it.

Above the table:

* **Edit Report Categories** — create, edit and delete report categories. Every report
  belongs to one category.
* **Add** — create a report.

.. figure:: ../img/reports/reports_overview.png
   :width: 600

   The report list.

.. figure:: ../img/reports/reports_categories_overview.png
   :width: 600

   Report categories.

Create a report
===============

Click **Add**. The form has four numbered parts:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Part / field
     - Meaning
   * - **Basics** → **Report Name**
     - A descriptive name, at least three characters.
   * - **Basics** → **Category**
     - The report category.
   * - **Data source** → **Type**
     - The :doc:`type <model-types>` the report is based on, for example *Server*.
   * - **Data source** → **Fields with several values**
     - How the values of multi data sections (such as IP addresses) are output: **One row per
       value** or **One column per value**.
   * - **Fields**
     - The fields of that type that appear as columns in the results and the CSV.
   * - **Filters**
     - Optional rules that limit the objects. Combine rules with AND / OR and nest them in rule
       sets. Leave empty to include every object of the type.

**What this report shows** describes the report in one sentence (**Copy** puts it on the
clipboard), and **Summary** lists your choices. Click **Save**. The report appears in the list.

.. figure:: ../img/reports/reports_create_34.png
   :width: 800

   The report form in 3.4.

.. admonition:: Cloud and self-hosted
   :class: edition

   This is the report form of 3.4 |since-340|. Self-hosted installations still run 3.3 until the
   self-hosted 3.4 release; there the form is one list of fields: **Report Name**, **Category**,
   **Type**, **Fields**, **MultiValue** (**inside the rows** or **inside the columns**) and
   **Fields Filter** (conditions combined with nested AND / OR groups). The figure below shows the
   3.3 form.

.. figure:: ../img/reports/reports_create.png
   :width: 600

   Creating a report in 3.3.

Run and export a report
=======================

Click the play icon of a report. **Report Results** shows the matching objects with the
selected fields. **Export as CSV** downloads the result.

Reports can also be embedded into PDF documents — see :doc:`generate-documents`.
