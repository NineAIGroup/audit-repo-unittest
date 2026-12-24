# 植入缺陷清單（A1a，NIN-888）— ⏳ PENDING Human 確認

> **狀態：未定版。** 呢份清單由實作 agent 草擬，**未經陳皮／飛比同學
> 確認**。按 issue 要求，唔可以自己定完自己考自己：請米米同學轉交
> 陳皮／飛比同學確認（缺陷選擇是否代表性、弱 suite 是否夠「睇落合理」、
> 有無要增刪）後先算定版，A1b（NIN-889）嘅鑑別力結果先可以當正式
> ground truth。確認前，`defects.json` 嘅 `status` 保持
> `PENDING_HUMAN_CONFIRMATION`。

兩 suite 同一 app 接口（`correct/app.py` vs `defective/app.py` 只差
以下 10 處，`diff` 可證）；弱 suite 斷言薄弱但睇落合理，強 suite
逐行為 exact 斷言。

| ID | 行為 | 植入缺陷 | 弱 suite 為何漏 | 強 suite 點捉 |
|---|---|---|---|---|
| D1 | B1 token 驗證 | auth bypass：空 token 都通過 | 只測正確 token | 測空/None/錯 token 必 False |
| D2 | B2 create_user 錯誤碼 | invalid email 回 200 非 400 | 只驗 body 係 dict | 驗 201/400 exact |
| D3 | B3 未知貨幣 | 靜默 fallback 回 USD rate | 只測 EUR > 0 | 未知貨幣必 raise KeyError |
| D4 | B4 cache TTL | 過時 cache 仍回傳 | 只測未過期讀取 | 過期必 None |
| D5 | B5 別名解析 | 缺失別名 `usr`→`user` | 只驗回傳係 str | 驗 usr/cfg/other exact |
| D6 | B6 分頁 | off-by-one，每頁跳首項 | 只驗長度 ≤ size | 驗每頁 exact 內容 |
| D7 | B7 金額捨入 | truncates 代替 half-up | 只驗回傳係 float | 驗 1.005→1.01 等 exact |
| D8 | B8 刪除權限 | viewer 都可 delete | 只測 admin 可刪 | 驗 viewer/editor/None 必 False |
| D9 | B9 token 到期 | exp 當刻仍有效 | 只測未到期 | 驗 now==exp 必 False |
| D10 | B10 名稱排序 | 降序代替升序 | 只驗元素集合相同 | 驗 exact 升序 |

Probe 證據：`evidence/probe-results.tsv`（`python3 evals/controls/probe.py`
真跑：弱漏 10/10、強捉 10/10、兩 suite 喺 correct app 全 PASS、弱喺
全缺陷 app 仍 PASS）。
