# media_admin_620_cred (offline slice)

Focused offline slice for ha-mcp issue #620: credential lifecycle boundary
(rotation/revocation/health-check/rollback) contract + pure stdlib state machine.

Scope:
- no live services, no real credentials, no network, no deployment
- no #619 read-only adapter or #618 transport/identity wiring
- pure contract/state machine only; real service hooks are injected later

Run tests:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s experiments/media_admin_620_cred -p 'test_*.py' -v
```
