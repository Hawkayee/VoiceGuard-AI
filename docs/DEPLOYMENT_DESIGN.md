# Local assessment deployment design

The deployment packages the existing synthetic-only FastAPI application and its
production-built dashboard in one origin. The existing authentication, durable
worker pool, evidence verification and replay checks remain in force. This is
an assessment prototype, not a production service. The Docker image builds the
frontend with `npm ci` and installs the hash-locked Python requirements; it runs
as an unprivileged user, exposes only loopback through Compose, and stores SQLite
in a named volume. Readiness checks the live worker threads and database.

An operator launches Compose via a small wrapper that generates an ephemeral
local admin credential, prints it to the terminal, and passes it to Compose in
the process environment. It is not written into the image, database or Docker
logs. The operator must protect the terminal and local process environment. A
restart changes the credential, not the persisted reports. This is not a
production credential-management system. Application data and SQLite WAL files
are private local demo data; production hosting, TLS, secrets management,
backups, secure tenant isolation and trusted capture infrastructure are outside
the prototype.

An independent assessment command builds the same image and exercises synthetic
scenarios, authentication, report persistence across an API restart, verdicts,
speech coverage and database reconciliation. A cold build includes downloads;
an installed-dependency sample runtime is not evidence of the required clean
build-and-run time. Results and environment limitations must be reported
separately and measured rather than inferred.
