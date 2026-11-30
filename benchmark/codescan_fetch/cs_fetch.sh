#!/bin/bash
# Fetch the Python and JavaScript byte spans of codescan.zip with 4 range requests each.
URL="https://zenodo.org/api/records/10939237/files/codescan.zip/content"
read_span() { python -I -c "import json;s=json.load(open(\"ranges.json\"))[\"spans\"][\"$1\"];print(s[0],s[1])"; }
for LANG in Python JavaScript; do
  read A B < <(read_span $LANG)
  STEP=$(( (B - A) / 4 + 1 ))
  for k in 0 1 2 3; do
    S=$(( A + k * STEP )); E=$(( S + STEP - 1 )); [ $E -gt $B ] && E=$B
    curl -s -L --retry 5 --retry-delay 10 -r $S-$E -o span_${LANG}_$k.part "$URL" &
  done
done
wait
for LANG in Python JavaScript; do cat span_${LANG}_0.part span_${LANG}_1.part span_${LANG}_2.part span_${LANG}_3.part > span_${LANG}.bin; done
ls -la span_*.bin
echo fetched
