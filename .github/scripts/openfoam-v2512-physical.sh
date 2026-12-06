#!/usr/bin/env bash
# Keep the previously verified Boussinesq runtime untouched. Add the
# compressible buoyant solver from exactly the same immutable image.
set -euo pipefail
bash .github/scripts/openfoam-v2512.sh
IMAGE='opencfd/openfoam-run@sha256:c00f5e69cb3e8f6b89a28d4768420511cdaebdac31ebbf2fb836ca4d7c572c14'
dir="$RUNNER_TEMP/ipb-openfoam2512"
cat > "$dir/buoyantPimpleFoam" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
exec docker run --rm --network none --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e FOAM_SIGFPE=true \
    -v "$GITHUB_WORKSPACE:$GITHUB_WORKSPACE" -w "$GITHUB_WORKSPACE" \
    'opencfd/openfoam-run@sha256:c00f5e69cb3e8f6b89a28d4768420511cdaebdac31ebbf2fb836ca4d7c572c14' \
    buoyantPimpleFoam "$@"
SH
chmod +x "$dir/buoyantPimpleFoam"
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp "$IMAGE" bash -c 'command -v buoyantPimpleFoam; test "$WM_PROJECT_VERSION" = v2512 || test "$WM_PROJECT_VERSION" = 2512'
