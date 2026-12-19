# adpc-muse unit test audit 報告

日期：2026-12-18。對象：`<project-copy>` 副本。方法：pstack（interrogate、tdd、show-me-your-work、unslop）加 OpenSpec lifecycle（verified_change_flow），跟 `AGENT.md` playbook 做。

## Verdict

**有用，但有重要缺口。** 唔係冇 test，唔係做戲。

證據三組：

- 現況：`test/adpc-muse.test.ts` 418 行、18 個 case、95 個 `expect`。Sandbox 連跑三次 `npm test` 全部 18/18，`typecheck` 同 `build` exit 0。每次約 6.4 至 7.0 秒，冇 skip。
- 守唔守得住：12 個 mutation 入面 5 個 killed、7 個 survived。Killed 嘅係核心行為（mapped skip、Rule B Agent-*、自己 comment、assigned 分頁、config 唔覆寫）。Survived 嘅 7 個全部有 prototype test 證明補得返，見下面。
- 完全冇 test 嘅一塊：`hooks/adpc-muse-events.hook.sh` 129 行 bash，負責 pending wake、desired=stopped 唔復活、10 分鐘 throttle、死 watcher 本地復活。Vitest 只收 `test/**/*.test.ts`，hook 零覆蓋。

前提要修正：用戶以為可能冇寫過 unit test。盤點證實有，而且 Rule A／Rule B 寫得認真。真正問題係覆蓋唔平均。Poll 主路守得好，邊界同復活路徑守得弱。

## 邊界同隔離

- 原 repo 冇改。開工前同完工後各做一次 hash manifest，32 個檔（排除 `.git`、`node_modules`、`dist`），`diff` 無分別。證據：`evidence/original-manifest-before.txt`、`evidence/original-manifest-after.txt`。
- 所有 run 喺 `sandbox/` 副本。冇 commit、push、PR、GitHub／Linear 寫入，冇掂真 watcher、`~/.adpc-muse`、systemd、hooks。
- 行之前查咗隔離。Test 用 `mkdtempSync` 開臨時 home（`test/adpc-muse.test.ts:68`），config 指向 fake-linear fixture（`:49-64`），systemd 目錄指向臨時 home。CLI 只喺 `systemdSystemDir` 等於 `/etc/systemd/system` 先叫 systemctl（`src/cli.ts:19-25`）。Run 時再將 `HOME`、`TMPDIR`、`ADPC_MUSE_HOME` 指去實驗資料夾，清走 `ADPC_MUSE_*` 同 `FAKE_LINEAR_*` 環境變數。
- Coverage 冇數字。工具鏈冇裝 coverage provider，`package.json` 冇 coverage script。按 playbook 唔為咗百分比裝新 package。判斷靠行為盤點加 mutation。

## Baseline

| Run | 結果 |
|---|---|
| `npm test` 第 1 次 | 18 passed，7.04s |
| `npm test` 第 2 次 | 18 passed，6.60s |
| `npm test` 第 3 次 | 18 passed，6.39s |
| `npm run typecheck` | exit 0 |
| `npm run build` | exit 0 |
| 拎走 `dist/` 再 `npm test` | 17 passed、1 skipped，exit 0 |

最後一行係 finding。Daemon cycle test 用 `describe.skipIf(!existsSync(distBin))`（`test/adpc-muse.test.ts:285-286`），而 `dist/` 喺 `.gitignore`。新 clone 未 build 就跑 test，唯一一條真 daemon start／status／stop test 會靜靜 skip，結果仍然綠。證據：`evidence/probe-no-dist.log`。

仲有一點要分清楚。Daemon test 行嘅係 `dist/bin/adpc-muse.js`，唔係 `src/`。改咗 src 唔 build，呢條 test 驗嘅係舊 build。其他 17 條經 Vitest 直接 import src。

## 行為盤點

來源排名：文件（AGENT.md／docs／README）高過 test 名，test 名高過讀 code 推斷。推斷嘅標明推斷。

