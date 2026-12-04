# CMMint drone install, uninstall and rollback

Owner: uCore Engineering. One place for the whole lifetime of the always-on drone,
because the uninstall is part of the install: a drone you cannot cleanly remove is
not a drone you can safely leave running in a cupboard.

The drone runs the same uCore build as the Snackbar Mac. What differs is the host
role, the transport, and the fact that nobody is sitting in front of it.

## 1. Media from the Depot

Four artifacts, all registered in `~/Code/Depot/depot_manifest.json`. The hashes
below are the manifest's; `scripts/depot_drill.py` restoring them offline is the
qualification, not this list.

| Artifact id | Version | SHA-256 | What it is |
| --- | --- | --- | --- |
| `mint-cinnamon-iso` | 22.3 | `a081ab202cfda17f6924128dbd2de8b63518ac0531bcfe3f1a1b88097c459bd4` | Primary desktop image for a machine that also acts as a workstation |
| `mint-xfce-iso` | 22.3 | `45a835b5dddaf40e84d776549e0b19b3fbd49673b6cc6434ebddbfcd217df776` | Lightweight image for a headless box |
| `ventoy-1.1.18-linux` | 1.1.18 | `d86ff9de63d94c8b8f1f6b14d23c55af4b88e8207bf2893890892a6a97b1ad54` | USB boot medium writer |
| `sonic-ventoy-skin-1.1.18` | 1.1.18 | `51c8a7974614e40b53741e32cf77373f6bd591fe5a5e65c93a472529f21124c3` | The Sonic skin on that medium |

Procedure:

1. Restore the two ISOs and the Ventoy archive from the Depot
   (`python3 -m sonic.cli depot restore <id> --depot ~/Code/Depot`) and verify each
   against the SHA-256 above.
2. Write the chosen ISO to the stick with the pinned Ventoy release, then apply the
   pinned skin. The skin is cosmetic; the ISOs and Ventoy are not.
3. Install, then join the private overlay the transport names (section 2) before
   starting uCore. A drone that boots onto an unknown network has no transport and
   therefore no peers, which is what the default is designed to make obvious.

## 2. Drone runtime

Set these in the drone's environment (systemd `Environment=`, or
`$UDOS_HOME/config/hive.env` for the shell path):

```bash
UCORE_HOST_ROLE=drone          # no user session, so user-session jobs are ineligible
UCORE_HOST=100.64.1.9          # the tailnet address, not a public one
UCORE_FEDERATION_TRANSPORT=tailnet
UCORE_CRONOVA_URL=http://127.0.0.1:8090   # Cronova stays host-local
```

Three things to understand rather than copy:

* **`UCORE_HOST_ROLE=drone` is ownership, not a label.** `installation.host_id()`
  becomes `<install-id>#drone`, so the ledger cannot confuse it with the laptop even
  when the profile was cloned and the install id is identical. Jobs scoped
  `user-session` (clipboard capture) are `ineligible-here` on the drone and stay the
  laptop's responsibility.
* **`UCORE_FEDERATION_TRANSPORT=tailnet` is what permits a non-loopback bind.**
  Without it, `enforce_loopback` refuses to serve beyond 127.0.0.1 even with
  `UCORE_ALLOW_REMOTE=1`. Set `UCORE_ALLOW_REMOTE=1` as well, deliberately, and only
  on this host.
* **`UCORE_CRONOVA_URL` stays loopback.** Cronova is a host-local supervisor; Snackbar
  reads the drone's *ops projection*, never its scheduler console. Do not point this
  at the tailnet address.

`UCORE_FEDERATION_TRANSPORT` accepts `loopback` (the default), `tailnet`,
`wireguard` or `cronova-auth`; anything else is refused rather than treated as
loopback. 
`UCORE_HOST` must be inside a private overlay: 100.64/10 for a tailnet, 10/8 or
fd00::/8 for WireGuard, 192.168/16 for a LAN. A public address is refused by
`cronova_probe.validate_base_url` whatever transport is declared.

## 3. systemd units

The units are owned by the platform maintainer, not by uCore, exactly as the launchd
agents are on the Mac. Three services, mirroring the launchd trio: the server, the
Cronova scheduler and the Cronova executor.

