from shlex import quote

from discovery.paths import COMPONENTS, FIXTURE_FOLDERS, SELF_TESTS
from discovery.paths import SCENARIOS, TESTS


# Resolve the checkout when sourced. Directory arguments still start
# at its root when the caller changes working directory.
BASH = r'''
_run_tests_source=${BASH_SOURCE[0]}
[[ $_run_tests_source == /* ]] ||
    _run_tests_source=$PWD/$_run_tests_source
_run_tests_root=${_run_tests_source%/*}/../../../..
unset _run_tests_source

_complete_run_tests() {
    local word=${COMP_WORDS[COMP_CWORD]} flag i
    local suite=@COMPONENTS@
    COMPREPLY=()
    for ((i=1; i<COMP_CWORD; i++)); do
        if (( i == 1 )) && [[ ${COMP_WORDS[i]} == --scenarios ]]; then
            suite=@SCENARIOS@
            continue
        fi
        [[ ${COMP_WORDS[i]} != -* ]] || return 0
    done
    if (( ${#COMP_WORDS[@]} == 2 )); then
        local -a flags=(
@FLAGS@
        )
        for flag in "${flags[@]}"; do
            [[ $flag == "$word"* ]] && COMPREPLY+=("$flag")
        done
    fi
    word=${word#\"}
    word=${word#\'}
    word=${word//\\ / }
@DIRECTORIES@
    COMPREPLY+=("${matches[@]}")
}
complete -o filenames -o nospace -F _complete_run_tests \
    @LAUNCHERS@
'''

ZSH = r'''
if (( ! $+functions[compdef] )); then
    autoload -Uz compinit
    compinit -D -i
fi
_run_tests_root=${${(%):-%x}:A:h}/../../../..

_complete_run_tests() {
    setopt localoptions nullglob
    local word=${(Q)PREFIX} i
    local suite=@COMPONENTS@
    for ((i=2; i<CURRENT; i++)); do
        if (( i == 2 )) && [[ $words[i] == --scenarios ]]; then
            suite=@SCENARIOS@
            continue
        fi
        [[ $words[i] != -* ]] || return 0
    done
    if (( $#words == 2 )) && [[ -z $word || $word == -* ]]; then
        local -a flags=(
@FLAGS@
        )
        _describe 'option' flags
    fi
    [[ $word != -* ]] || return 0
@DIRECTORIES@
    compadd -S / -- "${matches[@]}"
}
compdef _complete_run_tests @LAUNCHERS@
'''

DIRECTORIES = r'''    local root=$_run_tests_root prefix= dir item
    local self_tests=@SELF@ canonical
    local -a candidates matches=()
    if [[ $word == ./* ]]; then
        prefix=./
        word=${word#./}
    fi
    if [[ $word != */* ]]; then
        candidates=("$root/@TESTS@")
    elif [[ $word == @TESTS@/* && /$word/ != */../* ]]; then
        dir=$word
        while [[ $dir == */* ]]; do
            dir=${dir%/*}
            [[ ! -L $root/$dir ]] || return 0
        done
        candidates=("$root/$word"*)
    else
        return 0
    fi
    for dir in "${candidates[@]}"; do
        [[ -d $dir && ! -L $dir ]] || continue
        item=${dir#"$root"/}
        [[ $item == "$word"* ]] || continue
        # Match the suite boundary without changing the typed prefix.
        canonical=$item
        while [[ $canonical == *//* || $canonical == */./* ]]; do
            canonical=${canonical//\/\//\/}
            canonical=${canonical//\/.\//\/}
        done
        case $canonical in
            "$self_tests"|"$self_tests"/*) continue ;;
            @TESTS@|"$suite"|"$suite"/*) ;;
            *) continue ;;
        esac
        case /@LOWER@/ in
            @FIXTURES@) continue ;;
        esac
        matches+=("$prefix$item@SLASH@")
    done'''


def completion_files(flags, regenerate, launchers):
    header = "# Regenerate from the repository root with\n"
    header += f"# {regenerate}\n"
    fixtures = "|".join(
        f"*/{name}/*" for name in sorted(FIXTURE_FOLDERS)
    )
    folders = (
        DIRECTORIES.replace("@TESTS@", TESTS.as_posix())
        .replace("@SELF@", SELF_TESTS.as_posix())
        .replace("@FIXTURES@", fixtures)
    )
    descriptions = [
        "            " + quote(f"{flag}:{help_text}")
        for flag, help_text in flags.items()
    ]
    bash_flags = ["            " + flag for flag in flags]
    bash = (
        BASH.replace("@FLAGS@", "\n".join(bash_flags))
        .replace("@COMPONENTS@", COMPONENTS.as_posix())
        .replace("@SCENARIOS@", SCENARIOS.as_posix())
        .replace("@LAUNCHERS@", " ".join(launchers))
        .replace("@DIRECTORIES@", folders)
        .replace("@LOWER@", "${item,,}")
        .replace("@SLASH@", "/")
    )
    zsh = (
        ZSH.replace("@FLAGS@", "\n".join(descriptions))
        .replace("@COMPONENTS@", COMPONENTS.as_posix())
        .replace("@SCENARIOS@", SCENARIOS.as_posix())
        .replace("@LAUNCHERS@", " ".join(launchers))
        .replace("@DIRECTORIES@", folders)
        .replace("@LOWER@", "${(L)item}")
        .replace("@SLASH@", "")
    )
    return {
        "run-tests.bash": header + bash,
        "run-tests.zsh": header + zsh,
    }