| 行為 | 來源 | 壞咗會點 | 現有 test |
|---|---|---|---|
| Rule A：Backlog 名稱準確、忽略 Agent-*、mapped skip、pending dedup | 文件 AGENT.md:52-55 | 重複開 chat、漏接新 issue | 有，test:80。Mutation M01、M02 killed |
| Rule B：排除 Done／Canceled／Duplicate／Triage／InReview／Agent-* | 文件 AGENT.md:56-62 | 已完 issue 再嘈、reviewer comment 漏咗 | 部分，test:116。冇 Canceled，M03 survived |
| Rule B：自己最新 comment 唔 queue | 文件 AGENT.md:58-62 | 自己覆自己，無限 wake | 有，test:139。M05 killed |
| Watermark：ack 之後同一 comment 唔再 queue | 文件 AGENT.md:63-64、docs/DECISIONS.md:51-57 | ack 完再 wake，loop | 冇直接驗。M04 survived |
| Comment 最新以 createdAt 計 | 推斷，src/poll.ts:111 | 揀錯 comment，漏或重複 | 冇亂序 fixture。M08 survived |
| assignedIssues 分頁 | 文件加 code，src/linear.ts:113-125 | 第 250 個之後嘅 issue 漏 check | 有，test:171。M07 killed |
| backlogIssues 分頁 | code，src/linear.ts:131-143 | 第 50 個之後嘅 Backlog 漏接 | 冇。M06 survived |
| Map import：空 map 先 import、唔覆寫 | 文件 docs/DECISIONS.md:25 | chat mapping 俾舊資料蓋走，開重複 chat | 有，test:180 |
| Map record／list CLI | 文件 AGENT.md Commands | mapping 記錯，coordinator 搵唔到 chat | 有，test:198。覆寫保留舊欄位冇驗 |
| Events test／ack／unknown id | 文件 | ack 錯 id 當成功，event 永遠 pending | 有，test:216。`events list --pending` 只喺 daemon test 順手用 |
| Doctor：mock 過、缺 bin fail、plain 唔 queue、queueEventOnFail queue 一次 | 文件 | watcher 帶病開工，或者無事 queue 假警報 | 有，test:253。auth fail 冇驗，fake fixture 明明支援 `authOk:false` |
| Install：idempotent、唔覆寫 config、寫 unit、custom dir skip systemctl | 文件 | 覆寫用戶 config、unit 路徑錯、boot 唔起 | 有，test:272、348。M12 killed |
| Desired state：預設 stopped、round-trip、status 暴露 | 文件 AGENT.md:195-199 | 停咗嘅 watcher 俾 hook 復活 | 有，test:320。升級保留 running 冇驗 |
| Watcher status：stopped 形狀 | test 名 | hook／agent 讀錯狀態 | 部分，test:238。Stale pid 冇驗，M10 survived |
| stopWatcher 唔殺陌生 pid | code 註解 src/watcher.ts:23-24、108 | 殺錯其他 process | 冇。M11 survived |
| Config：intervalSeconds 生效（mutation 只證明呢個欄位；其他欄位係 grep 盤點，冇 mutation 證明）、env override、壞 config 報錯 | 文件 docs/PERSONA-AND-ACCOUNTS.md:63-77 | 改咗 config 冇反應，poll 間隔錯 | 幾乎冇。M09 survived |
| System unit render：絕對路徑、無 %h、default.target | 文件 | VM 重開 watcher 起唔返 | 有，test:332，斷言細 |
| Checkpoint 寫 restart-test.json | 文件 | 重開前後對唔到數 | 有，test:360 |
| Daemon start／status／stop／desired 轉換 | 文件 | watcher 起唔到或停唔到 | 有，test:287。但 dist 冇就 skip |
| Hook：pending wake、stopped 唔復活、throttle、本地復活、壞 JSON | 文件 AGENT.md:205-232、hook 檔頭註解 | 無限 wake 燒 quota、停咗又起、死咗冇人知 | 冇。一條都冇 |
| Capability routing 文件一致性 | 文件 | coordinator／worker 分工寫漏 | 有 3 條，test:385、394、412。Substring 檢查 |
| CLI check／doctor／install／checkpoint 指令本身 | 文件 | 指令接線錯，函數啱都冇用 | 冇。驗嘅係函數，唔係指令 |
| 壞 state JSON、壞 legacy map、Linear 非 JSON 輸出 | 推斷，src/store.ts:73-76、135-137 | poll 或 init 直接 crash | 冇 |
| normalizeIssue 其他形狀（state 物件、assignee 物件） | 推斷，src/linear.ts:60-74 | real CLI 形狀一變就讀錯 status | 冇。Fixture 只用一種形狀 |

