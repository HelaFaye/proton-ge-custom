#!/usr/bin/env bash
# Diagnose ARM64 Steam Runtime compiler support for C11 stdatomic and __atomic builtins.
# This script is diagnostic only: a failed probe is reported but does not mask
# the original package-build failure or fail the CI job.

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

cat > "$tmpdir/stdatomic.c" <<'EOF'
#include <stdatomic.h>
int main(void) {
    _Atomic unsigned value = 0;
    return (int)atomic_fetch_add_explicit(&value, 1, memory_order_seq_cst);
}
EOF

cat > "$tmpdir/gcc-atomics.c" <<'EOF'
int main(void) {
    int value = 0;
    return __atomic_fetch_add(&value, 1, __ATOMIC_SEQ_CST);
}
EOF

probe_compiler() {
    compiler="$1"
    command -v "$compiler" >/dev/null 2>&1 || {
        printf '\n[%s] not found\n' "$compiler"
        return
    }

    resolved="$(command -v "$compiler")"
    printf '\n=== compiler: %s (%s) ===\n' "$compiler" "$resolved"
    readlink -f "$resolved" || true
    "$compiler" --version 2>&1 | head -n 2

    for test_source in stdatomic gcc-atomics; do
        source="$tmpdir/$test_source.c"
        output="$tmpdir/$compiler-$test_source.o"
        error="$tmpdir/$compiler-$test_source.err"
        if "$compiler" -std=gnu17 -march=armv8.2-a -mtune=cortex-x3 -c "$source" -o "$output" 2>"$error"; then
            printf '%s: PASS\n' "$test_source"
        else
            status=$?
            printf '%s: FAIL (exit %s)\n' "$test_source" "$status"
            sed -n '1,100p' "$error"
        fi
    done
}

printf '=== ARM64 SDK atomic compiler diagnostics ===\n'
printf 'machine: '; uname -m
printf 'CC env: %s\n' "${CC-<unset>}"
printf 'CFLAGS env: %s\n' "${CFLAGS-<unset>}"

probe_compiler aarch64-linux-gnu-gcc
probe_compiler cc
probe_compiler clang

if command -v aarch64-linux-gnu-gcc >/dev/null 2>&1; then
    printf '\n=== target compiler include search ===\n'
    printf '' | aarch64-linux-gnu-gcc -std=gnu17 -march=armv8.2-a -mtune=cortex-x3 -E -v -x c - >/dev/null 2>&1
    printf 'resource directory: '
    aarch64-linux-gnu-gcc -print-resource-dir 2>&1 || true
fi
