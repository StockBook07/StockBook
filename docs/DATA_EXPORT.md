# Data export (version 1.0)

Settings > Data & backup > **Export your data** gives the owner (admin login) a `.zip` in open formats:
- one `.csv` for every kind of record (UTF-8, comma, first line = column names);
- `manifest.json`: schema version, when and by which build it was made, every column with its kind and meaning, which column
  points to which file, number of records, identifiers, currency (INR), day and time formats, SHA-256 of each file;
- `manifest.sha256` and `README.txt`.

Check a finished export without Stockbook: `python tools/check_export.py stockbook-data-....zip` (checksums, counts, columns,
identifiers, relationships). A checksum shows damage or a careless change; it is not a signature.

## Rules
- **Identifiers** (`identified_by`) never change; together with the shop's number they are unique. A row may point to a
  record that was deleted later: `rows_whose_record_was_deleted` says how many.
- **One moment**: all files are read in one go; nothing saved meanwhile is half in.
- **Formulas**: text that Excel could run gets one `'` in front; take one leading `'` away to get the original.
- **Customers' phone numbers and patients' addresses** are left out unless the owner ticks them, reads the warning and types
  their own password. Without it, mobile numbers inside customers' names and notes are replaced by `[phone hidden]`.
  Names of customers and patients are always in it. A number written in an unusual way in a note can be missed.
- **Activity** notes every export, with or without phone numbers; that note can't be deleted for as long as security records are kept.
- **Never in it**: passwords, usernames, keys, login and link tokens, settings. Photos, the activity history and deleted
  records are in the full backup only. `LEFT_OUT` in `backend/export_data.py` names everything and why; a test fails when a
  new table or column is in neither list.
- **Version**: 1.x when something is added, 2.0 when something is removed or changes its meaning.

It is for reading and moving data elsewhere. Restoring Stockbook is done with the full backup.
