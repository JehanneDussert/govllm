#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2025-2026 Jehanne Dussert <https://www.linkedin.com/in/jehanne-dussert>
# SPDX-License-Identifier: EUPL-1.2
#
# Publishes the images built and tested by .github/workflows/images.yml: the saved files,
# not a new build. Runs in that workflow only.
#
#     bash scripts/publish_images.sh <version> <registry/owner> <folder of the saved images>
#
# The tag <version> covers both processors (<version>-amd64, <version>-arm64). It is never
# replaced. The version tags come last, once every file is in the registry.
set -euo pipefail
version="$1" registry="$2" folder="$3"
images=(evaluation llm-gateway observability front)
archs=(amd64 arm64)

if [ "${GITHUB_ACTIONS:-}" != true ]; then
  echo "This script runs in the workflow images.yml only." >&2
  exit 1
fi

for image in "${images[@]}"; do
  if docker buildx imagetools inspect "$registry/govllm-$image:$version" >/dev/null 2>&1; then
    echo "::error::govllm-$image:$version already exists: use the next version number"
    exit 1
  fi
  for arch in "${archs[@]}"; do
    [ -f "$folder/$image-$arch.tar.gz" ] || { echo "::error::missing $image-$arch"; exit 1; }
  done
done

for image in "${images[@]}"; do
  for arch in "${archs[@]}"; do
    docker load -q -i "$folder/$image-$arch.tar.gz"
    docker tag "govllm-build/$image:$arch" "$registry/govllm-$image:$version-$arch"
    docker push -q "$registry/govllm-$image:$version-$arch"
  done
done

summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
printf '| image | digest |\n|---|---|\n' >> "$summary"
for image in "${images[@]}"; do
  name="$registry/govllm-$image"
  docker buildx imagetools create -t "$name:$version" "${archs[@]/#/$name:$version-}"
  found="$(docker buildx imagetools inspect --raw "$name:$version" |
    jq -r '[.manifests[].platform.architecture] | sort | join(" ")')"
  if [ "$found" != "amd64 arm64" ]; then
    echo "::error::$name:$version holds \"$found\" instead of amd64 and arm64"
    exit 1
  fi
  digest="$(docker buildx imagetools inspect --format '{{json .Manifest}}' "$name:$version" | jq -r .digest)"
  echo "| \`$name:$version\` | \`$digest\` |" | tee -a "$summary"
done
