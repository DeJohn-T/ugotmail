#!/bin/sh
# Puts the page online at https://ugotmail.vercel.app
# (Vercel project "ugotmail" on the personal team "dejohn-t's projects").
#
# Only the two files a visitor needs go up: site/index.html and site/sample.json.
# They are copied to a fresh folder first, so no Vercel files end up in this repo.
# Needs the Vercel command line to be logged in once on this Mac (npx vercel login).
set -e

here="$(cd "$(dirname "$0")/.." && pwd)"
dir="$(mktemp -d)/ugotmail"
mkdir -p "$dir"
cp "$here/site/index.html" "$here/site/sample.json" "$dir/"
cd "$dir"

npx -y vercel@latest link --yes --project ugotmail --scope dejohn-ts-projects
npx -y vercel@latest deploy --prod --yes --scope dejohn-ts-projects
