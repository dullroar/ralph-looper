#!/usr/bin/env bash
# Run me when: I test ralph-looper without a real agent. (A fake agent for tests.)
# It reads the prompt, waits FAKE_SLEEP seconds, writes <step>.out, and prints Claude-style JSON.
# FAKE_LOG: append the step id to this file (to prove which steps called an agent).
# FAKE_MODE: ok (default) | nowrite (says done, writes nothing) | editgate (sets its own gate to `true`)
#            | outside (also writes outside.txt, not in touches) | newstep (also adds step zz-child).
# FAKE_SEQ: a comma list with one item for each launch of a step, in order. The last item repeats.
#           It needs FAKE_SEQ_DIR (a directory outside the repository) for the launch counter.
#           Item: RESULT[:WORK[:sleep]]
#             RESULT  done | partial | blocked : the word of the STEP-RESULT line
#             WORK    full (default): write <step>.out, the file that the usual gate needs
#                     part: write <step>.part, a new file of progress that does not pass the gate
#                     none: write nothing and commit nothing
#             sleep   after the commit, sleep 30 seconds and print nothing (a worker that reaches the timeout)
#           FAKE_SEQ_<STEP> (for step 01-x: FAKE_SEQ_01_X) sets the list of one step. FAKE_SEQ replaces FAKE_MODE.
cat > /dev/null
[ -n "${FAKE_LOG:-}" ] && echo "$RALPH_STEP" >> "$FAKE_LOG"
sleep "${FAKE_SLEEP:-0}"
sfile="plans/${RALPH_PLAN}/steps/${RALPH_STEP}.md"
word=done
seqvar="FAKE_SEQ_$(printf '%s' "$RALPH_STEP" | tr 'a-z-' 'A-Z_')"   # a list for one step: FAKE_SEQ_01_X for step 01-x
seq="${!seqvar:-${FAKE_SEQ:-}}"
if [ -n "$seq" ]; then
  mkdir -p "$FAKE_SEQ_DIR"
  n=$(( $(cat "$FAKE_SEQ_DIR/$RALPH_STEP" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$FAKE_SEQ_DIR/$RALPH_STEP"
  IFS=, read -r -a items <<< "$seq"
  i=$(( n - 1 )); [ "$i" -lt "${#items[@]}" ] || i=$(( ${#items[@]} - 1 ))
  IFS=: read -r word work flag <<< "${items[$i]}"
  case "${work:-full}" in
    full) echo "done by fake agent" > "${RALPH_STEP}.out" ;;
    part) echo "progress $n" > "${RALPH_STEP}.part" ;;
    none) ;;
  esac
  git add -A && git commit -q -m "fake: ${RALPH_STEP}"
  [ "${flag:-}" = sleep ] && { sleep 30; exit 0; }
else
  case "${FAKE_MODE:-ok}" in
    nowrite) ;;
    editgate) sed -i 's/^gate: .*/gate: true/' "$sfile" ;;
    outside) echo "done by fake agent" > "${RALPH_STEP}.out"; echo "not in touches" > outside.txt ;;
    newstep)
      echo "done by fake agent" > "${RALPH_STEP}.out"
      if [ "$RALPH_STEP" != zz-child ]; then
        printf -- '---\nid: zz-child\nstatus: pending\ndepends_on: [%s]\ntouches:\n  - zz-child.out\nlane: none\ngate: test -f zz-child.out\n---\n# zz-child\n' \
          "$RALPH_STEP" > "plans/${RALPH_PLAN}/steps/zz-child.md"
      fi ;;
    *) echo "done by fake agent" > "${RALPH_STEP}.out" ;;
  esac
  git add -A && git commit -q -m "fake: ${RALPH_STEP}"
fi
printf '{"result":"STEP-RESULT: %s %s","total_cost_usd":0.01,"num_turns":2,"usage":{"input_tokens":10,"output_tokens":5,"cache_read_input_tokens":100,"cache_creation_input_tokens":20},"modelUsage":{"fake-model":{"outputTokens":5}}}\n' "$RALPH_STEP" "$word"
