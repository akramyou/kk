# Publish to GitHub

This project is prepared as a clean git repo on your Desktop at
`C:\Users\hp\Desktop\maps-scraper-app`, with `main`, `.gitignore`, MIT license,
and everything committed.

## Push (needs a working GitHub token + non-suspended account)

```bash
cd "C:\Users\hp\Desktop\maps-scraper-app"

# 1) create an empty repo on GitHub (no README/LICENSE) named e.g. maps-scraper-app
# 2) authenticate (pick one):
gh auth login                                   # interactive
# or: printf 'YOUR_TOKEN' | gh auth login --with-token
# or: set env var GH_TOKEN / GITHUB_TOKEN to a token with repo scope

# 3) push
gh repo create maps-scraper-app --public --source=. --remote=origin --push
# OR, if the repo already exists:
git remote add origin https://github.com/<your-user>/maps-scraper-app.git
git push -u origin main
```

## Note on this machine
The `gh` CLI here is logged in as account **aalhitari-ops**, but GitHub returns
`HTTP 403: account suspended`, and the stored keyring token is invalid. Until
that account is reinstated or you re-authenticate as another account with a
token that has `repo` scope, pushes will be rejected. The local project itself
is complete and committed.

> Do not paste any token into files or commits. Store it only in the `gh`
> keyring or a `GH_TOKEN`/`GITHUB_TOKEN` environment variable.
