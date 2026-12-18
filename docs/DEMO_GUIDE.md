# BitTorrent Lite demo guide

Run these checks from the project root with the Python environment installed from `requirements.txt`. The current branch supports parallel transfers, failover and sharing verified chunks. The automatic Windows demo needs PostgreSQL 18 under Program Files. For a separate configured PostgreSQL instance, use the manual Tracker and peer commands below.

## Start Tracker

1. Start PostgreSQL and configure `.env` from `.env.example` with the local database connection, Tracker host/port, 5-second heartbeat period, and 20-second TTL.
2. From the repository root, initialize or upgrade the Tracker schema:

   ```powershell
   .\.venv\Scripts\python.exe -m tracker.server --init-db-only
   ```

   `Directory.initialize()` applies the idempotent SQL in `database/schema.sql`; do not run schema DDL from a peer process. The `.env` application role needs normal table access to `p2p_tracker`.

3. In a separate terminal, start the Tracker:

   ```powershell
   .\.venv\Scripts\python.exe -m tracker.server
   ```

## Run the Student 1 verification suite

Use a disposable PostgreSQL database and a role with `CREATEDB`. Each database test uses its own schema. Each multiprocess test creates and drops a uniquely named database. Adjust the sample DSN for your test environment.

```powershell
$env:TRACKER_TEST_DSN = 'host=127.0.0.1 port=5432 dbname=tracker_test user=tracker_test'
$env:TRACKER_UPLOADER_SOURCE = (Resolve-Path '.\peer\uploader.py').Path
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To run the Tracker restart and Uploader recovery scenarios only, use the following commands.

```powershell
$env:TRACKER_TEST_DSN = 'host=127.0.0.1 port=5432 dbname=tracker_test user=tracker_test'
$env:TRACKER_UPLOADER_SOURCE = (Resolve-Path '.\peer\uploader.py').Path
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_tracker_e2e.py -v
```

To run only the real-Uploader expiry/re-registration scenario:

```powershell
$env:TRACKER_TEST_DSN = 'host=127.0.0.1 port=5432 dbname=tracker_test user=tracker_test'
$env:TRACKER_UPLOADER_SOURCE = (Resolve-Path '.\peer\uploader.py').Path
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_tracker_e2e.py -k recovers_after_expired_peer -v
```

To run only T01's truncated-frame checks (no PostgreSQL DSN is required):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_tracker_tcp.py -k t01 -v
```

Expected: incomplete prefix/payload, malformed JSON, a missing request ID, and client disconnect are logged as `INVALID_REQUEST`. If the socket can still send, the Tracker replies once with `request_id: null`, `ok: false`, `error_code: "INVALID_REQUEST"`, and a short message, then closes the connection. A later valid client request still succeeds.

The two cases in `test_tracker_e2e.py` cover restart and recovery. The restart case uses a controlled chunk probe, runs the real Downloader for a short final chunk, then verifies a full download using two Seeders. The recovery case checks registration, `PEER_NOT_FOUND`, re-registration, ownership and graceful shutdown.

The recovery test uses a 2-second heartbeat, 8-second peer TTL, and 60-second cleanup interval only inside its isolated E2E process environment. It first waits for `last_seen` to advance from a real Uploader heartbeat and expires the peer immediately afterward. This makes the `PEER_NOT_FOUND` assertion deterministic while preventing background TTL cleanup from racing the Uploader's recovery. The test drops only its uniquely named database after child processes stop.

To run only the shared heartbeat client checks:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_heartbeat_client.py -v
```

To run the PostgreSQL-backed peer heartbeat/TTL lifecycle test:

```powershell
$env:TRACKER_TEST_DSN = 'host=127.0.0.1 port=5432 dbname=tracker_test user=tracker_test'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_tracker_postgres.py -k peer_heartbeat_sender -v
```

The heartbeat lifecycle test starts a real Tracker TCP listener, registers a peer and file, keeps the peer alive past a short test TTL, stops the heartbeat sender, then confirms expiry removes the peer and ownership rows without deleting file/chunk metadata.

## Chapter 2 exercise 18

Set the disposable `TRACKER_TEST_DSN` described above. Run this command from the repository root.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_tracker_postgres.py -k one_seed_to_many -v
```

