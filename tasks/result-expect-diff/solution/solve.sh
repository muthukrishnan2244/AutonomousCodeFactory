#!/bin/bash
# Reference solution: copy the patched files over the checkout.
# solution.patch beside this script shows the same change as a diff.
set -euo pipefail
cp -r /solution/files/. /app/
echo "applied reference solution"
