#!/bin/bash
# Starts a test copy on FOLDER with the memory and processor share given, on this computer only.
#   serve.sh FOLDER PORT MEMORY_MB PROCESSOR_PERCENT     (100 = one whole core; needs root and cgroup v1)
set -e
here="$(cd "$(dirname "$0")/../../backend" && pwd)"; name="sbload$2"
for part in memory cpu; do mkdir -p "/sys/fs/cgroup/$part/$name"; done
echo $(( $3 * 1024 * 1024 )) > "/sys/fs/cgroup/memory/$name/memory.limit_in_bytes"
echo 100000 > "/sys/fs/cgroup/cpu/$name/cpu.cfs_period_us"; echo $(( $4 * 1000 )) > "/sys/fs/cgroup/cpu/$name/cpu.cfs_quota_us"
for part in memory cpu; do echo $$ > "/sys/fs/cgroup/$part/$name/cgroup.procs"; done
PIN="${PIN-taskset -c 0,1}"  # two processors, as the live server has; on more of them Python is slower, not faster
ulimit -Sn "${FILES:-1024}"   # as a service gets from systemd
cd "$here"
STOCKBOOK_DATA_DIR="$1" STOCKBOOK_ISOLATED=1 ADMIN_PASSWORD=load-Test-1 exec ${PIN} "${PYTHON:-python3}" -m uvicorn server:app --host 127.0.0.1 --port "$2" --no-access-log