The test starts a TCP Tracker and real peer objects in one Python process, with a separate PostgreSQL server on loopback. One original Seeder publishes a 524301-byte file. Three clients resolve the torrent against the live directory and start downloading together. Each result must match the source byte for byte.

After the Seeder unregisters, a fourth client checks that all three earlier clients advertise chunks 0 and 4 and downloads the entire file from the remaining peers. This exercises the one-to-many distribution goal. The test makes no throughput claim and does not require a Web tracker. For separate OS processes, run the E2E cases above.

## Verify metadata and full-file transfer

Start the Tracker as above. Choose a new, nonempty sample with several 128 KiB pieces. The example creates a unique file in the ignored data directory and exports a matching torrent.

```powershell
New-Item -ItemType Directory -Force data | Out-Null
$sample = Join-Path 'data' ([guid]::NewGuid().ToString() + '.bin')
$bytes = [byte[]]::new(524301)
[System.Random]::new().NextBytes($bytes)
[System.IO.File]::WriteAllBytes((Join-Path (Get-Location).Path $sample), $bytes)
.\.venv\Scripts\python.exe -m common.metadata $sample --output "$sample.torrent"
.\.venv\Scripts\python.exe -m peer.uploader $sample --peer-id seed-a --port 7001 --chunk-size 131072
```

For a second source, run the Uploader command in another terminal with the same sample path, `--peer-id seed-b` and `--port 7002`. The standalone Uploader defaults to 1 MiB, so keep the explicit 131072 when sharing with Workspace. The CLI torrent exporter defaults to 131072. A custom registration requires the same explicit piece size at export. The Tracker address is configured separately.

Connect a Workspace peer to this Tracker and import the generated torrent. Alternatively, for a full download via the CLI, use the file ID printed by the Seeder.

```powershell
$fileId = Read-Host 'Seeder file_id'
.\.venv\Scripts\python.exe -m peer.downloader $fileId --workers 2 --output-dir downloads
Get-ChildItem "downloads/$fileId/completed" -File | Get-FileHash -Algorithm SHA256
```

Compare the output SHA-256 with `$fileId`. The complete file should contain five pieces with a 13-byte tail. Check the log for both sources. To fetch just the first chunk, add `--chunk-index 0`.

Normal Seeder shutdown unregisters the peer, immediately removing its ownership rows. A hard process loss cannot unregister, so `get_peers`/`list_files` stop exposing the peer at TTL expiry, and the background cleaner later cascades deletion to `peer_chunks`. File and chunk records remain. The PostgreSQL lifecycle tests cover this path with a shortened TTL; avoid forcibly stopping a shared demo Seeder unless the group is deliberately demonstrating crash cleanup.

## Re-registration behavior

If a heartbeat returns `PEER_NOT_FOUND`, the peer owner must repeat `register_peer`, `register_file` for each shared file, and `announce_chunks` for all locally owned indexes. Do not assume the Tracker restored ownership: rejoining an expired peer intentionally clears its old `peer_chunks`. Student 2's current `SeederRegistration` performs the sequence after an RPC error on its next heartbeat cycle. For other peer roles, `PeerHeartbeat.on_error` receives a typed error on its worker thread; enqueue a recovery job in the peer's lifecycle manager, and keep long RPC sequences off that callback thread.

## What the automated E2E actually proves

With both environment variables set, full discovery also runs `test_week3_e2e.py`. It interrupts a Seeder during the payload, verifies fallback, waits for expiry and downloads the complete file from the former Leecher. Run that case separately with the command below.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_week3_e2e.py -v
```

The metadata regressions check CLI export, short final pieces, custom sizes, JSON compatibility, 5500 chunks over TCP and rejection before an unservable registration reaches PostgreSQL. See [PROTOCOL.md](PROTOCOL.md) for compact responses and the 1 MiB limit.

T01 is aligned with the test plan and the null `request_id` rule in the group protocol: the Tracker logs `INVALID_REQUEST`, attempts one error response when possible, and closes the connection. See [PROTOCOL.md](PROTOCOL.md) for the precise behavior and handled send-failure case.

## Verification and demo scope

See [the Tracker handover](TRACKER_WEEK3_4.md) for the current run and the November baseline. Local tests exercise real processes on loopback. For acceptance across machines, follow [LAN_DEMO.md](../LAN_DEMO.md) and record separate results for each network.
