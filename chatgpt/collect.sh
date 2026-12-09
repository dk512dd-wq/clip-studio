#!/bin/bash
# Legt per device_stage_files geholte ChatGPT-Bilder (<id>__<key>.png) ins Repo und pusht.
# Aufruf im Repo-Ordner: bash chatgpt/collect.sh [Ordner mit den Bildern]
SRC="${1:-/mnt/user-data/uploads/Downloads}"
git pull -q --rebase origin gta-engine
n=0
for f in "$SRC"/*__*.png; do
  [ -e "$f" ] || continue
  b=$(basename "$f" .png); vid=${b%%__*}; key=${b#*__}
  mkdir -p "out/$vid/stills"
  if ! cmp -s "$f" "out/$vid/stills/$key.png"; then cp "$f" "out/$vid/stills/$key.png"; n=$((n+1)); fi
done
git add out && git commit -qm "ChatGPT-Bilder" && git push -q origin gta-engine
echo "neu: $n"
