#!/usr/bin/env bash
# Official immutable amd64 runtime image. Host Python handles case files;
# CFD tools run in the container with only the workspace mounted.
set -euo pipefail
IMAGE='opencfd/openfoam-run@sha256:c00f5e69cb3e8f6b89a28d4768420511cdaebdac31ebbf2fb836ca4d7c572c14'
docker pull "$IMAGE"
mkdir -p "$RUNNER_TEMP/ipb-openfoam2512"
cat > "$RUNNER_TEMP/ipb-openfoam2512/foam-wrapper" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
tool="$(basename "$0")"
case "$tool" in
    checkMesh|gmshToFoam|buoyantBoussinesqPimpleFoam|buoyantBoussinesqSimpleFoam) ;;
    *) echo "Unexpected OpenFOAM command: $tool" >&2; exit 2 ;;
esac
exec docker run --rm --network none --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e FOAM_SIGFPE=true \
    -v "$GITHUB_WORKSPACE:$GITHUB_WORKSPACE" -w "$GITHUB_WORKSPACE" \
    'opencfd/openfoam-run@sha256:c00f5e69cb3e8f6b89a28d4768420511cdaebdac31ebbf2fb836ca4d7c572c14' \
    "$tool" "$@"
SH
chmod +x "$RUNNER_TEMP/ipb-openfoam2512/foam-wrapper"
for name in checkMesh gmshToFoam buoyantBoussinesqPimpleFoam buoyantBoussinesqSimpleFoam; do
    ln -sf foam-wrapper "$RUNNER_TEMP/ipb-openfoam2512/$name"
done
echo "$RUNNER_TEMP/ipb-openfoam2512" >> "$GITHUB_PATH"
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp "$IMAGE" bash -c 'echo "WM_PROJECT_VERSION=$WM_PROJECT_VERSION"; test "$WM_PROJECT_VERSION" = v2512 || test "$WM_PROJECT_VERSION" = 2512; command -v buoyantBoussinesqPimpleFoam; command -v checkMesh; command -v gmshToFoam'
docker image inspect "$IMAGE" --format '{{json .RepoDigests}}'
