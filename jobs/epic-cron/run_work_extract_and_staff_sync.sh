#! /bin/sh
# Staff work roles map to works created by EXTRACT_WORK, so the sync must only run after the extraction succeeds.
echo "run invoke_jobs.py EXTRACT_WORK"
python3 invoke_jobs.py EXTRACT_WORK || exit 1

echo "run invoke_jobs.py SYNC_STAFF_WORK_ROLE"
python3 invoke_jobs.py SYNC_STAFF_WORK_ROLE
