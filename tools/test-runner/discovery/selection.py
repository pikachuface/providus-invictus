from dataclasses import dataclass, field
from importlib.machinery import PathFinder
from pathlib import Path

from discovery.paths import COMPONENTS, SCENARIOS, SELF_TESTS, TESTS
from discovery.paths import is_fixture, local_files, module_name

# Purpose:
#   Find each project test once, including suites whose directory
#   names cannot be used in a Python import statement.

EXCLUSIONS = {
    COMPONENTS: (SELF_TESTS, SCENARIOS),
    SELF_TESTS: (SCENARIOS,),
    SCENARIOS: (SELF_TESTS,),
}


@dataclass
class Selection:
    files: list[Path] = field(default_factory=list)
    errors: dict[Path, str] = field(default_factory=dict)
    manifests: list[Path] = field(default_factory=list)


def select_tests(directories: list[str]) -> Selection:
    requested = directories or [str(COMPONENTS)]
    return select_directories(requested, COMPONENTS)


def select_scenarios(directories: list[str]) -> Selection:
    if not directories:
        return select_root(SCENARIOS)
    return select_directories(directories, SCENARIOS)


def select_directories(directories, suite: Path) -> Selection:
    selected = set()
    includes_scenarios = False
    errors = []

    for argument in directories:
        try:
            directory = checked_directory(argument, suite)
        except (OSError, RuntimeError, ValueError) as error:
            errors.append(f"{argument}: {error}")
            continue

        if suite == COMPONENTS and directory.is_relative_to(
            SCENARIOS
        ):
            includes_scenarios = True
            continue
        selected.add(directory)

    if selected and includes_scenarios:
        errors.append(
            "Cannot mix component and scenario directories. "
            "Run scenarios separately with --scenarios."
        )
        errors.extend(f"  {argument}" for argument in directories)

    if errors:
        raise ValueError("\n".join(errors))

    return discover(selected, exclude=EXCLUSIONS[suite])


def checked_directory(argument: str, suite: Path) -> Path:
    root = Path.cwd()
    requested = Path(argument)
    if suite == COMPONENTS and requested.absolute() == root / TESTS:
        requested = COMPONENTS

    path = requested.resolve(strict=True)
    if not path.is_dir() or not path.is_relative_to(root / TESTS):
        raise ValueError(f"expected a folder in {suite}/")

    directory = path.relative_to(root)
    # Links to reserved suites stay excluded from ordinary runs.
    if suite == COMPONENTS:
        if directory.is_relative_to(SCENARIOS):
            return directory
        if path.is_relative_to(SELF_TESTS.resolve()):
            return directory

    if not directory.is_relative_to(suite):
        raise ValueError(f"expected a folder in {suite}/")
    if ".." in requested.parts or path != requested.absolute():
        raise ValueError("use a local path without links or '..'")
    return directory


def select_root(root: Path) -> Selection:
    if not root.is_dir() or root.resolve() != root.absolute():
        message = f"Expected a local directory at {root}/."
        return Selection(errors={root: message})
    return discover([root], exclude=EXCLUSIONS[root])


def discover(selected, *, exclude) -> Selection:
    excluded = tuple(folder.resolve() for folder in exclude)
    selection = Selection()
    for directory in sorted(selected):
        if any(parent in selected for parent in directory.parents):
            continue
        find_tests(directory, excluded, selection)

    selection.files.sort()
    selection.manifests.sort()
    return selection


def find_tests(
    directory: Path,
    excluded: tuple[Path, ...],
    selection: Selection,
):
    absolute = directory.absolute()
    if any(absolute.is_relative_to(root) for root in excluded):
        return
    if is_fixture(directory):
        return

    try:
        paths = list(directory.iterdir())
    except OSError as error:
        selection.errors[directory] = str(error)
        return

    for path in paths:
        # Report invalid manifest links even in empty folders.
        if path.name == "manifest.json":
            selection.manifests.append(path)
            continue

        # A link could lead back into self-tests or out of tests/.
        if path.is_symlink() or path.resolve() != path.absolute():
            continue

        if path.is_dir():
            find_tests(path, excluded, selection)
            continue
        if not path.match("test_*.py") or not path.is_file():
            continue

        try:
            scenario = path.is_relative_to(SCENARIOS)
            if links_to_excluded_file(
                path, excluded, scenario=scenario
            ):
                continue
            # PathFinder treats dots as package separators.
            module_name(path)
            check_package_files(path, excluded, scenario=scenario)
        except (OSError, ValueError) as error:
            selection.errors[path] = str(error)
            continue
        selection.files.append(path)


def check_package_files(
    path: Path, excluded: tuple[Path, ...], *, scenario: bool
) -> None:
    # A same-named package can shadow the selected source file.
    check_origin(path.with_suffix(""), path)

    # Python imports each parent package before the test module.
    for folder in path.parents:
        if folder == Path("."):
            break
        package = folder / "__init__.py"
        check_origin(folder, package)
        if not package.is_file():
            continue
        if package.is_symlink() or links_to_excluded_file(
            package, excluded, scenario=scenario
        ):
            raise OSError(f"{package}: use a local package file")


def check_origin(module: Path, expected: Path) -> None:
    directory = str(module.parent.absolute())
    spec = PathFinder.find_spec(module.name, [directory])
    if spec is None or spec.origin is None:
        return
    if Path(spec.origin) != expected.absolute():
        raise OSError(f"{module}: unexpected import of {spec.origin}")


def links_to_excluded_file(
    path: Path, excluded: tuple[Path, ...], *, scenario: bool
) -> bool:
    if path.stat().st_nlink == 1:
        return False
    if scenario:
        raise ValueError(f"Remove hard links to {path}.")

    # A scenario helper or package can have a test name elsewhere.
    for folder in excluded:
        if not folder.is_relative_to(TESTS.absolute()):
            raise OSError(f"{path}: link target outside tests/")
        try:
            folder.stat()
        except FileNotFoundError:
            continue
        if any(path.samefile(file) for file in local_files(folder)):
            return True
    return False
