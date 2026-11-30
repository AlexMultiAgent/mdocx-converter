import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, 'scripts')

# Appended, not prepended: a module in `scripts/` must never shadow a
# standard-library or third-party module for the whole test session.
if SCRIPTS_DIR not in sys.path:
    sys.path.append(SCRIPTS_DIR)
