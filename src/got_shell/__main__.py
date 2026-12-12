# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Top Tier Content
#
# This file is part of got. See the LICENSE file for the full license text.

"""Allows running got as ``python -m got_shell``."""

import sys

from got_shell.cli import main

sys.exit(main())
