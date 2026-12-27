# A3a 非 Python framework suite 證明（NIN-886）

## Framework 選擇（理由 + limits）

揀 **Node.js 內置 test runner（`node:test` + `node:assert/strict`）**，唔係
Go test / Jest：

- 執行環境無 Go（`go: command not found`），裝 Go 要改環境，唔係 config-only
  證明嘅一部分；如實標記，唔假裝跑過 Go。
- Jest 要 `npm install` 拉依賴（網絡 + lockfile），重現成本高；`node:test`
  零依賴、Node v24.22.1 內置，同 Go test「零依賴易重現」嘅原意一致。
- Limit：呢個證明涵蓋「非 Python framework + 只改 config」；Jest/Go 專屬
  行為（snapshot、coverage 格式等）未查，唔可以外推。

## 做咗乜（只改 config，唔改工具程式碼）

- `sample/`：`src/cart.js`（B1–B6 行為清單喺檔頭）+ `test/cart.test.js`
  （7 tests；B2 大小寫不敏感故意唔測，預期 M2 survived 成 finding）。
- `audit-config.json`：唯一適配——test command、coverage command、6 個
  mutation（M1–M6）。`run_proof.py` 只填 sandbox/log_dir 絕對路徑，餵俾
  `scripts/mutation_runner.py` 原封不動跑。
- `run_proof.py`：sandbox copy → baseline ×3 → coverage
  （`node --experimental-test-coverage`）→ mutation runner → 由量度數字砌
  `evidence/report.json` → `report_pack.py validate` → negative tamper
  check → 由打包證據重算。
- `evidence/`：`report.json`、`baseline.log`、`coverage.log`、
  `mutation-summary.tsv`（真跑產出，入 repo）。
- `scripts/test_nin886_nonpython_proof.py`：CI 用（唔使 Node），驗證
  evidence validate + 數字重算 + tamper 必 fail。呢個係新增 test 檔，
  工具程式碼（`scripts/*.py` 非 test）無改——`git diff main --stat` 可證。

## Claim–evidence（2026-12-25 實跑）

```
$ python3 evals/nonpython-node/run_proof.py   # exit 0
baseline 1..3: exit=0 counts={'tests': 7, 'pass': 7, 'fail': 0, 'skipped': 0}
coverage: exit=0 rows=[('cart.js', 100.0)]
M1 KILLED / M2 SURVIVED / M3 KILLED / M4 KILLED / M5 KILLED / M6 KILLED
report_pack validate: exit=0
VALID: 7 passed, 0 skipped, coverage 100.0, mutations killed 5 of 6
negative (tampered killed+1) validate: exit=1
recompute ok: killed=5 survived=1 tests_passed=7 coverage_pct=100.0
PROOF OK
```

- Acceptance：有效 pack validate exit 0 ✓；報告數字（7 passed、5/6 killed、
  coverage 100.0）可由 `evidence/mutation-summary.tsv` + `baseline.log`
  人手重算 ✓（CI test 自動重算）；config 入 repo、工具程式碼無改 ✓。
- Negative：tamper `mutations.killed +1` → validate exit 1 ✓；M2 survived
  證明 audit 捉到真 gap，唔係全綠假象。

## Limits

- node:test ≠ Go/Jest（見上）；coverage 係 Node experimental line %，
  statement 數 not_checked（report 內 null，唔捏造）。
- Mutation 樣本 6 個手揀 break，唔窮盡；assertions 數、duration 未量度
  （not_checked）。
- `checkpoints: []` legacy result-only report，無 formal gate claim；
  獨立 review 靠 PR review。
- Coverage log 內檔名係 Node 顯示嘅 basename（`cart.js`），路徑對應
  `sample/src/cart.js`。
