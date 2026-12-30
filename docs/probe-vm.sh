#!/bin/bash
# probe-vm.sh: on the check machine, beside the running kernels: con-ron of v4.37.0-rc2 on prefixes of the solution export
# (a prefix of an export is a valid export), to find the size at which it declines ("arena: expr constructor at capacity").
# Not a check of the proofs: only a measurement of con-ron's size limit.
W=$HOME/work; S=$W/x/Results-solution.ndjson; P=$W/probe; mkdir -p $P; B=$HOME/.elan/toolchains/leanprover--lean4---v4.37.0-rc2/bin/con-ron
for n in 857000000 1285000000 428000000 1071000000 643000000; do
  head -n $n $S > $P/prefix.ndjson
  ( /usr/bin/time -v $W/inputs/sb.sh $P $B --jobs=32 $P/prefix.ndjson ) > $P/out-$n.txt 2>&1; rc=$?
  echo "$(date -u +%FT%TZ) $n lines ($(stat -c %s $P/prefix.ndjson) bytes): exit $rc: $(grep -E 'declined|accepted|rejected' $P/out-$n.txt | head -1 | cut -c1-150); peak $(awk '/Maximum resident/ {print int($NF/1048576)}' $P/out-$n.txt) GB" >> $P/results.txt
done; rm -f $P/prefix.ndjson; touch $P/PROBE-DONE
