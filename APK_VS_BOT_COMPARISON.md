# Đối chiếu APK GameVH (decompile trên Colab) với bot Caro đang chạy

Ngày đối chiếu: 2026-12-05. Nguồn APK: bản chính thức `https://gamevh.net/vh94.apk`
(buildNumber=430, cùng build với bản local `/sdcard/ApkEditor/backup/gamevh.apk`),
decompile bằng jadx 1.5.7 + apktool trên Colab (`/content/apkwork/out_jadx`, `out_apktool`).
Bot đối chiếu: `gamvh.user.js` (web client hook) + `run_caro_nguyen066.py`/`run_caro_fleet100.py`.

## 1. Codec — khớp 100%

- Mọi số nguyên big-endian (short/int/long BE) — `OutboundMessage`/`InboundMessage` của APK
  trùng từng byte với `BR`/`u16b` trong userscript.
- `writeString`: u16BE độ dài (số ký tự) + UTF-16BE. `writeAscii`: u8 độ dài + bytes.
  `readBytes`: u16BE độ dài + bytes. — trùng frame builder/parser của bot.
- Frame: `[cmdId u16BE][payload]`. Nếu cmd không có trong bảng map, client gửi dạng
  `[len âm 1 byte][tên ascii]` (fallback) — bot luôn gửi dạng số, server chấp nhận cả hai.
- `assets/CommandCode.txt` bị XOR 1 byte (key 0x43) rồi mới là Dic text `id==NAME`.
  Giải ra được 200 lệnh. Bảng này là nguồn chuẩn để đối chiếu CMD (mục 2).

## 2. Bảng mã lệnh (CMD): 18/21 khớp tuyệt đối

Bot dùng: PONG 300, PING 301, CREATE_RULE 405, PLAYER_ENTERED 406, PLAYER_EXITED 407,
KICK_PLAYER 410, LIST_BET_AMT 413, START_MATCH 417, GAMEOVER 418, ENTER_STATE 419,
SET_TURN 420, SET_PLAYER_STATUS 421, BALANCE_CHANGED 431, GET_TABLE_DATA_EX 433,
SET_READY 434, PLAY 502, MOVE 529, ENTER_CHILD_PLACE 402 — tất cả khớp APK.

3 mã bot đặt tên khác (số vẫn đúng, bot không dùng/gửi nguy hiểm):
- Bot `LEAVE_PLACE=401` → APK: 401 = `ENTER_PLACE` (thông báo server→client).
  APK client vào phòng bằng `ENTER_PATH_PLACE`(435)/`ENTER_CHILD_PLACE`(402)/
  `ENTER_PARENT_PLACE` với payload `ascii(path)+string(password)+byte(mode)`.
  Bot gửi 401 kiểu web client (`Lobby.caro.0` + string rỗng + byte 1) và được server chấp
  nhận khi chạy qua web — giữ nguyên, không đổi theo APK.
- Bot `LIST_TABLE=412` → APK: 412 = `LIST_ZONE_ROOM`. Bot chỉ khai báo hằng số, không dùng.
- Bot `TABLE_DATA=415` → APK: 415 = `TABLE_IN_ROOM_CHANGED`. Bot khai báo nhưng không xử lý.

## 3. Từng luồng giao thức

### Tạo bàn (CREATE_RULE) — khớp từng byte
APK `Zone.createTable`: `byte betAmtId` + `byte số lượng attr (=2)` + mỗi attr
`ascii(key)+string(value)` (`formattedName`, `password`). Server trả về: byte status
(0 = ok, do lớp response tự tiêu thụ trước khi vào handler) + `ascii(roomId)`.
Bot gửi y hệt và tự đọc status byte — tương đương. Cược 100xu = betAmtId 2 trong ladder
server trả qua LIST_BET_AMT (danh sách do server cấp theo zone, id là chỉ số vào danh sách).

### Nước đi (PLAY/MOVE)
- Gửi: `PLAY` + `writeShort(pos)`, pos = chỉ số ô (y*w+x). Bot: u16 cmd 502 + u16 pos. Khớp.
- Nhận MOVE: `readShort(pos)` rồi `readByte(symbol)`, symbol 0=O, 1=X. Bot giống hệt.
- Luật bàn: server tự đặt quân đầu ở tâm; TABLE_DATA cho biết slot/symbol/lượt — bot học
  symbol từ echo + slot từ TABLE_DATA_EX, cách làm đúng như client thật.

### START_MATCH / board RLE — khớp
APK: `loadPlayerMatchPoint` (u8 count, mỗi entry u8 slot + i32 point) rồi board:
u8 width, u8 height, i16 lastMove, `readBytes` RLE (byte >=0 = quân tại vị trí hiện tại,
byte <0 = bỏ qua -byte ô trống). Parser của bot trùng khớp từng field (bot gọi nhầm
count thành "player count" nhưng cấu trúc đúng).

### GAMEOVER — khớp, bot thiếu đọc 1 field cuối (vô hại)
APK: u8 count, mỗi entry [u8 slot, u8 result, i64 amount], rồi `readString` msg + `readLong`.
Bot đọc giống hệt phần entry + msg, bỏ qua i64 cuối (frame bị hủy sau handler nên vô hại).
Mã thắng/thua theo APK: result 11 = thắng, 12 = thua, 10 = hòa, 1 hoặc >4 = thắng, 2–4 = thua.
Bot phân loại chủ yếu theo số tiền (+90/-100) nên cho kết quả tương đương.

