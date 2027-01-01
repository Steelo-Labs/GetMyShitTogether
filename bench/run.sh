# run.sh PART OF: every line of bench/list.txt that is in this part: name address commit what
mkdir -p out work; export PYTHONUTF8=1
one() {
  n=$1 u=$2 c=$3 w=$4; [ "$w" = tries ] && mkdir -p t/work t/home && ln -sfn $PWD/bench t/bench && ln -sfn $PWD/out t/out && cd t
  if [ "$w" = debt ] || [ "$w" = others ] || [ "$w" = score ] || [ "$w" = same ]; then
    git init -q work/$n && git -C work/$n fetch -q --depth 1 "$u" "$c" && git -C work/$n checkout -q FETCH_HEAD || exit 1
  else
    git clone -q "$u" work/$n && git -C work/$n checkout -q "$c" || exit 1
  fi
  if [ "$w" = others ]; then
    r=$PWD/others/bin o=$PWD/out; export DO_NOT_TRACK=1 NO_COLOR=1; cd work/$n
    for t in vulture deadcode; do timeout 600 $r/$t . > $o/${t}_$n.txt 2> $o/${t}_$n.err; echo "$n $t $?" | tee -a $o/others_$n.log; done
    timeout 600 $r/skylos . --json --no-upload > $o/skylos_$n.json 2> $o/skylos_$n.err; echo "$n skylos $?" | tee -a $o/others_$n.log
    exit
  fi
  GMST_HOME=$PWD/home/$n timeout 1500 python bench/$w.py work/$n out/${w}_$n.json > out/${w}_$n.log 2>&1; echo "$n $w $?"
}
export -f one
grep -q " others$" bench/list.txt && python -m venv others && others/bin/pip install -q vulture==2.16 deadcode==2.7.0 skylos==5.13.0
awk -v p=$1 -v o=$2 'NF && NR % o == p' bench/list.txt | xargs -P 1 -L 1 bash -c 'one "$@"' _
