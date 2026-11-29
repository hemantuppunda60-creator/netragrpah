# Rotating Secrets

## When to rotate

- After a suspected compromise.
- Periodically (every 90 days recommended for `SECRET_KEY`).
- After a team member leaves.

## Steps

1. Generate a new `SECRET_KEY`:
   ```bash
   python -c "import secrets; print(secrets.token_hex(48))"
   ```

2. Update `.env` with the new value.

3. Restart the backend (all existing sessions will be invalidated — users must log in again):
   ```bash
   docker compose restart backend worker scheduler change_processor
   ```

4. Rotate database passwords by updating environment variables and recreating the containers.

5. Rotate MinIO credentials in the MinIO console (`http://localhost:9001`), then update `.env` and restart.

6. Record the rotation date in `docs/DECISIONS.md`.
