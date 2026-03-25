#!/bin/bash
set -e
cd "$(dirname "$(readlink -f "$0")")"
umask 077
echo 11222333
source /home/agi/app/env.sh /home/agi/app >/dev/null
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
exec /usr/bin/python3 -B -u robot_client.py "$@"
