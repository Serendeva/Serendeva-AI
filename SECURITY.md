# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

Report it privately through GitHub: open the repository's **Security** tab and choose **Report a vulnerability** (private vulnerability reporting is switched on for this repository). Include what you found, where (file or job type), the steps to reproduce it, and what you think an attacker could do. Images are processed here, so a report about a malicious or oversized image is especially welcome.

We read every report and will reply on a best-effort basis. Please give us a reasonable time to fix the problem before you write about it in public.

## What is, and is not, running

This is a student industry project. There is **no production service** and no bug bounty. The worker runs on a developer's machine next to the platform's "local rig" (see `Serendeva-Platform`). No client ever calls this service: it only consumes jobs from a Redis queue and reads and writes object storage; its only HTTP routes are health checks.

Please do not run scans or load tests against any host that is not your own copy.

## What we already do

- Secret scanning with push protection, Dependabot alerts and CodeQL are enabled on this repository.
- The worker has no database access, uses its own storage credential scoped to its folders, deletes body photos after use, and never logs payloads, keys or measurements (`AGENTS/SECURITY.md`).
- The design is written down in `AGENTS/SECURITY.md` and `AGENTS/DATA_LIFECYCLE.md`.

## Supported versions

Only the `develop` branch is maintained.
