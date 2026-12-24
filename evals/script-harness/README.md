# A3b 無 framework script harness 證明（NIN-887）

## 做咗乜（generic adapter，只改 config）

- `sample/app.py`：B1–B5 行為（slugify / clamp / parse_port / initials）。
- `sample/run_checks.py`：無 test framework——只有打印 `PASS:`/`FAIL:` 行
  + exit code（0 全 pass / 1 有 fail），9 個 checks。B2 內部標點故意唔測，
  預期 M2 survived 成 finding。
- `audit-config.json`：唯一適配（command `python3 run_checks.py` + M1–M6
  mutations）；`run_proof.py` 只填 sandbox/log_dir，餵
  `scripts/mutation_runner.py` 原封不動跑，工具程式碼無改。
- `evidence/`：真跑產出 `report.json` / `baseline.log` /
  `mutation-summary.tsv`。
- `scripts/test_nin887_script_harness_proof.py`：CI 驗證 evidence
  validate + 重算 + not_checked 誠實標記 + harness 無 framework import。

## 量度唔到嘅維度（誠實標 not_checked/low，唔捏造）

| 維度 | 狀態 | 理由 |
|---|---|---|
| Coverage | `not_checked`，`coverage_pct: null` | harness 無 coverage hook |
| Assertions 數 | `not_checked`（null） | checks 係打印比較，唔係 assertion 計數 |
| Duration | `not_checked`（null） | 無 per-check 計時 |
| Test quality | low confidence | PASS/FAIL 行只顯示結果，唔顯示斷言強度 |
| Baseline / mutation kill rate | 量度到 | exit code + 打印行數 + summary.tsv |

## Claim–evidence（2026-12-25 實跑）

```
$ python3 evals/script-harness/run_proof.py   # exit 0
baseline 1..3: exit=0 counts={'tests': 9, 'pass': 9, 'fail': 0, 'skipped': 0}
M1 KILLED / M2 SURVIVED / M3 KILLED / M4 KILLED / M5 KILLED / M6 KILLED
report_pack validate: exit=0
VALID: 9 passed, 0 skipped, coverage None, mutations killed 5 of 6
negative (tampered killed+1) validate: exit=1
recompute ok: killed=5 survived=1 tests_passed=9 coverage_pct=None
PROOF OK
```

- Acceptance：有效 pack validate exit 0 ✓；量度唔到維度標 not_checked ✓；
  數字（9 passed、5/6 killed）可由打包證據重算 ✓。
- Negative：tamper `killed +1` → validate exit 1；M2 survived 證明捉到真 gap。

## Limits

Mutation 樣本 6 個手揀；harness 嘅 FAIL 行靠 mutation runner 嘅
FAIL marker 判定 KILLED（generic adapter 前提：harness 要打印可辨識
失敗行，否則會判 INFRA-ERROR 而唔係 KILLED——呢個前提要寫明俾使用者）；
`checkpoints: []` legacy result-only，無 formal gate claim。
