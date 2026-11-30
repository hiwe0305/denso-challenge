# flywheel-console

Local, read-mostly web console over the flywheel data tree (`fwdata/`). It indexes
catalog, robot, egocentric and story files, serves a small UI on `127.0.0.1`, runs a
fixed set of laptop jobs, and offers a chat over a local model.

## Commands

- `fw console index [--only catalog,robot,ego,story]` build the index.
- `fw console serve [--port 4178] [--lock] [--chat] [--host 127.0.0.1]` serve the UI on
  `127.0.0.1`. `--lock` is read-only (no jobs, uploads or chat); `--lock --chat` keeps the chat,
  which only reads. `--host 0.0.0.0` is for the container below only.
- `fw console bench [--tag TEXT]` run the chat benchmark.

## Chạy bằng Docker

Image `fw-console:local` chỉ chứa mã, `docs/` (index trích từ đây) và venv của `flywheel-cli` cộng
`flywheel-console` (Python 3.10, không torch, không GPU). Dữ liệu và khóa không nằm trong image:
`fwdata` mount vào `/fwdata` (đọc ghi: index, chat, log), `.env` gốc repo đọc lúc chạy qua
`env_file`. Container chạy bằng uid:gid của bạn nên file ghi vào `fwdata` vẫn là của bạn. Server
giống `scripts/console/console-demo.sh`: `--lock --chat`, chỉ mở trên `127.0.0.1` của máy.

Chạy từ gốc repo. Build:

```bash
docker compose -f docker/console/compose.yaml build
```

Dựng lại index (một lần sau khi dữ liệu hoặc `docs/` đổi; `docs/` là bản trong image, nên build lại
trước):

```bash
docker compose -f docker/console/compose.yaml run --rm console fw console index
```

Chạy server rồi mở `http://127.0.0.1:4178/#/tasks`:

```bash
docker compose -f docker/console/compose.yaml up -d
```

Xem log và dừng:

```bash
docker compose -f docker/console/compose.yaml logs -f
```

```bash
docker compose -f docker/console/compose.yaml down
```

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `PORT` | `4178` | Cổng trên `127.0.0.1`. Container nghe cùng cổng, vì server chỉ nhận `Host` là `127.0.0.1:<cổng của nó>`. Đổi cổng khi 4178 đang có console khác, ví dụ `PORT=4196`. |
| `FW_DATA` | `<repo>/fwdata` | Thư mục dữ liệu trên máy, mount vào `/fwdata`. Từ worktree, trỏ về `fwdata` của checkout chính. |
| `FW_ENV_FILE` | `<repo>/.env` | File có `CKEY_*` cho chat hosted. Không có file thì chat dùng provider đã lưu trong `fwdata/console/config`. |
| `FW_UID`, `FW_GID` | `1000` | Chủ của file ghi vào `fwdata`. Máy có uid khác 1000 thì đặt `FW_UID=$(id -u) FW_GID=$(id -g)`. |
| `CONSOLE_MEM_LIMIT` | `2g` | Trần RAM của container. |
| `TZ` | `Asia/Ho_Chi_Minh` | Múi giờ của container (image có sẵn tzdata). Quyết định giờ trong bản ghi chat, lúc file chat theo ngày sang file mới và giờ "built at" của index; mặc định +07:00 như khi chạy trực tiếp (image gốc chạy UTC, lệch 7 giờ). |

Ghi chú:

- Video eval (`fwdata/tray/eval`, khoảng 4 GB) phát thẳng từ mount bằng Range request, không chép vào image.
- `scripts/console/console-demo.sh check` không thấy server trong container (nó tìm pid bằng `ss -p`, còn cổng thuộc docker-proxy của root). Phần kiểm tra HTTP của script vẫn đúng với container.
- Symlink tuyệt đối trong `fwdata` trỏ ra ngoài thư mục mount sẽ gãy trong container.
- Bản ghi pipeline giữ đường dẫn tuyệt đối của máy đã ghi (`mp4` trong `bundle.json` egocentric là `/home/<user>/<repo>/fwdata/...`). Index tìm lại cùng file dưới `/fwdata` bằng `paths.rebase` rồi vẫn qua `guard` và `deid_only`, nên poster của video đã che danh tính có cả khi dựng trong container (test `test_ego_poster_from_bundle_written_under_another_root`).
- Chat qua rtx3060 (`CHAT=nemotron`, tunnel SSH) không có trong image; container dùng gateway hosted trong `.env`. Dữ liệu demo là `public`; dữ liệu `restricted` hoặc `internal` không bao giờ gửi tới API hosted.
- Nếu mỗi lần gọi hosted từ container mất khoảng 60 giây, nguyên nhân là IPv6 của máy bị chặn. Bridge mặc định của Docker không có IPv6 nên thường không gặp; lần thử 29/11/2026 một câu chat mất khoảng 3 giây.

## Dataset catalogue

- Rows come from dataset cards (`schema: dataset-card/1`) laid over the hand-written seed
  `src/flywheel/console/seed/catalog.yaml`. Cards are read from
  `$FW_ROOT/datasets/*/cards/*.yaml` (store cards) and `$FW_ROOT/datasets/_cards/*.yaml`
  (loose cards); nothing under `fwdata/` is written.
- A card wins over the seed row with the same `id`, or over the row whose `card:` field names
  it (that row keeps its seed id, e.g. `ALL`, `S70`). A card without a row adds one. The seed
  keeps `title`, `size` and the viewer hints (`lerobot`, `ego_viewer`); rows without a card
  (egocentric, pipeline, eval conditions, bench copies, old cuts) stay as written.
- `fw console index` stops on an invalid card and names file and field; the server skips a bad
  card instead. Cards live outside git, so a machine or CI without cards gets the seed alone.
- Jobs that ingest a dataset take `data_class`, `license` and `source_detail` from its card;
  without a card `data_class` is `restricted` and `license` is `unknown`.

## Rules

- Binds `127.0.0.1` (in Docker `0.0.0.0` inside the container, published on the host's
  `127.0.0.1` only). Every request needs a `Host` of `127.0.0.1:<port>` or `localhost:<port>`,
  and a POST an `Origin` that is the console itself.
- Chat model: by default Nemotron in the Ollama of `rtx3060`, reached at `http://127.0.0.1:11435`
  (SSH tunnel). The server opens the tunnel and loads the model when it starts.
- Another model is opt-in, by environment only (Hiếu, 16/11/2026): `FW_CHAT_BASE_URL` (any
  OpenAI chat-completions server, called with the `openai` library), `FW_CHAT_MODEL`,
  `FW_CHAT_API_KEY`, `FW_CHAT_NAME`. Example: `FW_CHAT_BASE_URL=https://openrouter.ai/api/v1`.
  The key is never written to a file or a log.
- A server that is not on this machine is hosted. While a hosted model answers, the chat tools
  do not see catalog rows whose `data_class` is not `public` (design 27/10 section 8.4).
- Writes only under `$FW_ROOT/console/`; never reads `vault/` or `holdout` paths.
- Egocentric frames only from `*.deid.mp4`.
- Every path comes from `flywheel.console.paths.ConsolePaths`.
- No imports of other lanes, adapters or heavy runtimes (import-linter contract).
