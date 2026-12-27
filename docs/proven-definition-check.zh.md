# 「工具算證明了」定義核對（NIN-895，NIN-903 更新）

Snapshot：main `f946c90`（2026-12-25）。這是對照
02-actionable-recommendations 結尾定義的一次定點核對。
**引用本檔前必須逐項重新核實** — 證據落實後狀態會變。
無證據無主張：沒有所需證據的項目不寫達成。
NIN-903 只是措辭更新（A1b 已 merge，見下）；結論不變。

## 結論

**NOT MET — 尚未證明。** 準確描述仍然是：**在一個
Python/pytest repo 上 POC 已證明有用；可靠性與通用性測試中**
— 通用性證據已部分補上（A3），鑑別力與操作者獨立性仍未完成。
A1b merge 不改變結論：其結果仍然 provisional（見 A1 行）。

## 核對表

| 定義項目 | Snapshot 狀態 | 證據 |
|---|---|---|
| A1 對照正確分開弱/強 | 未達成（provisional） | 弱/強對照組連 10 個植入缺陷已 merge（PR #17，植入清單仍待 Human 確認）；鑑別力 audit A1b 已 merge（PR #21，merge `b8229ee`，2026-12-24），但結果明示 provisional — merge 不等於證明。在 rubric 凍結、植入清單經 Human 確認、A1 重跑之前，不計入本行達成（見下方次序） |
| A2 盲跑在容差內 | 未達成 | 協議 + freeze/diff harness 已 merge（PR #16，`docs/a2-blind-rerun-protocol.md`）；第二操作者未指派，未跑、無 freeze anchor、無 diff |
| A3 兩個非 pytest suite 只改 config | 兩個證明 suite 已達成 | node:test 證明已 merge（PR #15，`evals/nonpython-node/`）；無 framework script harness 證明已 merge（PR #18，`evals/script-harness/`）。範圍只限這兩種形狀，不是「任何 framework」 |
| A6 negative tests 全綠 | 已達成 | Negative/golden tests + CI + coverage gate 已 merge（PR #13）；main `0cd7727` CI completed success |
| 每次交貨有 A8-L1 anchor | 部分 | Anchor 工具已 merge（PR #20，`docs/anchor-l1.md`、`scripts/anchor.py`）；「每次交貨都有 anchor」是實務主張，尚無交付記錄證明 |
| 最近 5 次執行零靜默流程偏差 | 未達成／無證據 | Repo 內尚無記錄 gate/偏差狀態的 delivery/run log；沒有記錄不等於零偏差。Streak 定義見下；由 log 開始日計，不可回填 |

## 自 01 評估（2026-12-24）以來的變化

- 工具身份釘入 bundle（A7，PR #12）、auditctl preflight
  （A4a，PR #14）、negative tests + CI（A6，PR #13）：01 中
  「工具本身沒有 test」已過時。
- A8-L1 外部 anchor 已存在（PR #20）：防偽能力達 L1，仍未到
  L2（無可信時間戳/簽名）。
- A3 證明（PR #15、#18）將通用性缺口收窄為「兩種非 pytest
  形狀已證明」，未完全關閉。
- A1b 鑑別力 audit 已 merge（PR #21）但 provisional：merge 前
  的舊措辭已過時，而 merge 本身不關閉鑑別力缺口。
- 01 仍未解決：鑑別力證明（凍結 rubric + Human 確認植入清單
  下重跑 A1）、操作者獨立性（A2 實跑）、分數校準（A9 rubric
  草案 PR #19，待 Human 批准 — 未凍結）、checklist 語意真偽。

## 改口證據次序

以下證據必須**按次序**落實，結論才可由 NOT MET 改口；
前一步缺失，後面的不計數：

1. **凍結 rubric。** A9 分數 rubric（PR #19 草案）須經 Human
   批准並凍結，之後的重跑才計數；不可看完結果再調門檻。
2. **Human 確認植入缺陷清單，然後重跑 A1。** 在凍結 rubric 下
   重跑弱/強對照，達 A1 容差。Provisional 的 A1b 結果由這次
   重跑取代，不可追溯升級。
3. **A2 盲跑。** 指派第二操作者，對第一次執行盲跑；發佈
   freeze anchor + 分類 diff 達容差（或如實發佈 FAIL）。
4. **Delivery/run log + L1 anchor。** 每次交貨有 A8-L1 anchor，
   log 記錄每次的 anchor 收據與 gate/偏差狀態。
5. **Streak：連續 5 次零靜默偏差**（定義見下）。屆時才 en+zh
   同步更新本檔與 README。

A8-L2（可信時間戳/簽名）**不擋主線**：上述要求是 L1 anchor；
L2 是另一條加固路線。

### Streak 定義（第 5 步）

- 只有**真 audit** 才入數計入 5 次；對照、合成、示範或測試
  執行不計。
- **已披露**偏差不中斷 streak，但須記入 log 並計入偏差率，
  偏差率須與 streak 一併報告。
- **靜默**偏差（事後才發現、當時未披露）中斷 streak，重新計數。
- 由 **log 開始日**計；log 存在之前的執行不可回填入 streak。
