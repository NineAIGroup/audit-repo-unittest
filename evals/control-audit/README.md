# A1b 對照組完整 audit + 鑑別力結果（NIN-889）

## 方法（門檻預先登記，唔調門檻就結果）

- `thresholds.json`：跑之前登記——grade 由 mutation kill rate 定
  （≥90 Strong / ≥60 Useful with important gaps / ≥25 Weak /
  <25 Decorative），acceptance：弱最少低強兩級、10 植入缺陷最少 8 個
  被報 findings 或逃過 mutation、每對照 false positives ≤1。
- `fixtures/`：由 NIN-888 branch 複製嘅對照 fixtures（correct app +
  weak/strong suites + defects.json），因本 PR 由 main 獨立開 branch、
  888 未 merge；888 merge 後應改為引用 `evals/controls/` 刪副本（follow-up）。
- `run_audit.py`：每 suite baseline ×3 → `scripts/mutation_runner.py`
  逐個注入 D1–D10 → findings = survived mutations → 兩份
  `evidence/{weak,strong}-report.json` 經 `report_pack.py validate` →
  `evidence/comparison.tsv` + `evidence/anchor.sha256`。

## 結果（2026-12-25 真跑，數字可由 evidence 重算）

| metric | weak | strong | threshold | met |
|---|---|---|---|---|
| grade | **Decorative** | **Strong** | 弱 ≥2 級低過強（gap=3） | ✓ |
| kill_rate_pct | 0.0（0/10） | 100.0（10/10） | 預登記 grade bands | — |
| score_indicative /10 | 0.0 | 10.0 | — | — |
| findings | 10 | 0 | — | — |
| planted reported/escaped | 10/10 | — | ≥8/10 | ✓ |
| false positives | 0 | 0 | ≤1 each | ✓ |
| pack validate exit | 0 | 0 | 0 | ✓ |

與 atcp-poc 報告並列：atcp-poc 係真實 suite 嘅 audit 結果；呢度係
對照組鑑別力——同一 audit 方法俾弱 suite Decorative/0.0、強 suite
Strong/10.0，分數差 10.0、grade 差 3 級，證明評級唔係見 suite 就俾高分。

## ⚠️ Limits（重要，唔好過度宣稱）

- **唔係盲跑**：fixtures 同 audit 同一 agent 做，植入清單
  **pending 陳皮／飛比同學確認**（見 NIN-888）。正式結論要清單確認後
  由獨立 session 盲跑重做（follow-up）。
- Mutation set 就係植入清單本身，findings recall 10/10 係
  **by construction**；呢度證明到嘅係 suite guarding 嘅 grade/score
  分離，唔係 auditor 獨立發現缺陷嘅能力。
- Coverage/assertions/duration not_checked（null）；
  `checkpoints: []` legacy result-only，無 formal gate claim。
- Fixtures 副本同 888 重複，888 merge 後要收斂（見上）。