## Verified findings

Main list 只放證據證明到嘅。Survived mutation、skip probe、grep 證明冇 test，先入呢度。

### F1. Watermark 冇俾 test 守住（現行 code 未證明出事；改壞咗 ack 之後會再 queue）

行為：comment queue 咗、ack 咗，下一輪 poll 唔應該再 queue 同一條。文件寫明 watermark 喺 queue 時郁，ack 係另一回事（AGENT.md:63-64）。

證據：M04 將 `src/poll.ts:113` watermark 檢查關咗，18 條全綠。原因睇得明。現有 test 第二輪 poll 時 event 仲係 pending，`queueEvent` 嘅 pending dedup 擋住咗（`src/store.ts:203`）。Test ack 之後加咗新 comment 先再 poll（`test/adpc-muse.test.ts:154-166`），冇試 ack 之後同一 comment 再 poll。Watermark 係嗰個情況唯一防線，冇人驗。

壞咗會點：agent ack 完，下一輪再收到同一 comment，再 wake，再 ack，loop 落去。每輪燒一次 Muse 用量。

Prototype P2 證明補得返。原 code 綠，M04 之下紅。

### F2. Canceled 排除冇 fixture

行為：Rule B 排除 Canceled。文件同 code 都有（AGENT.md:57、`src/poll.ts:17`）。

證據：M03 由排除名單拎走 `"Canceled"`，18 條全綠。Test 名寫住 excludes Duplicate／Done／Triage／InReview／Agent-*（`test/adpc-muse.test.ts:116`），fixture 九個 status 入面冇 Canceled（`:117-127`）。名單有五個，驗咗四個。

壞咗會點：已取消 issue 有新 comment 就 wake agent 去處理一張死卡。

Prototype P1 原 code 綠，M03 紅。

### F3. backlogIssues 分頁冇驗，第 51 個 Backlog 會漏

行為：Rule A 要攞晒所有 Backlog 頁。`backlogIssues` 每頁 50，跟 cursor（`src/linear.ts:131-143`）。

證據：M06 將 backlog 分頁改成只攞第一頁，18 條全綠。現有分頁 test 只驗 `assignedIssues(2)`（`test/adpc-muse.test.ts:171-176`），兩條分頁 loop 係分開寫嘅，驗一條唔等於驗另一條。

壞咗會點：Backlog 超過 50 張，長期排喺第一頁之外嘅卡會靜靜漏接（視乎排序同前面嘅卡幾時離開），冇 error，冇 log 異常。今次冇量度現時 Backlog 數量；長期超過 50 張，呢項應升 P0。

Prototype P3 用 51 張 Backlog 直接驗 `backlogIssues()`。原 code 綠，M06 紅。

### F4. Comment 排序冇驗，亂序就揀錯最新

行為：最新 comment 以 `createdAt` 計，唔係 array 次序（`src/poll.ts:111`）。

證據：M08 拎走 sort，改用 array 最後一條，18 條全綠。Fixture 嘅 comments 全部順時間排（`test/adpc-muse.test.ts:143-144、161`）。

壞咗會點：real CLI 回傳次序一變，或者分頁次序唔同，就可能將自己嘅舊 comment 當最新而漏咗 reviewer，或者反過來重複 queue。

