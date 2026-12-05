# Private repository and submission preparation

The user approved the candidate commit, but has not authorized publishing or confirmed that `Hawkayee/VoiceGuard-AI` exists. No remote is configured. The connected GitHub account is distinct from local GitHub CLI authentication. On this machine `gh` was not found on PATH or in the two common install locations; `gh auth status` therefore could not run. The GitHub connector returned an authenticated account, but a lookup for the proposed repository returned 404, which does not prove that the name is available or that all repositories are visible to the connector.

After the user reviews and approves the complete candidate contents, the user or an authorized operator may install/authenticate the [GitHub CLI](https://cli.github.com/manual/gh_auth_login), verify `gh auth status`, then create the requested private repository from this working directory:

```powershell
gh repo create VoiceGuard-AI --private --source=. --remote=origin
```

This creates a private remote and configures `origin`; it does not push without `--push`. Confirm the owner and repository URL before running it. Only after the candidate commit is approved and created, verify the exact commit in a separate checkout, then push the reviewed branch with authorization. The exact checkout must run `docker compose run --build --rm assessment`; record wall time, outcomes, and whether base images or application layers were cached.

For private evaluator access, obtain the designated GitHub handles from the coordinator and use repository **Settings → Collaborators → Add people**; verify that invitations are accepted and that each evaluator can access the frozen commit. See [GitHub's collaborator instructions](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/inviting-collaborators-to-a-personal-repository). Do not add people or publish the project without authorization.

After the final commit is frozen, record `git rev-parse HEAD` separately and submit that exact SHA, repository URL, candidate name, college/roll and Problem 4 identifier to the coordinator. Do not insert a commit's own SHA into itself; any change would create another commit. The assessment's requested in-file SHA header remains unresolved until the coordinator accepts a separate reference or supplies another procedure. Confirm the calendar date corresponding to the PDF's Sunday 5:00 PM IST cutoff.
