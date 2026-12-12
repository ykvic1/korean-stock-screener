#!/usr/bin/env bash
set -euo pipefail
root=$(git rev-parse --show-toplevel)
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
for kind in cash coverage source mixed; do
 d=$(mktemp -d "$temp/job.XXXXXX");cd "$d"
 git init -q -b main;git config user.email offline@example.invalid;git config user.name Test
 mkdir docs; a=docs/v3-dart-cashflow-gap-summary.json; b=docs/v3-real-source-six-area-progress.json
 for file in $a $b raw; do echo old > "$file"; done
 git add .;git commit -qm base;git branch job
 for file in $a $b raw; do echo upstream > "$file"; done
 git commit -qam upstream
 git switch -q job
 case "$kind" in
 cash) echo local > "$a";;
 coverage) echo local > "$b";;
 source) echo local > raw;;
 mixed) echo local > "$a";echo local > raw;;
 esac
 echo new > independent;git add .;git commit -qm local
 if git pull --rebase . main >/dev/null 2>&1; then exit 1;fi
 if bash "$root/scripts/recover_derived_conflict.sh" "${kind/mixed/cash}" >log 2>&1;then
   [[ "$kind" == cash || "$kind" == coverage ]]
   [[ $(cat "$a" "$b" raw independent|xargs) == "upstream upstream upstream new" ]]
   [[ $(git rev-parse HEAD^) == $(git rev-parse main) ]]
 else
   [[ "$kind" == source || "$kind" == mixed ]] || { cat log; exit 1; }
   test -n "$(git diff --name-only --diff-filter=U)"
 fi
 echo "$kind PASS"
 cd "$root"
done
