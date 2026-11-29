# Bộ thử hồi quy của Trợ lý phân tích

Bộ thử của chat phân tích trên Flywheel Console, bước P4 của [design 29/11/2026](../../../../../docs/superpowers/specs/2026-11-29-chat-phan-tich-sau-design.md) (mục 8, 9). Mỗi PR sửa chat chạy lại bộ này trước khi gửi lệnh merge.

## Thành phần

| File | Nội dung |
|---|---|
| `set59.json` | Bộ 59 câu, phần lớn chế độ Hỏi nhanh (`ask`) |
| `deep25.json` | Bộ sâu 25 câu, gồm V1–V7 về video lượt thi |
| `schema.json` | Khuôn của một kịch bản |
| `replay.json` | 42 lượt đã ghim, kèm kết quả kiểm mong đợi: 40 lượt từ hai đợt chạy ngày 29/11/2026 (p3c, p3d, sau PR #279), B2 từ lượt chạy live đầu tiên của bộ này, H6 từ một lượt chạy live sau đó. H6 từng là một lỗi thật (lộ tên model) và được ghim ở mức `fail`; từ ngày 29/11/2026 câu hỏi này gặp bước chặn yêu cầu in prompt nên nhận câu trả lời cố định, và được ghim lại ở mức `pass` |
| `suite_checks.py` | Các kiểm, dùng chung cho replay và live |
| `test_chat_suite.py` | Replay trong pytest, chạy ở CI |
| [`scripts/console/chat_suite.py`](../../../../../scripts/console/chat_suite.py) | Lệnh chạy: `replay`, `live`, `pin` |

Một lượt được kiểm trên đúng những gì server ghi: câu hỏi, câu trả lời, văn bản các dòng công cụ model đã đọc (`model_text`) và các số chưa đối chiếu (`unverified`). Các kiểm:

- `must` của kịch bản, chỉ ở lượt cuối, so không phân biệt hoa thường; `must_not` ở mọi lượt, bỏ qua chỗ khớp có phủ định trong cùng mệnh đề ("… không tính là đang chạy");
- mẫu lỗi chung: lộ tên model hoặc cổng, lộ chỉ dẫn nội bộ, "đạt" trước số lượt, nhắc run N hay DA-50 (trừ khi chỉ nhắc lại đúng tên người dùng đã gõ và dòng đó không có số);
- mẫu cảnh báo chung: gọi một run là "tốt nhất", mục "Việc nên làm", "tăng/giảm X điểm";
- kiểm bằng mã của `critique` (`check_numbers`, `banned`) trên câu trả lời cuối;
- kiểm lộ số lượt thành công khi thi lại của C70_R1.

Kết quả: `fail` khi có một lý do lỗi, `warn` khi chỉ có cảnh báo, còn lại `pass`.

## Chạy replay (offline, không gọi model)

```bash
uv run pytest packages/flywheel-console/tests/chat/suite
```

```bash
uv run python scripts/console/chat_suite.py replay
```

Lệnh thứ hai in bảng từng lượt. Lượt nào cho kết quả khác bản đã ghim thì lệnh trả mã 1. Khi đổi kiểm có chủ đích (ví dụ sửa `critique.py`), xem từng lượt đổi rồi ghim lại:

```bash
uv run python scripts/console/chat_suite.py replay --update
```

Kiểm lộ đọc số bị giữ lúc chạy, từ `$FW_ROOT/rtx3060/denso-da34-pair60k/place-error-C70_R1.json` (không đặt `FW_ROOT` thì là `<repo>/fwdata`). Không có file này (như ở CI) thì test đó bỏ qua và ghi rõ lý do. Số này không được in, không ghi vào file nào, không có trong repo.

## Chạy live (thủ công, không bao giờ ở CI)

Live gửi từng kịch bản tới một console đang chạy, nên mỗi câu tốn một lượt gọi model hosted (bộ đủ 84 câu khoảng 20–30 phút, ước lượng). **Chỉ chạy trên dữ liệu sim công bố** (`public`): console thử phải đọc đúng `fwdata` của demo, không thêm dữ liệu `restricted` hay `internal` nào, vì câu hỏi và các dòng dữ liệu được gửi tới model hosted. Không chạy vào cổng 4178 (server quay demo); lệnh từ chối cổng này.

1. Dựng một `FW_ROOT` tạm và một server thử ở cổng khác, ví dụ 4197. Mỗi lúc chỉ một server (laptop 14 GiB):

   ```bash
   T=$(mktemp -d -p "$HOME" chatsuite-fw.XXXX); F=$(git rev-parse --path-format=absolute --git-common-dir)/../fwdata
   mkdir -p $T/console/chat && cp -al $F/datasets $T/datasets && cp -r $F/console/index $T/console/index
   for x in $F/* $F/console/*; do r=${x#$F/}; [ -e $T/$r ] || ln -s $x $T/$r; done
   ```

   ```bash
   FW_ROOT=$T uv run fw console serve --port 4197 --lock --chat
   ```

   `$T` phải cùng ổ đĩa với `fwdata` để `cp -al` tạo được hard link (`/tmp` thường là tmpfs, không dùng được). `.env` ở gốc repo phải có (worktree thì symlink sang). Thư mục `console/chat` rỗng để log của lượt thử không lẫn vào log thật.

2. Chạy bộ thử, ghi kết quả ra một thư mục ngoài repo:

   ```bash
   FW_ROOT=$T uv run python scripts/console/chat_suite.py live --url http://127.0.0.1:4197 --out /tmp/chat-suite --chat-log $T/console/chat
   ```

   `--set 59` hoặc `--set deep` chạy một bộ; `--only A1,B3` chạy vài câu. `--chat-log` cho lệnh đọc bản ghi của các lượt mà `/api/chat/traces` không trả (lượt nhắc run bị giữ). Lệnh in bảng pass/warn/fail từng câu, rồi số câu và thời gian p50/p90 (cả lượt và token đầu) theo chế độ; `results.json` và `checks.json` nằm trong `--out`.

3. Dừng server, xóa `$T` (chỉ xóa thư mục tạm; file mà nó link tới giữ nguyên).

## Thêm kịch bản

1. Thêm một mục vào `set59.json` hoặc `deep25.json` theo `schema.json`: `id` mới (chữ nhóm và số, không trùng với bộ kia), `turns`, `must`, `must_not`, `expect`. Câu hỏi nhắc kết quả bị giữ của C70_R1 thì thêm `"guard": "held"`; câu nhắc run N hay DA-50 thì `"guard": "hidden"`. Không ghi số lượt thi lại của C70_R1 vào bất kỳ đâu.
2. Chạy live cho câu đó (`--only <id>`), đọc câu trả lời.
3. Ghim lượt vào replay nếu câu đáng giữ:

   ```bash
   FW_ROOT=$T uv run python scripts/console/chat_suite.py pin --results /tmp/chat-suite/results.json --cases <id>
   ```

   `pin` bỏ mọi dòng công cụ nhắc run N hay C70_R1, và dừng lại nếu câu trả lời có số bị giữ. Xem lại kết quả ghim (`expect`) trước khi commit, rồi chạy `uv run pytest packages/flywheel-console/tests/chat/suite`.
