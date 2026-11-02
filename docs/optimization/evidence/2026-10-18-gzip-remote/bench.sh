#!/bin/bash
# Remote-client response compression: wire bytes (identity vs gzip) and the
# loopback-exemption rationale. Requires a running server with a large library:
#   PRIMER_DATA_DIR=... python -m primer3.web --no-browser --host 127.0.0.1 --port 8799
set -u
BASE=${1:-http://127.0.0.1:8799}
for url in "/api/v1/genomes" "/api/v1/genomes?view=summary"; do
  echo "== $url"
  for enc in identity gzip; do
    for i in 1 2 3; do
      if [ "$enc" = "identity" ]; then
        curl -s -o /dev/null -H 'Accept-Encoding: identity' -w "identity %{size_download} %{time_total}\n" "$BASE$url"
      else
        curl -s -o /dev/null --compressed -w "gzip %{size_download} %{time_total}\n" "$BASE$url"
      fi
      sleep 2.5
    done
  done
done
