# uCore — agent contract

The workspace contract at `/Users/fredbook/Code/AGENTS.md` governs everything here.
Read it first; it wins where this file is silent.

## One branch, one checkout

- Work on `main`, in the primary checkout `/Users/fredbook/Code/uCore`.
- **No** `codex/*`, `sprint/*`, `feat/*`, `fix/*` branches and **no git worktrees** for
  a UI tweak, fix or experiment. `git worktree list` should show one entry.
- `git pull --rebase --autostash`, then `git status`, before touching anything.
- Commit and push in the same session. Never amend, rebase or force-push a commit you
  did not author in this session.
- A round worktree under `.udos/runtime/rounds/` is legitimate only while its card is
  open, and is removed when the card closes.

## Shared surfaces need a second look

`src/surfaces/ucode/UCodeSurface.vue` is ~7,000 lines and is touched by almost every
surface change, which makes it the most likely collision point in the repository.

Before editing it:

    git status
    git log -3 --oneline -- src/surfaces/ucode/UCodeSurface.vue

If someone else's change is in flight, say so instead of editing over it.

## Verify before pushing

    cd frontend-vue && npm run type-check   # vue-tsc must exit 0
    cd frontend-vue && npm run test

`vue-tsc` is the gate that has blocked builds before, so a red type-check is a stop, not
a warning.
