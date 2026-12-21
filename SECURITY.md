# Security and private installations

Report a problem privately to the maintainer through the repository's private vulnerability reporting channel when enabled. If it is unavailable, request a private contact without disclosing the issue. Include the affected version, synthetic steps and redacted logs. Omit access and refresh tokens, cookies, media URLs, credentials, private titles and user data.

## Protect the deployment

- Keep the signing key, database, storage, TMDB, model and webhook credentials in the deployment's secret store. Use TLS. Set explicit allowed hosts, CSRF and CORS origins. Disable debug mode and the development SSH relay outside loopback development.
- Treat the operator account as privileged. The hidden-library switch is a visibility filter. Anyone with a public object URL may still access that object outside the app. Use private storage and an authenticated delivery layer when access must be revocable.
- Keep Redis and PostgreSQL on a trusted private network. Limit access to workers, uploads and backups. Only the API needs the Astra secret file. A view-only demo should run on loopback.
- AI chat is optional. A configured provider can receive prompts, recent conversation, player context, public watch activity, public titles and tool results. Never put secrets in prompts or public metadata. Notes and ballot data have separate authenticated endpoints. Treat subtitle indexes and backups as sensitive.
- Changing a credential requires invalidating it at the issuer, replacing it on the host and restarting affected clients. Remove obsolete credentials from archives, CI logs, artifacts, forks, branches and tags. Follow [GitHub's guidance on sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository).

## Publish a source snapshot

Review tracked files and asset permissions. Run `python3.13 scripts/release.py` with Docker after committing. It exports HEAD without Git history and scans the unpacked archive with Gitleaks in a read-only container without network access. The archive and SHA-256 file are written to `release/`. The scanner cannot prove that all secrets or private data are absent. It does not inspect historical objects or hosting metadata. When the original repository was private, create a new, empty public project from reviewed files. Keep the private remote, old history and deployment secrets separate.
