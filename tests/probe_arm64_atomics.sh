#!/usr/bin/env bash
# Preflight the exact C99 atomic checks used by the pinned dav1d Meson build.
# Also exercise the C11 stdatomic API as a separate stronger capability check.

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
failed=0

cat > "$tmpdir/stdatomic-header.c" <<'EOF'
#include <stdatomic.h>
int main(void) { return 0; }
EOF

cat > "$tmpdir/stdatomic-api.c" <<'EOF'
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
    required="$2"
    if ! command -v "$compiler" >/dev/null 2>&1; then
        printf '\n[%s] not found\n' "$compiler"
        if [ "$required" = "yes" ]; then
            failed=1
        fi
        return
    fi

    resolved="$(command -v "$compiler")"
    printf '\n=== compiler: %s (%s) ===\n' "$compiler" "$resolved"
    readlink -f "$resolved" || true
    "$compiler" --version 2>&1 | head -n 2

    for language_standard in c99 c11 gnu17; do
        for test_source in stdatomic-header gcc-atomics; do
            source="$tmpdir/$test_source.c"
            output="$tmpdir/$compiler-$language_standard-$test_source.o"
            error="$tmpdir/$compiler-$language_standard-$test_source.err"
            if "$compiler" "-std=$language_standard" -march=armv8.2-a -mtune=cortex-x3 \
                -O2 -fwrapv -fno-strict-aliasing -ffunction-sections -fdata-sections \
                -fno-omit-frame-pointer -D_GNU_SOURCE \
                -Werror=implicit-function-declaration -Werror=unknown-warning-option \
                -Werror=unused-command-line-argument -Werror=ignored-optimization-argument \
                -c "$source" -o "$output" 2>"$error"; then
                printf '%s (%s): PASS\n' "$test_source" "$language_standard"
            else
                status=$?
                printf '%s (%s): FAIL (exit %s)\n' "$test_source" "$language_standard" "$status"
                sed -n '1,100p' "$error"
                if [ "$required" = "yes" ] && [ "$language_standard" = "c99" ]; then
                    failed=1
                fi
            fi
        done
    done

    for language_standard in c11 gnu17; do
        source="$tmpdir/stdatomic-api.c"
        output="$tmpdir/$compiler-$language_standard-stdatomic-api.o"
        error="$tmpdir/$compiler-$language_standard-stdatomic-api.err"
        if "$compiler" "-std=$language_standard" -march=armv8.2-a -mtune=cortex-x3 \
            -O2 -fwrapv -fno-strict-aliasing -ffunction-sections -fdata-sections \
            -fno-omit-frame-pointer -D_GNU_SOURCE \
            -Werror=implicit-function-declaration -Werror=unknown-warning-option \
            -Werror=unused-command-line-argument -Werror=ignored-optimization-argument \
            -c "$source" -o "$output" 2>"$error"; then
            printf 'stdatomic-api (%s): PASS\n' "$language_standard"
        else
            status=$?
            printf 'stdatomic-api (%s): FAIL (exit %s)\n' "$language_standard" "$status"
            sed -n '1,100p' "$error"
            if [ "$required" = "yes" ]; then
                failed=1
            fi
        fi
    done
}

printf '=== ARM64 SDK atomic compiler preflight ===\n'
printf 'machine: '; uname -m
printf 'CC env: %s\n' "${CC-<unset>}"
printf 'CFLAGS env: %s\n' "${CFLAGS-<unset>}"

probe_compiler aarch64-linux-gnu-gcc yes
probe_compiler cc no
probe_compiler clang no

if command -v aarch64-linux-gnu-gcc >/dev/null 2>&1; then
    printf '\n=== target compiler include search ===\n'
    printf '' | aarch64-linux-gnu-gcc -std=c99 -march=armv8.2-a -mtune=cortex-x3 -E -v -x c - >/dev/null 2>&1
    printf 'resource directory: '
    aarch64-linux-gnu-gcc -print-resource-dir 2>&1 || true
fi

if [ "$failed" -ne 0 ]; then
    printf '\nRequired AArch64 C99 atomic capability check failed.\n' >&2
    exit 1
fi
