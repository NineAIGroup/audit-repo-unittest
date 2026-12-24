# 「工具算證明了」定義核對（NIN-895）

Snapshot：main `0cd7727`（2026-12-25）。這是對照
02-actionable-recommendations 結尾定義的一次定點核對。
**引用本檔前必須逐項重新核實** — snapshot 時多項仍在 open PR，
merge 後狀態會變。無證據無主張：沒有 merged 證據的項目不寫達成。

## 結論

**尚未證明。** 準確描述仍然是：**在一個 Python/pytest repo 上
POC 已證明有用；可靠性與通用性測試中** — 通用性證據已部分補上
（A3），鑑別力與操作者獨立性仍未完成。

## 核對表

| 定義項目 | Snapshot 狀態 | 證據 |
|---|---|---|
| A1 對照正確分開弱/強 | 未達成（進行中） | 弱/強對照組連 10 個植入缺陷已 merge（PR #17，植入清單待 Human 確認）；鑑別力 audit A1b 仍在 open PR（#21、#26），未入 main |
| A2 盲跑在容差內 | 未達成 | 協議 + freeze/diff harness 已 merge（PR #16，`docs/a2-blind-rerun-protocol.md`）；第二操作者未指派，未跑、無 freeze anchor、無 diff |
| A3 兩個非 pytest suite 只改 config | 兩個證明 suite 已達成 | node:test 證明已 merge（PR #15，`evals/nonpython-node/`）；無 framework script harness 證明已 merge（PR #18，`evals/script-harness/`）。範圍只限這兩種形狀，不是「任何 framework」 |
| A6 negative tests 全綠 | 已達成 | Negative/golden tests + CI + coverage gate 已 merge（PR #13）；main `0cd7727` CI completed success |
| 每次交貨有 A8-L1 anchor | 部分 | Anchor 工具已 merge（PR #20，`docs/anchor-l1.md`、`scripts/anchor.py`）；「每次交貨都有 anchor」是實務主張，尚無交付記錄證明 |
| 最近 5 次執行零靜默流程偏差 | 未達成／無證據 | Repo 內沒有記錄最近 5 次執行 gate/偏差狀態的 run log；沒有記錄不等於零偏差 |

## 自 01 評估（2026-12-24）以來的變化

- 工具身份釘入 bundle（A7，PR #12）、auditctl preflight
  （A4a，PR #14）、negative tests + CI（A6，PR #13）：01 中
  「工具本身沒有 test」已過時。
- A8-L1 外部 anchor 已存在（PR #20）：防偽能力達 L1，仍未到
  L2（無可信時間戳/簽名）。
- A3 證明（PR #15、#18）將通用性缺口收窄為「兩種非 pytest
  形狀已證明」，未完全關閉。
- 01 仍未解決：鑑別力（A1b）、操作者獨立性（A2 實跑）、
  分數校準（A9 草案，待 Human 批准）、checklist 語意真偽。

## 要關閉這個定義

1. Merge A1b，弱/強分開達 A1 容差，植入清單經 Human 確認。
2. 指派第二操作者實跑 A2；發佈 freeze anchor + 分類 diff
   達容差（或如實發佈 FAIL）。
3. 建立交付/執行記錄（每次 anchor 收據 + gate/偏差狀態），
   直到連續 5 次零靜默偏差；然後 en+zh 同步更新本檔與 README。
