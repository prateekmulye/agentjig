# M365 integration patterns: detail

## Adapter interfaces (Python shown; mirror in Java/TS)

```python
from typing import Protocol, Iterable

class RecordStore(Protocol):
    def upsert(self, entity: str, external_id: str, fields: dict) -> None: ...
    def changed_since(self, entity: str, cursor: str | None) -> tuple[Iterable[dict], str]: ...

class FileStore(Protocol):
    def put(self, folder: str, name: str, data: bytes, metadata: dict) -> None: ...
    def list_new(self, folder: str, cursor: str | None) -> tuple[list[str], str]: ...
```

Implementations, in the order you'll likely get them:
1. `SyncFolderRecordStore` / `SyncFolderFileStore`: P2 bridge (envelope JSON files).
2. `GraphRecordStore` / `GraphFileStore`: P4, once an app registration exists. Use `msal` + `httpx`; Graph `/sites/{id}/lists/{id}/items` and `/drives/{id}/root:/path:/content`. Use a delta query for `changed_since`.
3. `PostgresRecordStore`: local Docker DB used as a working store/cache. SharePoint stays the system of record unless an ADR says otherwise.

Contract tests: one test suite, run against every implementation (the sync-folder store
against a temp dir). That is how you know a swap is safe.

## Flow recipe: Outbox → List (P2 inbound to SharePoint)

1. Trigger: SharePoint "When a file is created (properties only)", library `Outbox`, folder `/`.
2. Condition: file name does not end with `.tmp`.
3. Get file content → `json()` → Parse JSON (schema of the envelope).
4. Condition: `schema` equals the expected version, else move to `/Failed`.
5. "Get items" with filter `ExternalId eq '<id>'` (indexed column), top 1.
6. If empty: Create item. Else: Update item (by returned ID).
7. Move file to `/Processed/<yyyy-MM>/`.
8. Scope with "Configure run after: has failed" → write `<id>.error.json` to `/Failed`.

Turn on **concurrency control = 1** for the trigger if order matters, and set retry
policies explicitly.

## Flow recipe: List → Inbox (changes back to the local worker)

Trigger "When an item is created or modified" → Compose envelope → Create file
`Inbox/<Modified ticks, zero-padded to 19 digits>-<ExternalId>.json`. **Time comes first**, so
name order is change order and a later edit to an old record still sorts after the cursor.
The worker processes in name order, upserts by `ExternalId` (idempotent), and stores the last
processed name as its cursor. As a second safety net, it also keeps a set of processed names
for the last 7 days, so a file that arrives late through sync (with a name below the cursor) is
still picked up.

## Conflicts and sync health

- OneDrive may create `name-<COMPUTERNAME>.json` on conflict. The worker treats any Inbox file not matching `^\d{19}-([0-9A-HJKMNP-TV-Z]{26}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.json$` (ticks + ULID or UUID) as an anomaly and alerts.
- Health check: the worker writes `heartbeat.json` every 5 min to a **separate `Health` library**, not the Outbox, so the Outbox flow never sees it. A scheduled flow alerts the Teams channel if it's older than 20 min.

## Backing up the local Postgres to SharePoint

```powershell
# Write the dump INSIDE the container, then copy it out. Don't pipe binary output through
# PowerShell redirection: Windows PowerShell 5.1 (the usual Task Scheduler host) re-encodes it.
$name = "app-$(Get-Date -f yyyyMMdd-HHmm).dump"
docker exec db pg_dump -U app -Fc -f "/tmp/$name" app
docker cp "db:/tmp/$name" "$env:TEMP\$name"
docker exec db rm "/tmp/$name"
Move-Item "$env:TEMP\$name" "<synced Backups library folder>\"
```

Schedule it with Windows Task Scheduler. **Test a restore monthly**; an untested backup is not a
backup. Mind library storage quotas and the retention label.
