**Potential pitfall.** In disposable Bash and Zsh sessions at
`a58abec`, Tab still offered `tests/alpha/` from worktree A after
switching to B. [Completion] uses the checkout last sourced.
Sourcing B’s completion script made Tab offer `tests/alpine/`.

[completion]: ../../../../../../tools/test-runner/shell/completion.py
