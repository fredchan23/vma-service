#!/bin/sh
# See tests/Dockerfile.runner: adds --no-deps after `compose ... up`.
if [ "$1" != "compose" ]; then exec /usr/local/bin/docker-real "$@"; fi
shift
set -- compose "$@"
out=compose
shift
for arg in "$@"; do
  out="$out
$arg"
  [ "$arg" = "up" ] && out="$out
--no-deps"
done
IFS='
'
# shellcheck disable=SC2086
set -- $out
exec /usr/local/bin/docker-real "$@"