### GET_TABLE_DATA_EX (433) — cấu trúc khớp, riêng thứ tự field trong bản ghi player khác nhau
Thứ tự APK (`AbstractGameTable.loadTableData`): states[] (u8 count; mỗi state:
u8 id + ascii code + u8 + u8 cmdCount; mỗi cmd: u8 + ascii + string + u8 + u8),
u8 beginState, i8 slot, u8 playing, u8 playerCount, players[], i8 curTurn,
i16 turnTime, i16 matchTime, u8 stateId, rồi points, rồi board RLE,
cuối cùng u8+u8 và map attrs (u8 count, cặp ascii/string).
Bot parse đúng toàn bộ khung này (chỉ đặt tên sai "seats" cho khối states).
Điểm khác duy nhất: **thứ tự field bên trong mỗi player**.
APK (client native): sid, pid, name, u16 avatarId, u8 male, ascii avatar, i64 chip,
u8 level, i64 star, i64 score, u8 owner.
Bot (theo web client): sid, pid, name, u16, ascii avatar, u8, i64, i64, i64, u8, u8.
Tổng số byte mỗi bản ghi bằng nhau nên các field phía sau (cur, board) vẫn thẳng hàng —
đây là khác biệt format theo loại client (server trả format khác nhau cho web/native),
bot đang dùng đúng format web mà nó kết nối qua. Kết luận: không phải bug, không đổi.

### BALANCE_CHANGED (431) — bot có 1 bug logic nhỏ (đã sửa)
APK: `byte flag` + 4×i64 (chip, star, chipHold, starHold). flag < 0 = số dư của mình;
flag >= 0 = slot của người khác (`handleBalanceChange(slot,...)`).
Bot cũ: nhận cả flag==0 là của mình → khi đối thủ ở slot 0 thay đổi số dư, bot có thể ghi
đè số dư của mình bằng số dư đối thủ (ảnh hưởng tạm thời tới kiểm tra đủ cược).
Đã sửa: chỉ `flag < 0` mới cập nhật `S.balance` (gamvh.user.js, đã chuyển lên Colab,
áp dụng khi worker khởi động lại).

### LIST_BET_AMT (413) — bot đọc sai độ dài count (chỉ ảnh hưởng log, đã sửa)
APK `Zone.fillBetAmt`: response là **u8 count** rồi count × i32. Bot đọc u16 → lệch 1 byte,
ladder in ra sai giá trị nhưng bot chỉ dùng betId (chỉ số) khi tạo bàn nên không ảnh hưởng
chơi. Đã sửa thành u8.

### Keepalive / mất kết nối — khác nhau về chiến lược, bot đã có watchdog tương đương
APK (`AbstractWebSocketClient`): cứ 7.5s kiểm tra; gửi PING nếu im lặng;
nếu quá 15s không nhận được gì sau khi đã ping (lastPing > lastReceived) thì tự đóng
kết nối để client reconnect. (Kèm bug của hãng: so sánh `j2 >= 7.5f` trên đơn vị ms
nên thực tế ping mỗi 7.5s vô điều kiện.)
Bot: gửi PING mỗi 15s + trả lời PONG khi server ping; chết kết nối thì web page tự
reconnect, runner watchdog 30s reload + re-login khi session chết. Chậm hơn APK ~15s
nhưng đã vá các điểm nghẽn chính; vận hành thực tế nhiều giờ không watchdog.

### SET_READY (434)
APK gửi SET_READY khi bấm nút sẵn sàng/theo state command. Bot gửi lặp lại mỗi 20s
khi chờ đối thủ + sau mỗi GAMEOVER — server chấp nhận idempotent, không hại.

### Đăng nhập
APK native dùng `LOGIN_EX`(601): releaseCode, locale, byte 0, nick ascii, password unicode,
byte 1, provider, imei, buildNumber, carrier. Bot dùng luồng web: form login.jsp lấy
JSESSIONID rồi web client tự LOGIN(302). Hai đường đều hợp lệ với server; bot không cần đổi.

## 4. APK gốc vs APK mod (local)

`gamevh.apk` (gốc) vs `gamevh_mod.apk`: **classes.dex giống hệt**, assets/CommandCode.txt
giống hệt — bản mod chỉ đóng gói lại resources (200 file res/manifest biên dịch lại) và ký lại.
Không có thay đổi code/giao thức nào trong bản mod.

## 5. Kết luận

- Bot đang chạy dùng đúng giao thức web client GameVH: codec, CMD, frame tạo bàn/nước đi,
  START_MATCH/GAMEOVER/TABLE_DATA_EX đều khớp với client thật trong APK.
- Hai lỗi nhỏ tìm được nhờ đối chiếu (BALANCE_CHANGED flag, LIST_BET_AMT count) đã sửa
  trong gamvh.user.js local + trên Colab; có hiệu lực khi worker khởi động lại.
- Các khác biệt còn lại (player record order, ENTER_PLACE 401, keepalive 15s vs 7.5s,
  LOGIN_EX) đều là khác biệt web-client vs native-client, không cần sửa.
