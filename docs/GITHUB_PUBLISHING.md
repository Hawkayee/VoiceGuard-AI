# Private repository and submission preparation

The user confirmed and authorized publication to the private repository `Hawkayee/VoiceGuard-AI`. The GitHub connector confirmed it was private and empty before publication. The local `origin` is configured as `https://github.com/Hawkayee/VoiceGuard-AI.git` and the local branch is `main`. The connected GitHub account is distinct from local Git authentication. On this machine `gh` was not found; an initial Git HTTPS authentication attempt was rejected, and a read-only `git ls-remote origin` succeeded after the user linked Git Credential Manager.

If local Git authentication needs to be refreshed, use Git Credential Manager or install/authenticate the [GitHub CLI](https://cli.github.com/manual/gh_auth_login). Then push the already verified final `main` commit without force and compare the remote branch SHA with the local SHA. The following command is an example for creating a private repository only when one does not already exist; it is not needed for the confirmed repository:

```powershell
gh repo create VoiceGuard-AI --private --source=. --remote=origin
```

The example creates a private remote and configures `origin`; it does not push without `--push`. For this project, verify the exact final commit in a separate checkout using `docker compose run --build --rm assessment` before the authorized push; record elapsed time and cache conditions separately.

For private evaluator access, obtain the designated GitHub handles from the coordinator and use repository **Settings → Collaborators → Add people**; verify that invitations are accepted and that each evaluator can access the frozen commit. See [GitHub's collaborator instructions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository). Do not add people or publish the project without authorization.

After the final commit is frozen, record `git rev-parse HEAD` separately and submit that exact SHA, repository URL, candidate name, college/roll and Problem 4 identifier to the coordinator. Do not insert a commit's own SHA into itself; any change would create another commit. The assessment's requested in-file SHA header remains unresolved until the coordinator accepts a separate reference or supplies another procedure. Confirm the calendar date corresponding to the PDF's Sunday 5:00 PM IST cutoff.
