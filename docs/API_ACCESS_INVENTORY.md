# API access inventory

Made by `backend/tools_route_inventory.py` from the code. `tests/test_access_control.py` and `tests/test_access_more.py` check every route on each test run.

Routes: **202** paths, **227** path + method pairs.

| Method | Path | Who may use it |
|---|---|---|
| GET | `/api/activity` | Shop admin |
| POST | `/api/activity/delete` | Shop admin |
| POST | `/api/activity/{activity_id}/undo` | Shop admin |
| GET | `/api/app-features` | Open on purpose |
| POST | `/api/app-features/feedback` | Shop admin |
| GET | `/api/app-features/pdf` | Open on purpose |
| GET | `/api/app/Stockbook.apk` | Open on purpose |
| GET | `/api/app/StockbookMaster.apk` | Open on purpose |
| GET | `/api/app/master-version.json` | Open on purpose |
| GET | `/api/app/version.json` | Open on purpose |
| POST | `/api/auth/forgot/start` | Open on purpose |
| POST | `/api/auth/forgot/verify` | Open on purpose |
| POST | `/api/auth/login` | Open on purpose |
| POST | `/api/auth/logout` | Open on purpose |
| GET | `/api/auth/me` | Any login of the shop |
| POST | `/api/auth/password` | Any login of the shop |
| GET | `/api/auth/signup` | Open on purpose |
| POST | `/api/auth/signup/start` | Open on purpose |
| POST | `/api/auth/signup/verify` | Open on purpose |
| GET | `/api/backup/download` | Checks inside (key / link / login) |
| GET | `/api/backup/lock` | Shop admin |
| PUT | `/api/backup/lock` | Shop admin |
| POST | `/api/backup/lock/remove` | Shop admin |
| POST | `/api/backup/now` | Shop admin |
| POST | `/api/backup/restore` | Shop admin |
| GET | `/api/backup/status` | Shop admin |
| GET | `/api/barcodes/{code:path}` | Any login of the shop |
| GET | `/api/board-settings` | Shop admin |
| PUT | `/api/board-settings` | Shop admin |
| GET | `/api/board/pins` | Shop admin |
| PUT | `/api/board/pins` | Shop admin |
| GET | `/api/changes` | Any login of the shop |
| GET | `/api/changes/wait` | Any login of the shop |
| GET | `/api/companies` | Any login of the shop |
| GET | `/api/companies/all` | Shop admin |
| POST | `/api/companies/hide` | Any login of the shop |
| POST | `/api/companies/rename` | Shop admin |
| GET | `/api/daily` | Open on purpose |
| PUT | `/api/daily` | Open on purpose |
| GET | `/api/devices` | Shop admin |
| POST | `/api/devices/unblock` | Shop admin |
| POST | `/api/devices/{sid}/block` | Shop admin |
| POST | `/api/devices/{sid}/logout` | Shop admin |
| GET | `/api/features` | Any login of the shop |
| PUT | `/api/features` | Shop admin |
| GET | `/api/find` | Any login of the shop |
| GET | `/api/gbackup` | Shop admin |
| POST | `/api/gbackup/now` | Shop admin |
| PUT | `/api/gbackup/settings` | Shop admin |
| GET | `/api/gmail-account` | Shop admin |
| PUT | `/api/gmail-account` | Shop admin |
| DELETE | `/api/gmail-account/password` | Shop admin |
| POST | `/api/gmail-account/test` | Shop admin |
| GET | `/api/health` | Open on purpose |
| GET | `/api/history` | Shop admin |
| GET | `/api/install-message` | Shop admin |
| PUT | `/api/install-message` | Shop admin |
| GET | `/api/keys` | Shop admin |
| DELETE | `/api/keys/{name}` | Shop admin |
| POST | `/api/keys/{name}/new` | Shop admin |
| POST | `/api/keys/{name}/show` | Shop admin |
| DELETE | `/api/logs` | Shop admin |
| GET | `/api/logs` | Any login of the shop |
| POST | `/api/logs` | Any login of the shop |
| GET | `/api/logs/export/pdf` | Shop admin |
| GET | `/api/logs/export/text` | Shop admin |
| GET | `/api/logs/feed` | Shop admin |
| POST | `/api/logs/order-bulk` | Shop admin |
| GET | `/api/logs/same` | Any login of the shop |
| DELETE | `/api/logs/{log_id}` | Any login of the shop |
| PUT | `/api/logs/{log_id}` | Any login of the shop |
| PUT | `/api/logs/{log_id}/assign` | Shop admin |
| PUT | `/api/logs/{log_id}/order` | Shop admin |
| DELETE | `/api/logs/{log_id}/photo` | Any login of the shop |
| GET | `/api/logs/{log_id}/photo` | Any login of the shop |
| POST | `/api/logs/{log_id}/photo` | Any login of the shop |
| POST | `/api/logs/{log_id}/suppliers` | Shop admin |
| DELETE | `/api/logs/{log_id}/suppliers/{supplier_id}` | Shop admin |
| PUT | `/api/logs/{log_id}/urgent` | Any login of the shop |
| POST | `/api/master/2step/confirm` | Stockbook Master |
| POST | `/api/master/2step/off` | Stockbook Master |
| POST | `/api/master/2step/recovery-codes` | Stockbook Master |
| POST | `/api/master/2step/start` | Stockbook Master |
| GET | `/api/master/activity` | Stockbook Master |
| PUT | `/api/master/brochure/contact` | Stockbook Master |
| PUT | `/api/master/brochure/reviews` | Stockbook Master |
| POST | `/api/master/devices/logout-others` | Stockbook Master |
| POST | `/api/master/devices/{sid}/logout` | Stockbook Master |
| GET | `/api/master/feedback` | Stockbook Master |
| POST | `/api/master/feedback/read` | Stockbook Master |
| GET | `/api/master/feedback/unread` | Stockbook Master |
| DELETE | `/api/master/feedback/{fid}` | Stockbook Master |
| POST | `/api/master/forgot/start` | Open on purpose |
| POST | `/api/master/forgot/verify` | Open on purpose |
| POST | `/api/master/login` | Open on purpose |
| POST | `/api/master/login/code` | Open on purpose |
| POST | `/api/master/logout` | Stockbook Master |
| POST | `/api/master/logout-everywhere` | Stockbook Master |
| GET | `/api/master/me` | Stockbook Master |
| PUT | `/api/master/password` | Stockbook Master |
| POST | `/api/master/phone/approve/start` | Stockbook Master |
| POST | `/api/master/phone/finish` | Stockbook Master |
| POST | `/api/master/phone/login` | Open on purpose |
| POST | `/api/master/phone/login/start` | Open on purpose |
| POST | `/api/master/phone/start` | Stockbook Master |
| POST | `/api/master/phone/{pid}/remove` | Stockbook Master |
| PUT | `/api/master/release-pin` | Stockbook Master |
| GET | `/api/master/security` | Stockbook Master |
| GET | `/api/master/setup` | Open on purpose |
| POST | `/api/master/setup` | Open on purpose |
| GET | `/api/master/shops/{shop_id}/devices` | Stockbook Master |
| POST | `/api/master/shops/{shop_id}/devices/unblock` | Stockbook Master |
| POST | `/api/master/shops/{shop_id}/devices/{sid}/block` | Stockbook Master |
| POST | `/api/master/shops/{shop_id}/devices/{sid}/logout` | Stockbook Master |
| POST | `/api/master/shops/{shop_id}/users/{user_id}/logout-all` | Stockbook Master |
| POST | `/api/master/shops/{shop_id}/users/{user_id}/password` | Stockbook Master |
| GET | `/api/master/shops/{sid}/backup` | Stockbook Master |
| POST | `/api/master/shops/{sid}/delete` | Stockbook Master |
| POST | `/api/master/shops/{sid}/delete-forever` | Stockbook Master |
| POST | `/api/master/shops/{sid}/restore` | Stockbook Master |
| GET | `/api/medicines` | Shop admin |
| POST | `/api/medicines` | Shop admin |
| POST | `/api/medicines/bulk-delete` | Shop admin |
| POST | `/api/medicines/bulk-supplier` | Shop admin |
| GET | `/api/medicines/counts` | Shop admin |
| GET | `/api/medicines/deleted` | Shop admin |
| GET | `/api/medicines/duplicates` | Shop admin |
| POST | `/api/medicines/import/csv` | Shop admin |
| POST | `/api/medicines/import/file` | Shop admin |
| POST | `/api/medicines/import/paste` | Shop admin |
| POST | `/api/medicines/import/tally` | Shop admin |
| POST | `/api/medicines/import/xlsx` | Shop admin |
| POST | `/api/medicines/merge` | Shop admin |
| GET | `/api/medicines/names` | Any login of the shop |
| GET | `/api/medicines/suggest` | Any login of the shop |
| POST | `/api/medicines/undo-delete` | Shop admin |
| DELETE | `/api/medicines/{medicine_id}` | Shop admin |
| PUT | `/api/medicines/{medicine_id}` | Shop admin |
| GET | `/api/medicines/{medicine_id}/mrps` | Shop admin |
| DELETE | `/api/medicines/{medicine_id}/mrps/{mrp_id}` | Shop admin |
| GET | `/api/medicines/{medicine_id}/return-details` | Any login of the shop |
| GET | `/api/monitor` | Master (or owner's shop admin before Master) |
| PUT | `/api/monitor/auto` | Master (or owner's shop admin before Master) |
| POST | `/api/monitor/check` | Master (or owner's shop admin before Master) |
| POST | `/api/monitor/check-logins` | Master (or owner's shop admin before Master) |
| PUT | `/api/monitor/settings` | Master (or owner's shop admin before Master) |
| POST | `/api/monitor/test-email` | Master (or owner's shop admin before Master) |
| GET | `/api/owner/shops` | Master (or owner's shop admin before Master) |
| PUT | `/api/owner/shops/{sid}` | Master (or owner's shop admin before Master) |
| PUT | `/api/owner/signup` | Master (or owner's shop admin before Master) |
| GET | `/api/quantities` | Any login of the shop |
| POST | `/api/quantities/hide` | Any login of the shop |
| GET | `/api/reports` | Shop admin |
| GET | `/api/returns` | Any login of the shop |
| POST | `/api/returns` | Any login of the shop |
| POST | `/api/returns/bulk-delete` | Shop admin |
| POST | `/api/returns/export/docx` | Shop admin |
| POST | `/api/returns/export/pdf` | Shop admin |
| POST | `/api/returns/merge` | Shop admin |
| POST | `/api/returns/move` | Shop admin |
| GET | `/api/returns/pool` | Any login of the shop |
| POST | `/api/returns/pool` | Any login of the shop |
| POST | `/api/returns/pool/assign` | Shop admin |
| POST | `/api/returns/pool/delete` | Any login of the shop |
| POST | `/api/returns/pool/paste` | Any login of the shop |
| POST | `/api/returns/pool/save` | Shop admin |
| POST | `/api/returns/pool/suggested` | Shop admin |
| PUT | `/api/returns/pool/{pid}` | Any login of the shop |
| POST | `/api/returns/status` | Any login of the shop |
| GET | `/api/returns/suppliers` | Any login of the shop |
| DELETE | `/api/returns/{rid}` | Any login of the shop |
| PUT | `/api/returns/{rid}` | Any login of the shop |
| GET | `/api/shop-owner` | Shop admin |
| POST | `/api/shop-owner` | Shop admin |
| POST | `/api/shop-owner/verify` | Shop admin |
| GET | `/api/suppliers` | Shop admin |
| POST | `/api/suppliers` | Shop admin |
| DELETE | `/api/suppliers/{supplier_id}` | Shop admin |
| PUT | `/api/suppliers/{supplier_id}` | Shop admin |
| POST | `/api/suppliers/{supplier_id}/merge` | Shop admin |
| POST | `/api/system/access-key` | Master (or owner's shop admin before Master) |
| PUT | `/api/system/auto-update` | Master (or owner's shop admin before Master) |
| POST | `/api/system/cleanup` | Master (or owner's shop admin before Master) |
| POST | `/api/system/new-version` | Open on purpose |
| POST | `/api/system/phone-app/refresh` | Master (or owner's shop admin before Master) |
| GET | `/api/system/photos` | Shop admin |
| POST | `/api/system/photos/delete` | Shop admin |
| GET | `/api/system/photos/{name}` | Shop admin |
| GET | `/api/system/storage` | Master (or owner's shop admin before Master) |
| POST | `/api/system/update` | Checks inside (key / link / login) |
| GET | `/api/system/version` | Checks inside (key / link / login) |
| POST | `/api/tally/agent` | Tally key |
| GET | `/api/tally/agent-script` | Tally key |
| PUT | `/api/tally/auto` | Shop admin |
| POST | `/api/tally/bill-list` | Tally key |
| POST | `/api/tally/cancel-connect` | Shop admin |
| GET | `/api/tally/companies` | Shop admin |
| PUT | `/api/tally/companies` | Shop admin |
| POST | `/api/tally/connect` | Shop admin |
| DELETE | `/api/tally/connector` | Shop admin |
| GET | `/api/tally/connector-script` | Tally key |
| GET | `/api/tally/health` | Shop admin |
| GET | `/api/tally/new-suppliers` | Shop admin |
| POST | `/api/tally/new-suppliers` | Shop admin |
| POST | `/api/tally/pair` | Tally key |
| POST | `/api/tally/push` | Tally key |
| GET | `/api/tally/push-state` | Tally key |
| POST | `/api/tally/request-sync` | Shop admin |
| GET | `/api/tally/settings` | Shop admin |
| PUT | `/api/tally/settings` | Shop admin |
| POST | `/api/tally/setup-file` | Shop admin |
| POST | `/api/tally/stop-sync` | Shop admin |
| POST | `/api/tally/sync` | Shop admin |
| GET | `/api/trash` | Shop admin |
| POST | `/api/trash/delete` | Shop admin |
| POST | `/api/trash/{log_id}/restore` | Shop admin |
| POST | `/api/undo/quick/{token}` | Any login of the shop |
| POST | `/api/undo/{token}` | Shop admin |
| GET | `/api/users` | Shop admin |
| POST | `/api/users` | Shop admin |
| DELETE | `/api/users/{user_id}` | Shop admin |
| POST | `/api/users/{user_id}/block` | Shop admin |
| GET | `/api/users/{user_id}/history` | Shop admin |
| POST | `/api/users/{user_id}/logout-all` | Shop admin |
| PUT | `/api/users/{user_id}/password` | Shop admin |
| POST | `/api/users/{user_id}/reset-password` | Shop admin |
| POST | `/api/users/{user_id}/unblock` | Shop admin |
