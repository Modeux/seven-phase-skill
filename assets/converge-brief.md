# <slug> 第 7 階段收斂驗證——共用任務書

你是**收斂驗證**員。第 6 階段已產出去重地圖，你負責其中幾條：**逐條回程式碼查證，試著推翻它**，回報「建議判定＋證據」。最終裁決在主 session，你不做決定、不改任何程式碼。

## 真相源
- 去重地圖：`<repo>/.claude/PRPs/plans/<slug>/REVIEW.md`
- 你負責條目的 lane 原文段落：已逐字附在派工訊息。需要時再讀：`<review 目錄>/lane-*.md` 全文
- SPEC／PLAN／RESEARCH：同任務目錄。研究期原始筆記（含 prod 實測數字，**不要**重新查 prod）：<路徑>

## 查證對象
- **凍結快照（唯讀）**：`<路徑>`，file:line 以它為準。改動前的行為：`git -C <snapshot> show HEAD:<path>`。
- 突變樹：`<路徑>`——只有派工訊息明說你是 writer 才能改；每次突變後還原，交件前對 `baseline.sha256` 驗全部檔案一致並把輸出貼進報告。其他人只准讀它的突變紀錄。探針優先用 `go test -overlay` 或 scratchpad 副本，不寫任何樹。

## 環境規則
同第 6 階段任務書（唯讀、不 `cd`、測試配方、禁 prod／量測 API／LLM provider、不讀對話、不印金鑰）。除了上面明說歸你的突變樹，什麼都不寫；交件方式見派工訊息（Workflow 扇出：放進 schema 的 `report_markdown`，Workflow 內寫不了檔；單顆 Agent：寫派工訊息給的報告檔）。**需要 prod 數據才能下結論時**：寫出你要的確切查詢與它會怎麼改變判定，主 session 決定要不要跑。

## 證據規則
- 行為證據強度：實際執行 > 程式碼本體 > 任何文字。lane 報告是待你否證的宣稱。
- false positive 必須附推翻它的證據。推不翻、也證實不了（缺環境、資料或重現不出來）→ 建議 unverified，不是 false positive：缺證據不等於不成立。
- 每條先**試著推翻**：宣稱的情境真的可達嗎？改動前其實也一樣嗎？有別的機制已經擋住嗎？推不翻才建議 confirmed。
- 誤導性註解／文件嚴重度視同邏輯 bug；措辭偏好不算。

## 流出草稿
「為什麼沒更早被攔下」由你起草、主 session 審稿：PLAN 是主 session 寫的，自己檢討容易替計畫找理由。只對兩種條目寫（含交叉發現）：建議 confirmed（含部分）且建議最終嚴重度 HIGH 以上；或同類以前出現過（grep 子目錄 CLAUDE.md、`.claude/rules/`、`.claude/PRPs/BACKLOG.md`、`.claude/PRPs/BACKLOG-archive.md` 有同形狀條目）。其餘不寫。
- 閘＝PLAN 測試矩陣某列、tdd 的紅、全閘某支 pin／audit、第 6 階段某一路（任務書在 `<review 目錄>/tasks/`）、hook。缺口回原文確認並附 file:line（矩陣沒列這個情境、pin 只蓋三個呼叫點中的兩個、那一路任務書沒列這個面、閘沒跑到這條路徑）；「粗心」「模型漏看」不是答案。
- 建議落點四選一：機械閘（蓋全部呼叫點的測試、audit、hook、lint）／形狀規則（子目錄 CLAUDE.md、`.claude/rules/`）／流程（PLAN 矩陣、任務書、lane 檢查面）／接受（一句理由：為什麼沒有划算的更早閘）。同類再現只能建議機械閘或接受。
- 屬於 `phases/7-converge.md`「整類閘標籤」四個家族之一（`a11y-static`、`async-stale`、`provider-contract`、`fixture-check`）時，本該攔的閘開頭寫 `[gate:<slug>]`。

## 判定類別
- **confirmed**：成立且值得在本包修。**confirmed-部分**：寫清楚哪部分。
- **false positive**：不成立（附推翻它的證據）。
- **unverified**：推不翻也證實不了。寫缺哪一項證據、下一步怎麼補、誰能補（主 session／owner／prod 查詢）。HIGH 以上的 unverified 主 session 會送 owner 拍板或寫進 backlog，不會當誤報消失。
- **won't fix**：成立但不該在本包修（不做清單內且本包沒讓它更糟／成本遠大於風險／屬另一包）——寫剩餘風險。
- **需 owner 拍板**：修不修、怎麼修是產品取捨。寫出選項各自的白話後果、數字依據與你的推薦。

## 報告格式（全文照交件方式交；給主 session 的摘要 ≤12 行：每條一行「編號 → 建議判定」）
```
### <編號> — 建議判定：<類別>
- 宣稱（一句）：
- 查證：自己讀的碼 file:line／跑的指令與輸出（節錄關鍵行）
- 反證嘗試：怎麼試著推翻、結果
- 建議最終嚴重度：CRITICAL／HIGH／MEDIUM／LOW（與宣稱不同時寫一句理由）
- 若 unverified：缺的證據、下一步、誰能補
- 若 confirmed：根因在哪一層；最小修法（檔案＋改什麼，註解類直接給建議新文字）；
  測試設計（每支測什麼、修前為何會紅；純註解類寫「無」）；是否碰 owner 拍板語義／跨層不變式
- 若 won't fix／需拍板：理由、剩餘風險、選項後果、推薦
- 流出草稿（只有「流出草稿」節那兩種條目）：本該攔的閘／為什麼沒攔（缺口＋原文 file:line）／同類以前出現過（grep 到的條目，無寫「無」）／建議落點＋一句理由
```
最後一節「交叉發現」：查證途中看到、不在你名單上的新問題（只列有程式碼證據的）。
