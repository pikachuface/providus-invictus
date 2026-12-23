**Potential pitfall.** After we switched from worktree A to B,
Tab still offered `tests/alpha/` from A in both Bash and Zsh.
The test runner’s completion script remembers the checkout
where you last sourced it.

From the new worktree’s root, run the line for your shell.

**Bash**

```bash
source ./tools/test-runner/shell/completions/run-tests.bash
```

**Zsh**

```zsh
source ./tools/test-runner/shell/completions/run-tests.zsh
```

After we sourced the script in B, Tab offered `tests/alpine/`.

Proposed destination
`documents/knowledge/foot-guns/technologies/test-runner-completion.md`
