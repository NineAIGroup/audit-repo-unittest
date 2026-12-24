# A1a 弱/強對照組（NIN-888）

## 結構（兩 suite 形狀可比：同 app 接口）

- `correct/app.py` — 正確版，B1–B10 行為清單喺檔頭。
- `defective/app.py` — 同一接口，植入 10 個缺陷（同 correct 只差 10 處）。
- `weak/test_app.py` — 睇落合理但斷言薄弱（11 tests，全缺陷 app 仍全 PASS）。
- `strong/test_app.py` — 逐行為 exact 斷言（10 tests，任一缺陷即 FAIL）。
- `defects.json` — 機讀植入清單（old/new 逐個可單獨套用做 probe variant），
  `status: PENDING_HUMAN_CONFIRMATION`。
- `planted-defects.md` — 人讀清單，**pending 陳皮／飛比同學確認，唔自行代批**。
- `probe.py` + `evidence/probe-results.tsv` — 真跑 probe 證據。
- `scripts/test_nin888_controls.py` — CI 重跑 probe（唔淨係信 TSV）。

## Claim–evidence（2026-12-25 實跑）

```
$ python3 evals/controls/probe.py   # exit 0
correct-app weak PASS / strong PASS
defective-app(all10) weak PASS / strong FAIL
D1..D10 weak PASS（漏）/ strong FAIL（捉）  ×10
weak missed 10/10 defects; strong caught 10/10
PROBE OK
```

逐缺陷 × 弱/強結果表見 `evidence/probe-results.tsv`（24 行全 OK）。

## Acceptance 對照

- 10 個植入缺陷逐個有 probe 證明缺陷真存在（弱捉唔到、強捉到）✓
- 兩 suite 形狀可比（同 app 接口、同行為清單）✓
- 植入清單交確認：⏳ **pending Human（陳皮／飛比同學）確認**，未定版

## Limits

缺陷係手揀嘅 10 類常見問題，代表性未經 Human 確認；弱/強差距係設計
出嚟嘅對照（control），唔係自然 suite 嘅抽樣；A1b 鑑別力結論要等
清單確認 + 盲跑先算正式。
