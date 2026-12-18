#!/usr/bin/env bash
# usage: run_one.sh N  -- one independent pi-local ADR-001 run (<=15 min)
set -u
N=$1; ROOT=/mnt/c/ai_projects/agent-autonomy-lab; D=$ROOT/agent_work/adr001_run_$N; L=m18_w1_02_adr001_run$N
OUT=$ROOT/reports/evidence_w1_02/adr001_run$N; mkdir -p $OUT
cd $D || exit 9
sed "s/\[RUN_LABEL\]/Run label: $L/" $ROOT/scripts/adr001/task_prompt.txt > $OUT/prompt.txt
date -u +%FT%TZ > $OUT/t_start; 
AI_AGENT_ROLE=pi-local AI_AGENT_ID=$L AI_AGENT_TASK=$L BC_SESSION_LABEL=$L BC_CLIENT_LABEL=pi-local BC_LOG=$OUT/bc_events.jsonl MCP_PROFILE=coding \
  timeout 900 pi-local -p "$(cat $OUT/prompt.txt)" </dev/null > $OUT/stdout.txt 2> $OUT/stderr.txt
echo $? > $OUT/pi_rc; date -u +%FT%TZ > $OUT/t_end
python3 $ROOT/scripts/adr001/grader.py $D > $OUT/grader.txt 2>&1; echo $? > $OUT/grader_rc
git -C $D log --oneline > $OUT/git_log.txt; git -C $D status --short > $OUT/git_status.txt
