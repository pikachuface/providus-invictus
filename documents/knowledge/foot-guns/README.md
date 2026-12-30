# Foot-guns

- [The tests pass. Where would you make the next change?][structure]
- [Merged, but not on `main`](#merged-but-not-on-main)

## Merged, but not on `main`

GitHub marked [PR #5][architecture] **Merged**. The architecture
guides were still missing from `main`.

> *Which branch did I merge them into?*

The branch for [PR #4][coding]. It had merged into `main`
two minutes earlier. Later commits stayed on that branch.
[PR #17][recovery] brought the missing files over.

Check the base branch before you merge.

[structure]: processes/reviewing-project-structure.md
[coding]: https://github.com/pikachuface/magnum-opus-archive/pull/4
[architecture]: https://github.com/pikachuface/magnum-opus-archive/pull/5
[recovery]: https://github.com/pikachuface/magnum-opus-archive/pull/17
