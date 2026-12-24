# Regenerate from the repository root with
# PYTHONPATH=tools/test-runner python3 -B -m shell.cli

if (( ! $+functions[compdef] )); then
    autoload -Uz compinit
    compinit -D -i
fi
_run_tests_root=${${(%):-%x}:A:h}/../../../..

_complete_run_tests() {
    setopt localoptions nullglob
    local word=${(Q)PREFIX} i
    local suite=tests/components
    for ((i=2; i<CURRENT; i++)); do
        if (( i == 2 )) && [[ $words[i] == --scenarios ]]; then
            suite=tests/scenarios
            continue
        fi
        [[ $words[i] != -* ]] || return 0
    done
    if (( $#words == 2 )) && [[ -z $word || $word == -* ]]; then
        local -a flags=(
            '--verify:Check all manifests without importing tests.'
            '--scenarios:Run selected scenarios or all. May run VMs.'
            '--self-test:Run tests/components/tools/test-runner/.'
            '--mock-test:Preview synthetic results only.'
            '-h:Show this help and exit.'
            '--help:Show this help and exit.'
        )
        _describe 'option' flags
    fi
    [[ $word != -* ]] || return 0
    local root=$_run_tests_root prefix= dir item
    local self_tests=tests/components/tools/test-runner canonical
    local -a candidates matches=()
    if [[ $word == ./* ]]; then
        prefix=./
        word=${word#./}
    fi
    if [[ $word != */* ]]; then
        candidates=("$root/tests")
    elif [[ $word == tests/* && /$word/ != */../* ]]; then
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
            tests|"$suite"|"$suite"/*) ;;
            *) continue ;;
        esac
        case /${(L)item}/ in
            */__pycache__/*|*/expected/*|*/simulation/*) continue ;;
        esac
        matches+=("$prefix$item")
    done
    compadd -S / -- "${matches[@]}"
}
compdef _complete_run_tests run-tests run-tests.sh
