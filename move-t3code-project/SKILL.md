---
name: move-t3code-project
description: Move or rename a project folder on the same machine while preserving its existing T3 Code project, threads, and Git worktree connections. Use for coordinated filesystem and T3 path changes, including recovery from a partial move.
---

# Move a T3 Code project

Move the files and update the existing project registration. Preserve project IDs, thread IDs, history, branches, and uncommitted files.
This workflow covers one machine. Moving to another machine requires a separate T3 data migration plan.
Creating this skill or asking for instructions does not authorize moving a project.

## Inspect before moving

1. Establish the source folder, exact destination folder, and owning T3 environment.
   Discover available T3 tools and inspect their current schemas. Tool names below omit server prefixes.
   Use `t3_project_list` and `t3_project_read` to match the source to its project ID.
   Page through results. Check for other registrations inside the folder being moved and for destination conflicts.
2. Resolve filesystem paths, including symlinked parents. Reject identical paths, a destination inside the source, and an existing destination.
   A dangling destination symlink also counts as existing. Treat an ambiguous symlink source as unresolved until its intended target is clear.
3. List all affected threads, including archived or settled threads where supported.
   Record project settings, thread IDs, explicit `worktreePath` values, additional workspace folders, schedules, and active work.
   Use `t3_thread_read` for relevant thread details. A paginated list is not complete until every page is read.
4. For a Git project, capture the following from the source and every linked worktree:

   ```sh
   git -C "$source" rev-parse --show-toplevel
   git -C "$source" rev-parse --path-format=absolute --git-common-dir
   git -C "$source" worktree list --porcelain -z
   git -C "$source" rev-parse HEAD
   git -C "$source" status --porcelain=v1 -z --untracked-files=all
   ```

   Parse NUL-delimited output without splitting paths on whitespace. Include detached worktrees.
   Determine whether the source is the main checkout, a linked worktree, or a subdirectory of a repository.
   A subdirectory move must retain access to its repository; do not treat it as a whole-repository move.
   Inspect submodules, separate Git directories, and nested repositories when present.
5. Build an explicit old-to-new path map. Use directory boundaries, not unrestricted string replacement.
   External worktrees normally remain in place. Paths inside the source move with it.
   Read [special-cases.md](references/special-cases.md) if worktrees or stored workspace paths move, the move crosses filesystems, or recovery is needed.

Before mutation, every affected live path must have a supported update method or remain valid without an update.
`workspaceRoot` updates alone are insufficient when threads store paths inside the moved folder.
If required thread or workspace fields cannot be changed through supported interfaces, stop before moving files and explain the limitation.
Do not invent tool parameters or patch T3's database or event log.

## Prepare recovery and stop writers

Save a migration record outside the source and destination. Include the environment and project IDs, original settings, path map, and Git baselines.
Record each completed operation so an interrupted run can resume from observed state.
Protect this record because scripts or configuration can contain secrets. Do not print secret values.

Stop affected development servers and terminals. Wait for agents and delegated work to finish, or stop them within the user's authorization.
Temporarily pause enabled schedules and automatic pull where necessary; record their prior states.
Keep unrelated projects running.
If this agent runs inside the folder being moved, use a stable working directory outside it for filesystem operations.
If stopping the hosting session would end this workflow, arrange a resumable handoff before proceeding.

Preserve dirty, untracked, ignored, and hidden files, including `.git` and `.env`.
Do not commit, stash, clean, reset, prune, or remove worktrees to make the move easier.
Use a filesystem snapshot or complete backup when an atomic rename and its inverse do not provide sufficient recovery.

## Move and reconnect

1. Recheck that the source and destination still match the inspected state and that writers are stopped.
2. Move to the exact destination with no overwrite or directory nesting.
   Prefer an atomic same-filesystem rename for a main checkout or ordinary folder.
   Use the conditional procedure in the reference for a linked worktree or cross-filesystem transfer.
3. If the main repository moved, repair Git links from its new location:

   ```sh
   git -C "$destination" worktree repair
   ```

   If linked worktrees also moved, pass their new paths as separate arguments to `repair`.
   Verify submodule connections independently; worktree repair does not prove submodules work.
4. Update the existing registration through `t3_project_update`:

   ```json
   {"environmentId":"<owning-environment>","projectId":"<existing-id>","workspaceRoot":"<absolute-destination>"}
   ```

   Omit unrelated settings. Apply other planned live-path updates through their supported interfaces.
   Preserve IDs. Removing and re-adding the project can delete thread history.
5. Inspect active configuration for references to the old path.
   Update affected project scripts, external symlinks, or workspace settings within scope.
   Keep historical messages, provider transcripts, and old log entries intact.

After an error or uncertain tool response, read back the filesystem and T3 state before retrying.
Use the migration record to recover; do not repeat a move blindly.

## Verify before reporting success

- Read the project back. Confirm its ID, new root, settings, and original thread IDs.
- Confirm all explicit thread paths and additional workspace folders resolve as planned.
- Compare each Git checkout's HEAD, branch or detached state, and dirty status with its baseline.
- Run `git worktree list --porcelain -z` from the relocated repository. Check Git access from every linked worktree.
- Confirm file preservation. For copied data, compare content and metadata, including hidden and ignored files.
- Reopen affected terminals or provider sessions when needed. Existing processes may retain the old working directory.
  Verify `pwd` and Git access in a resumed existing thread when the current tools permit this without creating a new thread.
- Restore schedules and automatic pull only after path checks pass. Keep an affected automation paused if verification fails.

Report the old and new paths, preserved project ID, worktree results, recovery location, and any pending session check.
Distinguish stored-path verification from a successful resumed agent session.
If runtime verification is unavailable, report that limitation instead of claiming a fully verified migration.
