#!/usr/bin/env -S zsh -f
# Carry this fork's commits onto the harness version that a browser-use release pins.
# Usage: port-patches.zsh BROWSER_USE_TAG

set -eu
setopt PIPE_FAIL

tag=${1:?usage: port-patches.zsh BROWSER_USE_TAG}
repo=${0:A:h:h}
cd $repo

[[ -z "$(git status --porcelain)" ]] || { print -u2 "error: uncommitted changes in $repo"; exit 1 }

current=$(git branch --show-current)
[[ $current == helium/* ]] || { print -u2 "error: run this from a helium/<tag> branch, not '$current'"; exit 1 }
old_base=${current#helium/}

pin=$(gh api "repos/browser-use/browser-use/contents/pyproject.toml?ref=$tag" -H 'Accept: application/vnd.github.raw' \
  | yq -p toml -o yaml '.project.dependencies[] | select(test("^browser-harness==")) | sub("^browser-harness==", "")')
[[ -n $pin ]] || { print -u2 "error: browser-use $tag does not pin browser-harness"; exit 1 }
new_base=v$pin
branch=helium/$new_base

if [[ $new_base == $old_base ]]; then
  print "browser-use $tag pins $new_base, which $current already carries; nothing to port"
  exit 0
fi

gh repo sync rrrix/browser-harness
git fetch --quiet upstream --tags
git rev-parse --verify --quiet "$new_base^{commit}" > /dev/null || { print -u2 "error: upstream has no tag $new_base"; exit 1 }

git switch --create $branch $new_base
git cherry-pick "$old_base..$current" || {
  print -u2 "error: conflict on $branch; resolve it and run 'git cherry-pick --continue', or 'git cherry-pick --abort'"
  print -u2 "If upstream now includes a patch, skip that commit with 'git cherry-pick --skip'"
  exit 1
}

task test
print "Ported to $branch. Next: git push -u origin $branch, then task install TAG=$tag"