Prototype P4 將新 comment 放 array 頭、舊嘅自己 comment 放尾。原 code 綠，M08 紅。

### F5. Stale pid 同陌生 pid 兩條防線都冇驗

行為一：watcher.json 寫住 running 但 pid 已死，status 要報 `running=false`、`pid=null`（`src/watcher.ts:68-86`）。
行為二：pid 活着但 cmdline 唔似 watcher，stop 唔可以殺佢（`src/watcher.ts:23-24、98-108`，註解寫明 never kill strangers）。

證據：M10 將 status 改成唔理 alive，18 條全綠。現有 status test 只驗乾淨 stopped 形狀（`test/adpc-muse.test.ts:238-251`）。M11 將 stop 嘅 pid guard 關咗，18 條全綠。冇一條 test 塞一個活着嘅陌生 pid 入 watcher.json。

壞咗會點：VM 重開之後 pid 俾其他 process 重用，status 講大話話 watcher 行緊，hook 就唔復活。更差係 `watcher stop` 殺錯人哋個 process。

Prototype P6、P7 分別驗兩樣。原 code 綠，對應 mutant 紅。P7 用真 spawn 嘅 sleep process，stop 之後驗佢仲活着。

### F6. config.json 嘅 intervalSeconds 生效冇驗（mutation 只證明呢個欄位）

行為：`intervalSeconds` 由 config.json 讀入（`src/config.ts:78-89`），env override 蓋過檔案（`:95-104`）。

證據：M09 將檔案 `intervalSeconds` 讀取改成永遠 300，18 條全綠。Daemon test set 咗 60（`test/adpc-muse.test.ts:289`）但冇 assert status 嘅 interval。Status test assert 300（`:247`），同預設值一樣，分唔出讀咗定冇讀。

壞咗會點：用戶改 poll 間隔，改完冇反應，仲要冇 error。（team、路徑等其他欄位冇 mutation 證明，只係 grep 盤點推論，唔入呢個 finding。）呢類 bug 最難查，因為表面一切正常。

Prototype P5 set 60 再 assert config 同 status。原 code 綠，M09 紅。

### F7. Daemon test 會靜靜 skip，綠色唔代表驗過

證據：拎走 `dist/` 跑 `npm test`，17 passed、1 skipped、exit 0（`evidence/probe-no-dist.log`）。`dist/` 喺 `.gitignore`，新 clone 預設冇。CI 或者新 VM 如果先 test 後 build，唯一真 daemon 驗證就冇做過，冇人會知。

壞咗會點：watcher start／stop 改壞咗，test 照綠，直到真機先發現。

### F8. Hook 129 行零覆蓋

行為：pending event wake、desired=stopped 永不復活、復活 throttle 10 分鐘、死 watcher 先本地復活、復活失敗先 wake、events.json 壞咗唔好亂 wake。全部寫喺 hook 檔頭同 AGENT.md:205-232。

證據：`grep hook test/` 只搵到 install step 名 `"hook-template"`（`test/adpc-muse.test.ts:277`）。Vitest include 只收 `test/**/*.test.ts`。Hook 係成個系統燒唔燒 quota、停咗會唔會自己起返嘅關鍵，一條 test 都冇。

壞咗會點：throttle 改壞就每分鐘 wake 一次燒 quota。desired 判斷改壞就用戶停咗嘅 watcher 自己起返。呢兩樣都係用戶明確要求嘅行為。

## Mutation 結果

逐個改 sandbox 副本、跑全 suite、還原。還原後 `diff -r` 同 pristine 一致。摘要喺 `evidence/mutations-summary.tsv`（逐個 mutation 全 log 未附）。