```ini
# /etc/systemd/system/udos-ucore.service
[Unit]
Description=uCore console (uDOS drone)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=<operator>
Environment=UCORE_HOST_ROLE=drone
Environment=UCORE_HOST=100.64.1.9
Environment=UCORE_FEDERATION_TRANSPORT=tailnet
Environment=UCORE_ALLOW_REMOTE=1
WorkingDirectory=/home/<operator>/Code/uCore
ExecStart=/home/<operator>/Code/uCore/.venv/bin/python -m app --host 100.64.1.9 --port 8484
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

`udos-cronova-executor.service` and `udos-cronova.service` are the same shape with
`ExecStart` pointing at the pinned Cronova binary and the DAG directory,
`Restart=always`, `WantedBy=multi-user.target`. Logs go under `$UDOS_HOME/logs` in
every case, so the three services are read the same way.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now udos-ucore.service udos-cronova-executor.service udos-cronova.service
systemctl status udos-ucore.service udos-cronova.service --no-pager
curl -s http://100.64.1.9:8484/api/health
curl -s http://100.64.1.9:8484/api/system/ops | head -40
```

`/api/system/ops` must report `federation.transport: "tailnet"`, `loopback_only:
false` and `installation.role: "drone"`. If it says `loopback`, the environment did
not reach the process and the bind was refused rather than silently widened.

## 4. Mac

Unchanged: `scripts/install_launchd_cronova.sh install | status | uninstall`. The Mac
stays `UCORE_HOST_ROLE=laptop` with the default `loopback` transport; it reaches the
drone through `/api/system/hosts` only once `UCORE_FEDERATION_TRANSPORT` names a
transport and `$UDOS_HOME/config/hosts.json` declares the peer
(`config/hosts.example.json` is the template).

## 5. Uninstall

Order matters: stop admitting work before stopping the service.

```bash
# 1. Stop new work. A disabled supervisor cannot claim the day key.
sudo systemctl disable --now udos-cronova.service udos-cronova-executor.service
# 2. Stop the console last, so the ops view answers while the rest goes down.
sudo systemctl disable --now udos-ucore.service
# 3. Remove the units, keep the state.
sudo rm /etc/systemd/system/udos-ucore.service \
        /etc/systemd/system/udos-cronova.service \
        /etc/systemd/system/udos-cronova-executor.service
sudo systemctl daemon-reload
```

`$UDOS_HOME` is **kept**: identity, receipts, the ownership ledger and the shadow
window live there, and deleting them would make the drone's nights unaccountable
after the fact. Record the journal receipt before the machine is wiped:

```bash
journalctl -u udos-ucore -u udos-cronova --since "-7 days" --no-pager > \
  "$UDOS_HOME/runtime/drone-uninstall-$(date +%F).log"
```

Then, on the laptop, release the claims the drone still holds if it will not return:

```python
from app.services.host_ledger import HostLedger
HostLedger().release("backup", "2026-12-01", host="<install-id>#drone")
```

Until then the laptop reports those job-days as `ineligible-here — owned by
<install-id>#drone`, which is the honest answer: somebody owned them.

## 6. Rollback

Rollback means "the drone stops owning the clock and the Mac owns it again", not
"uninstall everything".

1. Disable Cronova on the drone (`systemctl disable --now udos-cronova.service`), so
   no new run is admitted.
2. Re-enable the in-process scheduler on the Mac — it is the same
   `MaintenanceScheduler` that was always there; nothing was removed to make room.
3. Restore the previous Cronova pin from the Depot
   (`python3 -m sonic.cli depot restore <previous-artifact-id> --depot ~/Code/Depot`)
   and re-run `scripts/cronova_qualify.py` against it.
4. Release the drone's day-key claims, or leave them: a laptop that cannot claim a
   day it did not run is the correct outcome, and the projection says so.
5. Take a Sonic retention receipt for any artifact the rollback removed. Retention
   without a receipt is indistinguishable from loss.

The rollback is reversible in the same session: re-enable
`udos-cronova.service`, and the drone re-claims the *next* day rather than replaying
the day it lost. That is what the ledger is for.

