
# DataGerry - OpenSource Enterprise CMDB
# Copyright (C) 2026 becon GmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
"""
Load tests of the access checks - opt-in, never part of the normal suite or its CI job

Every test below this folder is marked ``load`` and skipped unless pytest runs with ``--run-load``
(``tests.load.load_options``). A run generates one scratch database ``<test database>-load`` carrying the production
indexes, sized by ``--load-tier`` (``smoke`` / ``standard`` / ``large``), measures the access-checked routes against it
and writes a report of timings, counts and query plan summaries to ``target/load/``. The database is dropped at the end
"""