| ID | 改壞咩 | 結果 | 邊條 test 捉到 |
|---|---|---|---|
| M01 | Rule A mapped skip 關咗 | KILLED | Rule A（test:80） |
| M02 | Rule B Agent-* 檢查關咗 | KILLED | Rule A、Rule B（test:80、116） |
| M03 | 排除名單拎走 Canceled | SURVIVED | 冇。F2 |
| M04 | Watermark 檢查關咗 | SURVIVED | 冇。F1 |
| M05 | 自己 comment 檢查關咗 | KILLED | Rule B watermark（test:139） |
| M06 | backlogIssues 只攞第一頁 | SURVIVED | 冇。F3 |
| M07 | assignedIssues 只攞第一頁 | KILLED | pagination（test:171） |
| M08 | Comment 唔 sort，用 array 尾 | SURVIVED | 冇。F4 |
| M09 | config intervalSeconds 永遠 300 | SURVIVED | 冇。F6 |
| M10 | Status 唔理 pid alive | SURVIVED | 冇。F5 |
| M11 | stopWatcher pid guard 關咗 | SURVIVED | 冇。F5 |
| M12 | ensureInitialized 永遠覆寫 config | KILLED | install（test:272） |

M12 要講清楚捉到嘅方式。斷言係 byte 對 byte 比較 config 檔案（`test/adpc-muse.test.ts:274、279`）。Mutant 寫返同一組值，只係 JSON 排版唔同，一樣俾人捉到。好處係真覆寫走唔甩。壞處係無害嘅 reformat 都會紅。呢條斷言同時太嚴同啱啱好，睇你點睇。

## Test 質素直讀

好嘅地方，唔好改爛：

- Mock 邊界啱。Fake linear 係真 subprocess，行真 CLI 介面（`test/fixtures/fake-linear.mjs`），仲模仿咗 real CLI 怪癖：`--status Backlog` 連 Agent-idle 一齊回。Filesystem 用真臨時目錄。Daemon test 用真 process。冇 mock 返被測嗰樣嘢。
- 斷言大多數 exact。Queued、checked、excluded 全部 `toEqual` 全名單，唔係 `toContain` 扮驗。95 個 expect 入面弱嘅係少數。
- Fixture 工廠簡單。`issue()`、`comment()` 兩個 helper，讀得明，唔使追一堆 setup。

弱嘅地方：

- 層次混雜，冇標明。18 條入面大約 3 條 docs substring、4 條 fs 狀態、8 條 fake-linear integration、2 條 in-process CLI、1 條 built daemon。混雜本身冇問題。問題係叫晒 unit test，會令人以為 unit 層守得好。其實純邏輯（config 解析、normalizeIssue、poll 判斷）冇一條係孤立驗嘅，全部經 subprocess 同 filesystem，慢同難定位。
- 慢。18 條要 6 秒幾。Rule B 一條要 1.3 秒，因為每張 issue spawn 一次 fake linear 攞 comments。加 test 會愈加愈慢，慢就會有人唔跑。
- 一條 test 包太多行為。Rule A 一條包五樣，doctor 一條包四樣，daemon 一條包成個 cycle。紅咗要逐段睇先知邊樣壞。
- 弱斷言散佈。`toBeTruthy` 驗 version 同 ackedAt（`:233、248`），`toHaveProperty` 驗時間欄位存在（`:244-246、369-370`），`arrayContaining` 驗 install steps（`:276-278`）。呢啲只證明有嘢，唔證明啱。
- `sort()` 改 summary array 再比較（`:96、133-135`）。次序錯咗都唔知。次序係咪 spec 冇寫明，所以呢點係低信心，唔入 findings。
- 隔離有尾巴。臨時目錄冇 cleanup，跑完留低一堆 `adpc-muse-test-*`。`process.env.FAKE_LINEAR_DATA` 冇還原。Import 時 `chmodSync` 改 fixture 檔案權限（`:18`）。`process.stdout.write` monkey patch 有還原，呢樣做得啱。
- Daemon test 用固定 `setTimeout 500ms` 等 event（`:304`）。機器慢嗰陣會 flake。三次 baseline 冇事，但呢種寫法遲早紅一次俾你睇。
- Fake fixture 係手寫假設。Real CLI 形狀變咗，test 照綠。`normalizeIssue` 支援 state 物件、assignee 物件等形狀（`src/linear.ts:60-74`），fixture 一種都冇用。冇 contract test 守住 real CLI 介面，呢樣靠人手 doctor。

