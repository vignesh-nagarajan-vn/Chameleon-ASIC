#!/bin/bash
# The model as a board that writes its recording late: three seconds after everybody thinks that it is over. The real
# one needs half a second. For SIM of ../pi/all.sh; BOARD is the model of ../build.sh sim.
[ $# = 2 ] && [ "$1" != check ] || exec "$BOARD" "$@"
late=$(mktemp -d)
"$BOARD" "$late/lines.txt" "$2"
sleep 3
cp "$late"/* "$(dirname "$1")/" && rm -r "$late"
