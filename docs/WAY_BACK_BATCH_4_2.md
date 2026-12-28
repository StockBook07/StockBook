# Way back from Batch 4.2 (prepared, not merged)

This branch takes back the server part of Batch 4.2 and keeps the phone part (`frontend/`, `backend/static/`), so
entries waiting on phones, with their photos, go on being sent. The database keeps its new columns: the earlier server
ignores them.

Use only if Batch 4.2 causes trouble after it is live, and only with the owner's two approvals: merge into `main`,
then the exact new commit in the owner's admin app. If `main` has moved, take it in first and run all tests again.
To go forward again, revert this commit: the database steps already done are not repeated.