## 建議

按風險排。P0 係高後果行為未被 test 守住、改壞咗冇 test 捉到嘅（唔係已證明現行 code 出事）。Daemon 靜靜 skip 嚴格計係驗證流程可假綠，偏 P1；放 P0 係因為佢令其他驗證結果都唔可信，讀者可自行降級。Prototype 已經寫好喺 `prototypes/prototype-audit.test.ts`，原 code 7 條全綠，逐個 mutant 只紅對應嗰條。Log：`evidence/prototype-green.log`、`evidence/prototype-red-summary.txt`。呢啲係 sandbox prototype，冇交去 project。

### P0

1. 加 P2 `acked comment does not re-queue on next poll`。守 watermark，防 ack loop 燒 quota。
2. 加 P6、P7 stale pid status 同 stop 唔殺陌生 pid。防 status 講大話同殺錯 process。
3. Hook test。用 stub runtime 驗四個情況：desired=stopped 加冇 pending 要 silent；desired=stopped 加有 pending 要 wake 但唔復活；desired=running 加 watcher 死加 throttle 未過要 silent 唔復活；pending payload 形狀啱。Hook 讀 `HATCH_HOOK_RUNTIME`、`HOME`、`ADPC_MUSE_HOME`，全部可以指去臨時目錄，`systemctl` 同 bin 用 PATH stub。唔使真 systemd。
4. Daemon test 唔好靜靜 skip。二揀一：test 前自動 build，或者 dist 冇就 fail 並講明要先 build。揀邊樣係 project 決定，重點係綠色要代表驗過。

### P1

5. 加 P1 Canceled、P3 backlog 分頁、P4 comment 亂序、P5 config interval。Prototype 現成。
6. Doctor auth fail。Fake fixture 已支援 `authOk:false`，加一條驗 `linear-auth` fail 同 overall fail。
7. Config 解析孤立 test。Env override 蓋檔案、interval 0 或負數或小數點點處理、壞 JSON 出 `configError`、舊 map path null。呢啲係純函數，唔使 subprocess，快。
8. 壞 state 處理。events.json 或 map 係壞 JSON 時，`loadEvents` 同 `ensureInitialized` 而家會 throw（`src/store.ts:73-76`）。先決定想要咩行為，寫低，再寫 test。唔好未決定就寫 test 鎖死而家行為。
9. CLI 接線 test。`check --once --json`、`doctor --json` exit code、`install --json`、`watcher checkpoint`。函數驗過唔等於指令接啱。
10. Map record 覆寫保留舊欄位。第二次 record 唔俾 title／url，要保留第一次嘅。Code 有做（`src/cli.ts:203-211`），冇 test。

### P2

11. 拆檔。一個 418 行檔案拆做 `poll.test.ts`、`store.test.ts`、`cli.test.ts`、`watcher.test.ts`、`docs.test.ts`，共用 fixture helper 抽去 `test/helpers.ts`。拆嘅理由係定位快，唔係行數本身。
12. Daemon test 等 event 改 poll 到有為止加 timeout，唔好固定 sleep 500ms。
13. 臨時目錄 cleanup，env 還原。細嘢，但跑得多會留垃圾。
14. 弱斷言收緊。Version assert 等於 `VERSION`，ackedAt assert 係 ISO 時間，install steps assert 全名單。

### 唔好寫嘅 test

跟 pstack_tdd：寧願冇 test，唔好寫壞 test。

- 唔好 snapshot 成個 summary 或 status JSON。欄位加減就紅，冇人會睇 diff，遲早 `-u` 按走。
- 唔好為 coverage 百分比寫 test。呢個 repo 而家冇 coverage 數字都判斷到邊度漏，mutation 先係證據。
- 唔好 mock `queueEvent`、`loadMap` 呢類內部函數去驗 poll。咁驗嘅係 mock 唔係行為。而家 fake CLI 邊界係啱嘅，唔好退步。
- Docs substring test 唔好再加。現有 3 條守 routing 關鍵字夠。加多只會鎖死措辭，改文就紅，冇新資訊。
- 唔好寫真 Linear integration test 入 suite。要 auth、要網絡、會 flake。Real CLI 形狀靠 doctor 同人手 check，寫明就得。

