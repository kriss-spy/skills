# Conditional move procedures

## Linked worktrees and paths inside the source

A thread's explicit `worktreePath` takes priority over the project root.
Changing `workspaceRoot` does not establish that explicit thread paths have changed.
Newer T3 versions can also track multiple workspace folders. Inspect the installed version's supported interfaces.

For a source that is itself a linked worktree, prefer `git worktree move` from its main repository.
Git refuses certain cases, including linked worktrees with submodules. Inspect the restriction instead of forcing the move.
Git's main checkout cannot be moved with `git worktree move`.

If linked worktrees are inside the moved main folder, their absolute paths change too.
Record every affected thread and update each stored path through a supported interface.
If no such interface exists, leave files in place and report the blocked mapping.
Moving only the main folder while keeping external worktrees at their old paths is usually simpler.

When both main and linked checkouts move, run from the new main checkout:

```sh
git -C "$new_main" worktree repair "$new_worktree_a" "$new_worktree_b"
```

Use the actual list. Do not execute example paths or assume there are two worktrees.

## Cross-filesystem transfers

Use a copy, verify, then switch procedure. A cross-filesystem `mv` is not an atomic rename.
Copy into a unique staging directory on the destination filesystem.
Preserve symlinks, permissions, hidden files, ignored files, and relevant filesystem metadata.
Select a copy tool supported by the host. Do not dereference symlinks by default.

Verify the full file inventory and content before switching paths.
For rsync, a checksum dry run with appropriate metadata flags can detect differences; inspect the output and exit status.
Git status alone cannot verify ignored files or unchanged tracked file content.
Recheck that no writer changed the source after the copy began.

Rename the verified staging directory to the absent destination without overwriting.
Retain the source as a recovery copy until verification succeeds.
Repair worktree links to the destination before resuming agents.
Avoid using both repository copies while external worktrees point to only one of them.
Remove the retained copy only within the user's authorized cleanup scope.

## Failed or interrupted moves

Inspect both paths and read T3 settings before choosing the next action.
An update can succeed even when its response is lost.
If both folders exist, determine which contains the latest writes before restoring either one.

For an unambiguous same-filesystem move with no subsequent writes, reverse the filesystem rename if recovery needs it.
Repair Git links from the restored main location, passing restored linked-worktree paths when needed.
Restore the original T3 path fields through the same supported interfaces.
Verify the original Git and T3 baselines before restoring automation.
Keep backups and the migration record until recovery is verified.

If sessions still fail after stored paths pass checks, inspect provider-specific resume behavior.
Do not delete conversation history or globally rewrite provider storage as a repair shortcut.
A compatibility symlink is a separate user-visible workaround, not proof that the migration is complete.

## Sources and version checks

Tool schemas in the active T3 environment are authoritative for available operations.
Upstream source was checked on 2026-12-02; behavior can differ by installed version.

- [T3 runtime path selection](https://github.com/pingdotgg/t3code/blob/main/apps/server/src/orchestration-v2/RuntimePolicy.ts): inspect `worktreePath`, `workspaceRoot`, and `WorkspaceFolders`.
- [Git worktree documentation](https://git-scm.com/docs/git-worktree): inspect `move` and `repair` for relocation limits and recovery.

Read source when installed schemas do not establish whether a required path update is supported.
