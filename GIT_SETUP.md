# Git setup for Telesto Research (Mac)

The code lives in the private GitHub repo `zainali2006893/telesto-research`.
Your research never goes there: `names/`, `desk/` (your files), `data/`, `calls/`, `runs/`,
`positions/`, `inbox/`, `alerts/`, `dashboard/` output, `watchlist.csv`, keys and zips are all
listed in `.gitignore`, so git ignores them. House rule 8 still holds: no Bloomberg / Capital IQ data in any repo.

## One-time: connect your existing ~/Documents/pod folder

Open Terminal and run these one at a time.

1. **Back up first** (a full copy, just in case):
   ```
   cp -R ~/Documents/pod ~/Documents/pod-backup
   ```
2. **Sign in to GitHub from Terminal** (only once per Mac). If you have Homebrew:
   ```
   brew install gh
   gh auth login
   ```
   Pick GitHub.com, HTTPS, and "Login with a web browser". (If `git` is missing, macOS will offer to
   install the Command Line Tools: say yes.)
3. **Turn the folder into a copy of the repo without touching your files:**
   ```
   cd ~/Documents/pod
   git init -b main
   git remote add origin https://github.com/zainali2006893/telesto-research.git
   git fetch origin
   git reset origin/main
   git branch -u origin/main
   ```
   `git reset origin/main` (with no `--hard`) only tells git "this folder is that version".
   It does not change or delete any file.
4. **See what differs:**
   ```
   git status
   ```
   - Your research folders do not appear at all (they are ignored). Good.
   - "modified:" lines are app files that differ from the repo. The repo has the newest code, so take it:
     `git restore .`
   - "Untracked files:" are files git doesn't know. If any of them are yours (research, notes, keys),
     do NOT add them; tell Claude and they go into `.gitignore`.
5. **Check it still works:** `./pod` should open the app with all your names.

## Every update after that

```
cd ~/Documents/pod
git pull
```

Fixes arrive as pull requests on GitHub. Once you merge one, `git pull` brings it to your Mac.
`git pull` never touches ignored folders, so your research is safe.
If it ever says your local changes would be overwritten, stop and tell Claude what file it names.