## 低信心意見

呢啲冇證據證明係缺口，唔入 findings。列出嚟等用戶判斷。

- Summary array 次序係咪應該 assert。冇 spec 講次序。
- Rule B 應唔應該 check Backlog issue 嘅 comments。而家會 check，因為 Backlog 唔喺排除名單。文件冇明講。
- Ack 已 done 嘅 event 應唔應該成功。而家成功，冇 spec。
- Comments 超過 50 條時最新嗰條會唔會漏。`src/linear.ts:153` limit 50，real CLI 排序唔知，冇證據。
- Doctor `linear-auth` 判斷係 regex 或任何非空輸出就過（`src/doctor.ts:61`）。Real CLI 認證失敗時輸出咩、exit code 幾多，冇證據，唔敢講係 bug。

## 方法回顧

呢次試驗本身嘅結論，俾下次攞陌生 zip repo 用。

做得通嘅：

- 攻擊前提先。用戶以為冇 test，盤點用十分鐘推翻，成個 audit 方向即刻唔同。冇呢步就會寫一份「建議加 test」嘅廢報告。
- Mutation 係主觀問題嘅解藥。「AI 覺得應該有咩 test」係主觀。改壞行為、suite 照綠，係事實。7 個 survived 全部唔使爭拗。
- 行為盤點加來源排名。文件有寫冇 test，同讀 code 推斷冇 test，分開標明，讀者知邊啲係硬證據。
- Prototype red／green。建議唔係齋講 test 名，係寫得出、原 code 綠、mutant 紅。呢步將建議由意見變證據。
- Hash manifest 前後對照。保護 project 唔係口講，係 diff 無分別。

主觀或要改嘅：

- Mutation 揀邊 12 個係判斷，唔係公式。揀錯就漏。呢次揀咗 poll、linear、config、watcher、store，冇揀 doctor 細節同 install symlink。陌生 repo 要先用風險盤點揀，唔好隨機。
- 「有用但有重要缺口」呢個 verdict 分級係判斷。數字支持到，但界線喺邊冇客觀標準。下次要喺報告寫明分級門檻，例如 survived 數量同有冇成塊零覆蓋。
- 細 repo 先可以全盤點。1,500 行 src 逐檔讀得晒。大 repo 要抽樣：先掃 commands／endpoints／models 清單，按風險揀 surface，唔好逐行讀。工程量主要喺 mutation，每個要跑全 suite。Suite 慢嘅 repo 要先揀相關 test 跑，唔好全跑。
- 冇 spec 嘅 repo，行為盤點會大量靠推斷。嗰陣 findings 要降級，mutation survived 都只證明「呢個行為冇 test」，唔證明「呢個行為應該存在」。報告要分清楚。
- Hook 呢類非 TS 檔案容易漏。盤點要包 scripts、hooks、systemd unit、CI 設定，唔好淨係睇 src。

## 限制

- 只驗咗 sandbox 副本，node v24.22.1。Real Linear、真 systemd、真 VM 重開冇驗，邊界唔准。
- Mutation 12 個，唔係全覆蓋。Survived 證明漏，killed 只證明嗰一個改法捉到，唔證明嗰個行為全守得住。
- Baseline 三次冇 flake，唔代表冇 flake。Daemon sleep 寫法嘅風險係讀 code 判斷。
- Prototype 喺 sandbox 驗證，冇交去 project，冇改 project 任何檔案。
- `decisions.tsv` 冇做跨 model review。呢度冇得揀另一間廠嘅 model，唔扮做咗。

## 證據索引

