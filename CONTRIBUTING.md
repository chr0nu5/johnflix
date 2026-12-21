# Contributing to JohnFLIX

Use `make demo PYTHON=python3.13` to get generated test media and two disposable accounts. Use a dedicated development database if your change needs PostgreSQL, Redis or a worker. Never attach a real dump or a screenshot of a private library.

## Before a pull request

1. Explain one user-facing outcome, how to reproduce it and how to roll back.
2. Add a focused regression test. Check regular accounts, administrators in public mode, and administrators in hidden mode. Exercise both empty and populated libraries.
3. From `backend/`, run `.venv/bin/python manage.py test core agent --noinput`. For model changes also run `.venv/bin/python manage.py makemigrations --check --dry-run` against your development configuration. Include additive migrations and a safe upgrade plan.
4. From `frontend/`, run `npm ci` and `npm run build`. Check Portuguese and English, keyboard focus, reduced motion and a 390 px viewport. Keep provider keys out of the frontend.
5. For tvOS changes run `bash apple-tv/check.sh` on macOS and build the JohnFLIX scheme for a tvOS simulator. Test remote navigation and cancellation of automatic advancement.
6. For Samsung or LG, run `make smart-tv-package` with the [TV tools](smart-tv/README.md). Review viewer changes across [all four TV platforms](docs/tv-release.md).
7. Review `git diff --check`, staged files and [security guidance](SECURITY.md). Document new routes, costs and failure paths. Keep paid integrations optional.

The pull-request workflow tests Django, builds the web client and checks the source archive. Publishing needs repository secrets and a separate release workflow. No deployment credentials are required to contribute.
