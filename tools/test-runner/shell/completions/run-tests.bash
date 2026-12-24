# Regenerate from the repository root with
# PYTHONPATH=tools/test-runner python3 -B -m shell.cli

_run_tests_source=${BASH_SOURCE[0]}
[[ $_run_tests_source == /* ]] ||
    _run_tests_source=$PWD/$_run_tests_source
_run_tests_root=${_run_tests_source%/*}/../../../..
unset _run_tests_source

_complete_run_tests() {
    local word=${COMP_WORDS[COMP_CWORD]} flag i
    local suite=tests/components
    COMPREPLY=()
    for ((i=1; i<COMP_CWORD; i++)); do
        if (( i == 1 )) && [[ ${COMP_WORDS[i]} == --scenarios ]]; then
            suite=tests/scenarios
            continue
        fi
        [[ ${COMP_WORDS[i]} != -* ]] || return 0
    done
    if (( ${#COMP_WORDS[@]} == 2 )); then
        local -a flags=(
            --verify
            --scenarios
            --self-test
            --mock-test
            -h
            --help
        )
        for flag in "${flags[@]}"; do
            [[ $flag == "$word"* ]] && COMPREPLY+=("$flag")
        done
    fi
    word=${word#\"}
    word=${word#\'}
    word=${word//\\ / }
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
        case /${item,,}/ in
            */__pycache__/*|*/expected/*|*/simulation/*) continue ;;
        esac
        matches+=("$prefix$item/")
    done
    COMPREPLY+=("${matches[@]}")
}
complete -o filenames -o nospace -F _complete_run_tests \
    run-tests run-tests.sh
