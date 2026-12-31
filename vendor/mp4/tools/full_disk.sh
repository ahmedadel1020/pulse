#!/bin/bash
# Runs `bbmp4 pack --in-place` on 41 disks that are nearly full: 0 to 40 free blocks on ext4, and
# 0 to 2400 on XFS, which keeps a part of them back. Usage: full_disk.sh BBMP4 WORK_DIR FILE ext4|xfs
# Either the headers are in front afterwards, or the file has every byte as before and no note is left.
set -eu
tool=$1 work=$2 file=$3 kind=$4
mkdir -p "$work/mnt.$kind"; cd "$work"
rm -f "disk.$kind"; truncate -s $([ "$kind" = xfs ] && echo 320M || echo 64M) "disk.$kind"; mkfs.$kind -q "disk.$kind"
sudo mount -o loop "disk.$kind" "mnt.$kind"; trap 'cd "$work"; sudo umount "mnt.$kind"; rm -f "disk.$kind"' EXIT
sudo chown "$USER" "mnt.$kind"; cd "mnt.$kind"
old=$(md5sum < "$file"); cp "$file" good.mp4; "$tool" pack good.mp4 --in-place 2> /dev/null; new=$(md5sum < good.mp4); rm good.mp4
done=0 back=0 bad=0 step=$([ "$kind" = xfs ] && echo 60 || echo 1)
for free in $(seq 0 40); do
  rm -f a.mp4 fill room; cp "$file" a.mp4; sync
  # A reserve file is made, the rest of the disk filled up, and the reserve given free again.
  [ "$free" = 0 ] || fallocate -l $((free * step * 4096)) room
  dd if=/dev/zero of=fill bs=64k 2> /dev/null || true; dd if=/dev/zero of=fill bs=4k oflag=append conv=notrunc 2> /dev/null || true
  rm -f room; sync
  code=0; "$tool" pack a.mp4 --in-place 2> "$work/message.$kind" || code=$?
  now=$(md5sum < a.mp4)
  if [ "$code" = 0 ] && [ "$now" = "$new" ]; then done=$((done + 1)); elif [ "$code" = 1 ] && [ "$now" = "$old" ] && ! ls | grep -q bbmp4-pack; then back=$((back + 1)); else bad=$((bad + 1)); echo "BAD with $((free * step)) blocks: exit $code $(cat "$work/message.$kind") $(ls)"; fi
done
echo "$kind: 41 disks, $done done, $back left as they were, $bad bad"
[ "$bad" = 0 ]
