# Sourced by bin/backup from the checkout root. Uses its state, secrets_file, step,
# fail, probe_repository and run_restic.
step='Required programs'
command -v keyctl >/dev/null || fail 'Install the keyutils package for keyctl.'
for tool in tofu restic sops timeout head base64; do
    command -v "$tool" >/dev/null ||
        fail "Install $tool. If mise has it, run: mise exec -- ./bin/backup rotate"
done

state_file=$state/open-tofu/backup/terraform.tfstate
master_key_cache_name=providus-invictus-backup
master_key_cache_seconds=900
unset master_id master_key cached password saved_password credentials pulled_state

run_tofu() { (cd infrastructure/backup/open-tofu && tofu "$@"); }
read_password() { sops decrypt --extract '["RESTIC_PASSWORD"]' "$1"; }

apply_with_master_key() {
    B2_APPLICATION_KEY_ID=$master_id B2_APPLICATION_KEY=$master_key run_tofu apply "$@"
}

clean_up_after_failure() {
    if [ -n "$new_secrets_file" ]; then rm -f -- "$new_secrets_file"; fi
    if [ "$can_upload_state" = true ]; then
        ./bin/backup upload open-tofu >/dev/null 2>&1 || echo 'Could not save the changed state.' >&2
    fi
    echo "Stopped at: $step" >&2
    echo 'Run ./bin/backup rotate again to continue.' >&2
    echo 'If the encrypted file changed, commit and push it.' >&2
}

step='Prepare restic password'
recovery='Pull the latest encrypted file or restore state with ./bin/backup download open-tofu.'
for path in "$secrets_file" "$state/open-tofu"; do
    [ ! -L "$path" ] || fail "Remove the link at $path first."
done
# Make the password only once. It opens every older version.
had_secrets_file=false
if [ -e "$secrets_file" ]; then
    had_secrets_file=true
    [ -s "$state_file" ] || fail "Missing $state_file. $recovery"
    password=$(read_password "$secrets_file") || fail "Check $secrets_file and your age key."
else
    password=$(head -c 32 /dev/urandom | base64)
fi
[ "${#password}" -ge 44 ] || fail 'The restic password must have at least 44 characters.'

step='Prepare OpenTofu'
echo 'Preparing OpenTofu.'
run_tofu init -lockfile=readonly >/dev/null

step='Compare backup keys'
# "previous" means an earlier run stopped before it removed the old key.
has_previous_key=false
if [ -s "$state_file" ]; then
    resources=$(run_tofu state list) || fail "Cannot read $state_file. $recovery"
    case $resources in
        *'b2_application_key.restic["previous"]'*) has_previous_key=true ;;
    esac
fi
if [ "$had_secrets_file" = true ]; then
    encrypted_key_id=$(sops decrypt --extract '["AWS_ACCESS_KEY_ID"]' "$secrets_file") ||
        fail "$recovery"
    # Piped state can use compact JSON.
    pulled_state=$(run_tofu state pull) || fail "Cannot read $state_file. $recovery"
    printf '%s\n' "$pulled_state" | grep -Fq -e "\"application_key_id\":\"$encrypted_key_id\"" \
        -e "\"application_key_id\": \"$encrypted_key_id\"" ||
        fail "The encrypted file and the OpenTofu state name different restic keys. $recovery"
fi

step='Backblaze master key'
if serial=$(keyctl search @u user "$master_key_cache_name" 2>/dev/null) &&
    cached=$(keyctl pipe "$serial"); then
    master_id=${cached%%:*}
    master_key=${cached#*:}
else
    serial=
    [ -t 0 ] || fail 'Run ./bin/backup rotate in a terminal.'
    printf 'Backblaze master key ID: ' >&2
    IFS= read -r master_id
    trap 'stty echo; exit 130' INT TERM HUP
    stty -echo
    printf 'Master key: ' >&2
    IFS= read -r master_key || master_key=
    stty echo
    trap 'exit 130' INT TERM HUP
    echo >&2
    [ -n "$master_id" ] && [ -n "$master_key" ] || fail 'Enter both the ID and the master key.'
fi

step='Create backup key'
new_secrets_file=
can_upload_state=$had_secrets_file
trap clean_up_after_failure EXIT
if [ "$had_secrets_file" = true ] && [ "$has_previous_key" = false ]; then
    # Rename the old key in state so it survives while apply creates a new "current" key.
    # Keep the backup under .local/state. Otherwise state mv leaves a plaintext state backup beside main.tf.
    run_tofu state mv -backup="$PWD/$state_file.backup" \
        'b2_application_key.restic["current"]' 'b2_application_key.restic["previous"]'
    has_previous_key=true
fi
apply_with_master_key -var=keep_previous_key="$has_previous_key"
if [ -z "$serial" ]; then
    step='Cache master key'
    serial=$(printf '%s:%s' "$master_id" "$master_key" | keyctl padd user "$master_key_cache_name" @u)
    keyctl timeout "$serial" "$master_key_cache_seconds" || keyctl revoke "$serial"
fi

step='Encrypt backup key'
credentials=$(run_tofu output -raw restic_settings) || fail 'Could not read the new key.'
mkdir -p "${secrets_file%/*}"
new_secrets_file=$(mktemp "$secrets_file.XXXXXXXX.yaml")
printf '%s\nRESTIC_PASSWORD: "%s"\n' "$credentials" "$password" |
    sops encrypt --filename-override "$secrets_file" > "$new_secrets_file" ||
    fail 'Check the SOPS rules in .sops.yaml.'
saved_password=$(read_password "$new_secrets_file") || fail 'Check your age key.'
[ "$saved_password" = "$password" ] || fail 'The password changed. Keeping the original file.'

step='Test backup key'
echo 'Testing the new key. This can take a minute.'
probe_limit=60
code=0
probe_output=$(probe_repository "$new_secrets_file" "$probe_limit") || code=$?
# restic: 10 no repository, 12 wrong password.
case $code in
    0|10) mv -T "$new_secrets_file" "$secrets_file" ;;
    12) fail 'Wrong repository password. Get the latest encrypted file first.' ;;
    *)
        printf '%s\n' "$probe_output" >&2
        fail 'The test with the new key failed. Nothing was removed. Check the connection and the message above.' ;;
esac
if [ "$code" = 10 ]; then
    step='Create repository'
    run_restic init -q || fail 'Could not create the repository.'
    echo 'Created a new empty restic repository.'
fi

# Keep the upload first. restic exits 0 if it cannot remove its lock. The next check catches it.
step='Save state with the new key'
can_upload_state=true
./bin/backup upload open-tofu || fail 'Could not save the OpenTofu state.'
step='Check repository'
run_restic check -q || fail 'The repository is locked or the check failed. See above.'

if [ "$has_previous_key" = true ]; then
    step='Remove previous backup key'
    apply_with_master_key -var=keep_previous_key=false
fi
trap - EXIT
step='Save final state'
reminder="Commit and push $secrets_file so other checkouts can use the new key."
./bin/backup upload open-tofu || fail "Save the final state with ./bin/backup upload open-tofu.
$reminder"
echo "The new key works. $reminder"
