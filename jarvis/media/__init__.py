"""Changing videos, sound and pictures on this PC. The original always stays as it is."""

import re

# What stands behind the name of the original in the name of the new file
EDITED = re.compile(r" \(edited(?: \d+)?\)$")