- `decisions.tsv`：決策同 checkpoint 紀錄
- `evidence/original-manifest-before.txt`、`evidence/original-manifest-after.txt`：原 repo hash，diff 無分別
- Baseline 三次 test、typecheck、build 全 log 未附，結果摘要喺正文（18/18 三次、exit 0）
- `evidence/probe-no-dist.log`：冇 dist 時 17 passed、1 skipped
- `evidence/mutations-summary.tsv`：12 個 mutation 摘要（逐個全 log 未附）
- `prototypes/prototype-audit.test.ts`、`evidence/prototype-green.log`、`evidence/prototype-red-summary.txt`
- Mutation／prototype-red 驅動 script 未附；generic runner 喺 `toolkit/scripts/mutation_runner.py`

## 附錄：工具包交付

試驗完成之後，按用戶次序用試驗學到嘅嘢執咗零知識工具包，喺 `toolkit/`。內容：README（乜係 pstack、OpenSpec 做咩、方法一段講完、已知限制）、generic AGENT.md playbook（intake、隔離、風險掃描、冇 spec 點推斷、主觀控制、baseline、mutation、合格／不合格 rubric、verdict 分級、報告要求、no-install fallback 附錄）、INSTALL.md（源頭、只裝邊四個 skill、審查先安裝、點適配 harness、OpenSpec CLI 幾時先需要、裝唔到點行）、templates（報告、行為盤點、mutation log、decisions.tsv）、EXAMPLE-adpc-muse.md（今次試驗濃縮）、scripts/mutation_runner.py（generic runner，實測一 killed 一 survived 並還原乾淨）。Toolkit 經 grep 核對，冇本地路徑、memory 或帳戶依賴。限制寫明：只試過一個 TypeScript／Vitest project、12 個 mutation，其他語言同 framework 未驗。


## 附錄二：<review-issue> review 回應（2026-12-19）

<reviewer> review 結果：Report PASS WITH NITS，工具包嚴格零知識 FAIL，prototype 同 hash manifest 因交付冇附 code/log 列 UNVERIFIABLE。回應如下，改動已入本地檔案，更新版全文貼喺 <parent-issue> 新 comment。

- Manifest 32 檔澄清：manifest 係喺<author> VM 嘅 `<project-copy>` 做，排除 `.git`、`node_modules`、`dist` 後 32 個檔，檔名清單喺 manifest 本身。該 repo 冇 `<extra-folder>` 資料夾（2026-12-19 再核實，仍然 32 檔、無 <extra-folder>）。Reviewer 本地副本有 <extra-folder> 共 71 檔，係唔同 snapshot，唔係 manifest 漏計；邊個 snapshot 先係準，要用戶判斷。
- Prototype 證據補齊：`prototypes/prototype-audit.test.ts` 全文、prototype green/red log 摘要、mutation summary 全文貼入 <parent-issue> comment，唔再只指本地路徑。
- 工具包 must-fix 已修：加 mutation config 範例同 runner 使用步驟；runner 加 baseline sanity check，分 KILLED／SURVIVED／INFRA-ERROR／TIMEOUT，timeout 有 row 續跑；mutation template 同 runner summary schema 統一；AGENT.md 加 sandbox 建立、dependency、hash manifest 具體 recipe 同術語定義；INSTALL.md 補 upstream skill 路徑、safe clone／pin 範例，明文安裝非零知識、no-install 係預設路徑。
- 宣稱收窄：README 刪 self-contained／zero setup 講法，寫明需要 shell、project test toolchain，runner 要 Python 3.8+（附手動方法）；INSTALL「loses nothing」改為一次 trial 冇證據顯示 verdict 受影響。
- Report 措辭 nits 已改：F1 標題分清未守住同已出事、P0 定義改準、daemon skip 註明嚴格偏 P1、F3「永遠」改條件講法、F6 收窄到 intervalSeconds。
- 未改嘅判斷：verdict 維持「有用，但有重要缺口」，但承認分級門檻係事後判斷；工具包 AGENT.md 已加預寫門檻要求俾下次用。
