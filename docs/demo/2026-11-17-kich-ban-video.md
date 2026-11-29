# Kịch bản quay video demo · Humanoid Data Flywheel (17/11/2026)

| Ngày | Phiên bản | Nội dung | Người viết |
|---|---|---|---|
| 29/11/2026 | 1.0 | Viết lại theo console ngày 29/11/2026 (server 4178, bản `75cbb7c4`) và yêu cầu của Hiếu: trình bày trên website, lấy run M của vòng đồ gá (`tray-jig-r1`, vòng mặc định) làm trục; vòng 1 là nơi tìm ra lỗi bước đặt. Cảnh 3 mở tập train của M; cảnh 7 mới là video lượt thành công và lượt hỏng của M (thay cảnh "Theo chân một lỗi"); cảnh 8, 9 đổi chỗ chẩn đoán và vòng dữ liệu; cảnh 11 dùng `#/report`, `#/base`, `#/eval` vì trang Baseline không còn ba cột; cảnh 12 dùng câu K1 và S1 của danh sách kiểm 28/11, bỏ tên model và dịch vụ. Route và màn hình của mọi cảnh mở lại trên 4178. Số theo console, [tray-jig.md](../he/tray-jig.md) và [tray.md](../he/tray.md); hai vòng chỉ đặt cạnh nhau. Đếm lại thời lượng bằng script (chữ Latin đếm theo âm tiết). Mục 6 rút gọn, trỏ về danh sách kiểm 28/11 | Hiếu (soạn với Claude) |
| 28/11/2026 | 0.9 | Mục 6 về bật server, chat và những gì không được lộ được thay bằng [danh sách kiểm 28/11](2026-11-28-checklist-quay.md); lời nói các cảnh chưa soát lại theo câu chữ mới | Hiếu (soạn với Claude) |
| 19/11/2026 | 0.8 | Bỏ khỏi dòng change log 0.2 cặp số của kết quả không trình bày (quyết định 16/11/2026); lệnh bật server dùng `$PWD/fwdata` thay cho đường dẫn máy; ghi chú rằng với model hosted, chat chỉ thấy dữ liệu `public` và không có tool đọc job, log, phát hiện QA, video người | Hiếu (soạn với Claude) |
| 17/11/2026 | 0.7 | Trợ lý ở cảnh 12 chạy bằng model Nemotron của NVIDIA qua dịch vụ OpenRouter (quyết định của Hiếu), không còn là model tự host. Sửa lời cảnh 12, bảng yêu cầu, bảng nguồn và danh sách kiểm (cách bật server, giới hạn lượt gọi mỗi ngày của gói miễn phí) | Hiếu (soạn với Claude) |
| 16/11/2026 | 0.6 | Theo quyết định của Hiếu ngày 16/11/2026: không trình bày kết quả thi lại của bản sau vòng 1. Bỏ mọi câu và số về kết quả đó (cảnh 1, 8, 9, 11, 12) và các dòng nguồn tương ứng; cảnh 9 còn ba màn; cảnh 11 nói vòng sửa lỗi là phần chưa chứng minh; cảnh 12 đổi câu hỏi cho trợ lý. Website nói "không trình bày", không nói "chưa chạy". Đếm lại thời lượng | Hiếu (soạn với Claude) |
| 16/11/2026 | 0.5 | Cả 13 cảnh quay trên một server: bản khóa chạy thêm cờ `--chat` (`fw console serve --lock --chat`) giữ chat và vẫn từ chối mọi việc ghi. Server tự nối và nạp model khi khởi động. Sửa cảnh 12 và danh sách kiểm; lời nói không đổi | Hiếu (soạn với Claude) |
| 16/11/2026 | 0.4 | Theo website mới: trang đầu là "Các task" (`#/tasks`), trang Tổng quan có dải sáu bước, thêm trang "Video người → dữ liệu" (`#/egoflow`). Cảnh 1 mở từ trang task; cảnh 3 thêm một câu về 21 khớp bàn tay; cảnh 9 và 10 rút gọn; thêm cảnh 12 "Hỏi trợ lý về kết quả" (chatbot Nemotron, quay ở bản không khóa); cảnh kết thành cảnh 13 và thêm câu về thêm task. Đếm lại thời lượng: 14:18. Đã mở lại cả 25 trang của kịch bản trên bản khóa, không trang nào lỗi | Hiếu (soạn với Claude) |
| 15/11/2026 | 0.3 | Site dựng lại theo quy trình: các trang kể chuyện nằm trong mục "Báo cáo vòng". Đổi đường dẫn: `#/home?s=N` thành `#/report?s=N`, `#/loop?tab=cost` thành `#/cost`, bước 2 là `#/qa`. Lời nói không đổi. Chưa quay thử lại từng cảnh trên site mới | Hiếu (soạn với Claude) |
| 15/11/2026 | 0.2 | Sửa sau khi site xong và sau lượt soát số: thêm "khay nằm trên bàn B 50/60 so với 43/60" (cảnh 6); thay một cặp số đo ở cảnh 11 (bản 0.6 bỏ cả hai cặp, nên không ghi lại ở đây); sửa câu về 2 441; bỏ "0 giờ người"; cột màn hình theo route thật; đếm lại thời lượng; bảng việc mở thành bảng đã kiểm | Hiếu (soạn với Claude) |
| 15/11/2026 | 0.1 | Bản đầu: 12 cảnh, lời nói đầy đủ, nguồn từng số, danh sách kiểm trước khi quay | Hiếu (soạn với Claude) |

Video quay màn hình website Flywheel Console, tối đa 15 phút. (bản 1.0) Cả 13 cảnh quay trên server khóa có chat ở cổng 4178, bật theo [danh sách kiểm 28/11](2026-11-28-checklist-quay.md): mọi việc ghi bị từ chối, chat vẫn trả lời. Video trình bày trên chính website, lấy run M của vòng đồ gá (`tray-jig-r1`, vòng mặc định) làm trục: tập train của M, kết quả mới nhất, video lượt thành công và lượt hỏng, và khả năng của trợ lý phân tích. Vòng 1 (`tray-r1`) là nơi tìm ra lỗi ở bước đặt; video chỉ mở vòng đó ở trang Thiết kế (cảnh 2), ở bước sáu (cảnh 9) và ở sổ chi phí (cảnh 10). Số của hai vòng chỉ đặt cạnh nhau, không xếp hạng. Script thuyết trình cho phiên dịch ở [file riêng](2026-11-17-script-thuyet-trinh.md); file đó chưa cập nhật theo bản này.

## 1. Yêu cầu của ban tổ chức và chỗ trả lời

Yêu cầu nguyên văn: "Video tối đa 15 phút giải thích và demo sản phẩm. Cần nêu rõ được các vấn đề sau: INPUT - OUTPUT của quy trình, ENVIRONMENT và các DEVICES đi cùng, các yêu cầu về DATA, RESOURCE và quá trình xử lý của sản phẩm/dịch vụ."

| Mục | Cảnh chính | Cảnh nhắc lại |
|---|---|---|
| INPUT - OUTPUT | 2 (Thiết kế) | 3, 6, 9 |
| ENVIRONMENT | 2 | 12 (model của trợ lý, gọi qua API) |
| DEVICES | 2 | 5 |
| DATA | 3 (Bước 1, tập train run M) | 4 |
| RESOURCE | 2 | 5, 10 |
| Quá trình xử lý | 3–9 (sáu bước, video của M) | 1, 11, 12 |

## 2. Thông điệp và giọng

- (bản 1.0) Trục của video là run M trên cảnh đồ gá: tập train 1 037 tập, 100 000 bước, 136/180 lượt thành công, video lượt thành công và lượt hỏng. Vòng 1 là nơi hệ thống tìm ra robot hỏng ở bước đặt; vòng đồ gá nhắm đúng bước đó.
- Ba phần, theo đúng thứ tự: cái đã chạy tốt (hệ thống đo, kiểm định, run M) → cái chưa chứng minh (cả bài chưa đạt mốc 80 %, mức 2 chưa đạt mốc 70 %, chưa có run đối chứng K; kết quả thi lại của bản sau vòng 1 không trình bày) → việc tiếp theo, đều là đề xuất.
- Hai vòng khác cảnh, bộ chấm, tập eval và số bước: chỉ đặt cạnh nhau, không nói "tốt hơn", "tăng", "cao nhất" giữa hai vòng. "Cao nhất" chỉ dùng trong một vòng.
- "Đạt mốc" chỉ dùng khi cận dưới của khoảng tin cậy vượt mốc (luật [tray-jig.md](../he/tray-jig.md) mục 2).
- Từ nhà máy, dùng ít và đúng nghĩa: PDCA (cảnh 2), kiểm tra đầu vào (Agent QA/QC, cảnh 4), kế toán chi phí (sổ chi phí, cảnh 10).
- Trợ lý (cảnh 12) được giới thiệu đúng mức: mã tra số, mọi số đối chiếu nguồn, câu trả lời là đề xuất. Không đọc và không để lộ tên model hay tên cổng gọi model.
- Không dùng từ quảng cáo. Mọi kết quả có mẫu số. Cảnh 1 nói một lần "sơ bộ, đo trong mô phỏng" cho cả video; trang `#/eval` ghi giới hạn "một seed train, một lần train, trong mô phỏng" cạnh số của M.
- Ba số đã sửa sau khi nộp slide (2 441 bài, "chưa tới 10 USD", "tăng 28 lần") không còn đọc trong video (bản 1.0, để giữ thời lượng); không được nhắc lại số cũ của slide.

## 3. Cách tính thời lượng

- Tốc độ nói 130 âm tiết một phút. Số đọc thành chữ rồi mới đếm (ví dụ "2 376" là 7 âm tiết, "75,6" là 5). (bản 1.0) Chữ Latin đếm theo âm tiết khi đọc to ("INPUT" 2, "ENVIRONMENT" 4, "video" 3, "CU" 2), nên cùng một lời nói ra nhiều âm tiết hơn cách đếm của bản 0.9. Đếm bằng script `narration.py` (trong thư mục làm video, không nằm trong repo), không đếm tay.
- Thời lượng một cảnh = số âm tiết × 60 / 130, làm tròn tới giây, cộng 2 giây chuyển màn. Trong video, lời nói bắt đầu ở giây thứ 1 của cảnh và hết trước cuối cảnh 1 giây; phụ đề chia theo câu, độ dài mỗi câu tỉ lệ với số âm tiết.
- Cảnh 12 (trợ lý) quay theo thời gian thật; phần chờ câu trả lời được tua nhanh khi dựng để cảnh khớp thời lượng của lời nói.
- Tổng: **1676 âm tiết**, lời nói **12:53**, cả video **13:19** (13 lần chuyển màn × 2 giây). Còn 1:41 dự phòng tới mốc 15:00.

| Cảnh | Tên | Bắt đầu | Kết thúc | Số âm tiết | Lời nói (giây) |
|---|---|---|---|---|---|
| 1 | Mở đầu: một câu ý tưởng | 0:00 | 1:11 | 150 | 69 |
| 2 | Thiết kế: đầu vào, đầu ra, môi trường, thiết bị, tài nguyên | 1:11 | 2:49 | 209 | 96 |
| 3 | Bước 1 · Dữ liệu: tập train của run M | 2:49 | 3:59 | 147 | 68 |
| 4 | Bước 2 · Agent QA/QC | 3:59 | 4:50 | 106 | 49 |
| 5 | Bước 3 · Dạy run M | 4:50 | 5:24 | 69 | 32 |
| 6 | Bước 4 · Thi run M, chấm 7 bước | 5:24 | 6:35 | 150 | 69 |
| 7 | Video của run M: lượt thành công và lượt hỏng | 6:35 | 7:31 | 116 | 54 |
| 8 | Bước 5 · Kiểm hệ thống, chẩn đoán | 7:31 | 8:16 | 93 | 43 |
| 9 | Bước 6 · Lỗi → Dữ liệu (vòng 1 tìm ra lỗi bước đặt) | 8:16 | 9:16 | 126 | 58 |
| 10 | Sổ chi phí | 9:16 | 10:00 | 92 | 42 |
| 11 | Đã chứng minh, chưa chứng minh, việc tiếp theo | 10:00 | 10:56 | 118 | 54 |
| 12 | Trợ lý phân tích: hỏi về run M | 10:56 | 12:22 | 181 | 84 |
| 13 | Mở rộng và kết | 12:22 | 13:19 | 119 | 55 |
| | **Tổng** | 0:00 | 13:19 | **1676** | **773** |

## 4. Kịch bản từng cảnh

Các đường dẫn (route) dưới đây đã mở trên server 4178, bản `75cbb7c4`, ngày 29/11/2026. Vòng đang chọn hiện ở ô "VÒNG" trên thanh trên; đổi vòng bằng ô này hoặc bằng lối nối hai chiều trên Tổng quan và Báo cáo vòng.

### Cảnh 1 · Mở đầu: một câu ý tưởng

| Trường | Nội dung |
|---|---|
| Thời gian | 0:00–1:11 (71 giây) |
| Màn hình | Mở ở `#/tasks` ("Chọn bài toán"): hai thẻ Bê khay và Gắp vật giữa hai bàn. Không bấm gì trong 4 giây đầu. Khi nói "video đi theo bài toán bê khay", bấm "Tiếp tục →" của thẻ Bê khay sang `#/home`: ô "VÒNG" ghi `tray-jig-r1`, dải trên ghi "M: 136/180 lượt thành công (75,6%, sơ bộ)". Khi nói "Đội đã chạy hai vòng", rê chuột lên dải "← Từ phân tích vòng 1: mang tới bàn B 50/60 nhưng đặt đúng 10/60" (không bấm). Cuối cảnh cuộn xuống vòng "Sáu bước của vòng đang chọn" và rê chuột qua 6 nút theo chiều kim đồng hồ. |
| Lời nói | Xin chào quý vị. Chúng tôi là đội ilovephysicalintelligence, với sản phẩm Humanoid Data Flywheel. Đây là Flywheel Console. Mỗi kỹ năng của robot là một bài toán, và mọi bài toán đi qua cùng sáu bước. Video đi theo bài toán bê khay. Ý tưởng nằm trong một câu: robot hỏng ở đâu, thu dữ liệu đúng chỗ đó. Robot thi trong nhà máy ảo. Hệ thống tìm đúng bước robot hỏng, kiểm lỗi hệ thống trước, rồi mới thu dữ liệu cho bước đó, và ghi chi phí của từng việc. Đội đã chạy hai vòng. Vòng một tìm ra robot hỏng ở bước đặt khay. Vòng hai, trên cảnh có đồ gá, nhắm đúng bước đó bằng model mới tên run M. Mọi số là sơ bộ, đo trong mô phỏng. |
| Mục của BTC | Ý tưởng; quá trình xử lý (tóm tắt một câu) |
| Số âm tiết | 150 |

### Cảnh 2 · Thiết kế: đầu vào, đầu ra, môi trường, thiết bị, tài nguyên

| Trường | Nội dung |
|---|---|
| Thời gian | 1:11–2:49 (98 giây) |
| Màn hình | `#/design?round=tray-r1` (trang Thiết kế của vòng đồ gá chưa có số, trang tự đưa lối "Chuyển sang Vòng 1"). Cuộn chậm theo lời nói qua bốn khối: "Đầu vào bài toán", "Đầu ra & hiện vật", "Môi trường mô phỏng & robot", "Thiết bị tính toán", rồi "Định mức tài nguyên". Rê chuột lên ô "Máy rtx3060", "GPU train (Colab)", "Giờ máy sinh và QA". Không mở "Nguồn". Hết cảnh, đổi ô "VÒNG" về `tray-jig-r1`. |
| Lời nói | Trang Thiết kế trả lời năm yêu cầu của ban tổ chức, với số của vòng một. INPUT, tức đầu vào: mô tả bài toán, bài mẫu robot do máy sinh trong mô phỏng, video người, và teleop. OUTPUT, tức đầu ra: model đã dạy, điểm theo bảy bước cho biết robot hỏng ở đâu, đề xuất dữ liệu cần thu, và phép so sánh các cách dạy. ENVIRONMENT, tức môi trường: robot Unitree G1, model Ψ₀, trình mô phỏng SIMPLE chạy MuJoCo, dữ liệu chuẩn LeRobot. DEVICES, tức thiết bị: laptop chạy console, máy RTX 3060 sinh dữ liệu và chạy lượt thi, GPU Colab để dạy và chạy model, và camera gắn đầu để quay video người. RESOURCE, tức tài nguyên, tính bằng CU của Colab, giả định 0,1 USD một CU. Mỗi lần dạy ở vòng một tốn khoảng 74 đến 78 CU; sinh và kiểm 181 bài mẫu mất 1,8 giờ máy. |
| Mục của BTC | INPUT, OUTPUT, ENVIRONMENT, DEVICES, RESOURCE, quá trình xử lý (giới thiệu) |
| Số âm tiết | 209 |

### Cảnh 3 · Bước 1 · Dữ liệu: tập train của run M

| Trường | Nội dung |
|---|---|
| Thời gian | 2:49–3:59 (70 giây) |
| Màn hình | `#/home`, cuộn tới khối "Ba dòng dữ liệu nuôi bánh đà" (Egocentric 161, Synthetic S1 1.247, Synthetic S2 968), rê chuột dọc ba thanh. Bấm "Mở thư viện dữ liệu →" sang `#/data`, cuộn tới dòng "Tập train run M · 4 phần, lọc ≤ 3 cm, ≤ 5° (1037)" và bấm vào nó: `#/data/M` ghi 1.037 episode, 948.639 khung, LeRobot v2.1, `public`. Bấm tab "Nguồn gốc" để thấy bốn phần → M. Khi nói câu về video người, mở `#/egoflow`: 379 clip đầu vào, đã xuất 317, dây chuyền 7 bước. |
| Lời nói | Bước một: nạp và chuẩn hóa dữ liệu về chuẩn LeRobot. Bài toán bê khay có 2 376 tập, khoảng 19 giờ, phần lớn là bài mẫu máy sinh trong mô phỏng, chỉ tốn giờ máy. Đội có 0 tập teleop của việc này, vì teleop tốn giờ người. Đây là tập train của run M: 1 037 tập, gần 950 nghìn khung hình, ghép từ bốn phần: 498 tập đầy đủ trên cảnh đồ gá, và 539 bản cắt riêng đoạn đặt khay, đúng bước robot hay hỏng. Video người đi qua dây chuyền bảy bước, bắt đầu bằng che danh tính: 379 clip vào, 317 clip được xuất. |
| Mục của BTC | DATA; INPUT; quá trình xử lý bước 1 |
| Số âm tiết | 147 |

### Cảnh 4 · Bước 2 · Agent QA/QC

| Trường | Nội dung |
|---|---|
| Thời gian | 3:59–4:50 (51 giây) |
| Màn hình | `#/qa`: rê chuột dọc "Ma trận kiểm tra × nguồn dữ liệu", dừng ở hàng `hand_out_of_frame` và `segment_ambiguous`. Không cuộn xuống phần "Hiện vật đầu vào" (có tên log train). Quay lại `#/data/M`, bấm tab "Chất lượng": "1037 kept, 143 dropped". |
| Lời nói | Bước hai: Agent QA/QC, tức kiểm định viên tự động, giống khâu kiểm tra đầu vào ở nhà máy. Ma trận này đếm số tập bị gắn cờ theo từng tiêu chí và từng nguồn. Khi đội cố ý cấy lỗi vào bản sao dữ liệu, lớp kiểm bằng mã bắt được 30 trên 30 lỗi và báo nhầm 0 trên 40 lần. Với tập train của run M, bộ lọc chỉ giữ tập đặt lệch không quá 3 cm và 5 độ: giữ 1 037, bỏ 143. |
| Mục của BTC | DATA (chất lượng); quá trình xử lý bước 2 |
| Số âm tiết | 106 |

### Cảnh 5 · Bước 3 · Dạy run M

| Trường | Nội dung |
|---|---|
| Thời gian | 4:50–5:24 (34 giây) |
| Màn hình | `#/runs`: dòng M (1.037 episode · 948.639 khung, 100.000 / 100.000 bước), đường cong loss. Rê chuột dọc đường cong, rồi qua bảy ô "Độ hội tụ Loss theo 7 nhóm khớp điều khiển". Không mở "Đoạn cuối nhật ký huấn luyện". |
| Lời nói | Bước ba: dạy Ψ₀, model của nhóm tác giả, đã học trước từ video người. Đội giữ nguyên bước này. Run M dạy tiếp 100 000 bước trên GPU L4 của Colab, tốn 56,15 CU. Loss của cả bảy nhóm khớp đều giảm. Nhưng robot có làm được việc không thì phải thi mới biết. |
| Mục của BTC | RESOURCE (GPU, CU); DEVICES; quá trình xử lý bước 3 |
| Số âm tiết | 69 |

### Cảnh 6 · Bước 4 · Thi run M, chấm 7 bước

| Trường | Nội dung |
|---|---|
| Thời gian | 5:24–6:35 (71 giây) |
| Màn hình | `#/eval` (vòng `tray-jig-r1`): bốn thẻ luật (Cả bài 75,6 % · Chưa đạt mốc 80 %; Mức 1 85,6 % · Đạt mốc 70 %; Mức 2 65,6 % · Chưa đạt mốc 70 %; Qua bước đặt 89,4 % · Đạt mốc 50 %), rê chuột qua từng thẻ theo lời nói. Cuộn tới bảng "So sánh 60 lượt: run M (lượt 0) và bốn run vòng 1", rê chuột dọc hàng "Thành công (≤ 5 cm)" rồi dừng ở dòng chú thích "M khác cảnh (jig2) và bộ chấm (bản 2), chỉ đặt cạnh nhau". |
| Lời nói | Bước bốn: thi và chấm bảy bước. Run M thi 60 điều kiện, hai mức khó, mỗi điều kiện ba lượt: 180 lượt. Thành công là khay lệch không quá 5 cm và xoay không quá 10 độ. Kết quả: 136 trên 180 lượt, 75,6 phần trăm. Luật đọc viết trước khi thi, đọc ở cận dưới khoảng tin cậy. Cả bài là 70 đến 81 phần trăm, chưa đạt mốc 80. Mức một đạt mốc 70; mức hai chưa đạt. Bước đặt qua 89,4 phần trăm. Đặt cạnh vòng một trên 60 lượt: M thành công 47 lượt, bốn bản của vòng một từ 5 đến 10 lượt. Hai vòng khác cảnh và bộ chấm, nên chỉ đặt cạnh nhau. |
| Mục của BTC | OUTPUT (bảng điểm, luật đọc); quá trình xử lý bước 4 |
| Số âm tiết | 150 |

### Cảnh 7 · Video của run M: lượt thành công và lượt hỏng

| Trường | Nội dung |
|---|---|
| Thời gian | 6:35–7:31 (56 giây) |
| Màn hình | `#/sim` (Thư viện mô phỏng, tab "Kết quả chạy thử đánh giá (180 rollout)"). Ô lọc kết quả chọn "Chỉ lượt thành công (136)", bấm "▶ Xem video" ở thẻ đầu, để chạy khoảng 8 giây. Đổi ô lọc sang "đặt lệch (28)", bấm "▶ Xem video" ở thẻ đầu, khoảng 6 giây. Rồi bấm "So 3 lượt lặp →" của thẻ L1 · seed 1000100 sang `#/follow?level=1&seed=1000100`: ba lượt lặp của cùng điều kiện, #0 Thành công 3,48 cm, #1 đặt lệch 6,93 cm, #2 khay nghiêng. Cuộn tới "Video 3 lượt lặp" và cho ba video chạy cùng lúc tới hết cảnh. |
| Lời nói | Đây là video của chính các lượt thi đó. Một lượt thành công: robot tới bàn A, cầm khay, nhấc lên, mang sang bàn B, đặt khay vào đồ gá, buông tay và đứng thẳng. Một lượt hỏng vì đặt lệch: robot tới đúng bàn, nhưng hạ khay khi còn lệch ngoài vùng đồ gá tự dẫn. Trang Theo một ca đặt ba lượt lặp của cùng một điều kiện cạnh nhau. Lượt đầu thành công, lệch 3,5 cm. Lượt hai đặt lệch 6,9 cm. Lượt ba hỏng vì khay nghiêng. Cùng điều kiện mà kết quả khác nhau, nên mỗi điều kiện thi ba lượt. |
| Mục của BTC | OUTPUT (video, điểm theo bước); quá trình xử lý bước 4 |
| Số âm tiết | 116 |

### Cảnh 8 · Bước 5 · Kiểm hệ thống, chẩn đoán

| Trường | Nội dung |
|---|---|
| Thời gian | 7:31–8:16 (45 giây) |
| Màn hình | `#/diagnose` (vòng `tray-jig-r1`): biểu đồ "Các cụm thất bại đã gom" (11 cụm), rồi bảng cụm. Rê chuột lần lượt lên các nhãn "ĐẶT SÁT ĐÍCH", "GIẢ THUYẾT CỦA MODEL", "CHỐT BỘ CHẤM QUÁ CHẶT", "THIẾU TÍN HIỆU ĐO", "CHƯA CÓ LUẬT GIẢI THÍCH". |
| Lời nói | Bước năm: kiểm hệ thống và chẩn đoán. Robot hỏng có thể vì model còn yếu, nhưng cũng có thể vì bộ chấm sai hoặc thiếu tín hiệu đo. Thu dữ liệu cho lỗi hệ thống thì mất tiền mà robot không tốt lên. 44 lượt hỏng của run M được gom thành 11 cụm, mỗi cụm có một giả thuyết: đặt sát đích, lỗi điều khiển của model, bộ chấm quá chặt, hay thiếu tín hiệu đo. Cụm chưa có luật giải thích thì để chưa rõ, không đoán. |
| Mục của BTC | Quá trình xử lý bước 5 |
| Số âm tiết | 93 |

### Cảnh 9 · Bước 6 · Lỗi → Dữ liệu (vòng 1 tìm ra lỗi bước đặt)

| Trường | Nội dung |
|---|---|
| Thời gian | 8:16–9:16 (60 giây) |
| Màn hình | `#/loop` (vòng `tray-jig-r1`): sơ đồ bốn nút, nút 04 "Mô hình vòng mới —", dòng "chưa có run sau vòng". Mở `#/home`, bấm dải "← Từ phân tích vòng 1…": console chuyển sang vòng `tray-r1`. Mở `#/loop`: chuỗi 23 → 290 → 262 → 261 → 204 → 181 và dòng "Kết quả thi lại của lượt này không trình bày ở bản demo." Rê chuột dọc chuỗi. Không mở "Bảng số liệu". |
| Lời nói | Bước sáu: lỗi thành dữ liệu. Vòng đồ gá chưa có run sau vòng, nên ta xem bước này ở vòng một. Ở vòng một, robot mang khay tới bàn B 50 trên 60 lượt, nhưng đặt đúng chỉ 10 lượt. Chẩn đoán chọn 23 lượt hỏng. Quanh các tình huống đó, máy sinh 290 lượt mẫu, rồi lọc qua ghi, kiểm định và chất lượng, còn 181 bài mẫu. Đây là chuỗi lọc dữ liệu, chưa phải kết quả của robot; kết quả thi lại không trình bày trong video này. Từ lỗi bước đặt, đội mở vòng đồ gá với dữ liệu riêng cho bước đặt: tập train của run M. |
| Mục của BTC | OUTPUT (đề xuất dữ liệu cần thu); quá trình xử lý bước 6 |
| Số âm tiết | 126 |

### Cảnh 10 · Sổ chi phí

| Trường | Nội dung |
|---|---|
| Thời gian | 9:16–10:00 (44 giây) |
| Màn hình | `#/cost` (vòng `tray-r1`): ô "Chi phí vòng Failure → Data 109,22 CU ~10,91 USD" và ba dòng 8,55 · 77,27 · 23,4 CU. Đổi ô "VÒNG" về `tray-jig-r1`: "Huấn luyện: 56,15 CU ~5,61 USD", "Đánh giá: 6,8 CU ~0,68 USD". Rê chuột dọc bảng "Sổ chi phí theo việc" (cột ước tính, cột thực đo), không dừng ở dòng "Thí nghiệm khác (không trình bày)". |
| Lời nói | Ở giữa vòng là sổ chi phí, như kế toán chi phí. Mỗi việc có một dòng ước tính trước khi chạy và một dòng thực đo sau khi chạy, không ghi đè nhau. Vòng một đo được khoảng 109 CU, tức khoảng 10,9 USD. Vòng đồ gá: dạy run M 56,15 CU, khoảng 5,6 USD; thi 180 lượt 6,8 CU, khoảng 0,7 USD. |
| Mục của BTC | RESOURCE (thực đo, ước tính tách riêng) |
| Số âm tiết | 92 |

### Cảnh 11 · Đã chứng minh, chưa chứng minh, việc tiếp theo

| Trường | Nội dung |
|---|---|
| Thời gian | 10:00–10:56 (56 giây) |
| Màn hình | `#/report` (vòng `tray-jig-r1`): ô "M: lượt thành công 136/180", "Khoảng tin cậy 95 % 70,0% – 81,1%", bốn dòng mốc, dòng "So với vòng 1 chỉ đặt cạnh nhau". Khi nói "chưa có run đối chứng K", mở `#/base`: "Nhánh đối chứng —" và dòng "không có nhánh đối chứng". Khi nói câu về luật đọc, mở `#/eval` và rê chuột lên "Luật đọc kết quả" và dòng "Giới hạn". |
| Lời nói | Tóm lại. Đã chứng minh: hệ thống chạy trọn một vòng, chỉ ra robot hỏng ở bước đặt, chặn dữ liệu lỗi trước khi dạy, và ghi chi phí từng việc. Run M thành công 136 trên 180 lượt, mức một đạt mốc 70. Chưa chứng minh: cả bài chưa đạt mốc 80, mức hai chưa đạt mốc 70. M đổi cùng lúc cảnh, dữ liệu và số bước, chưa có run đối chứng K, nên chưa thể nói dữ liệu bước đặt đã giúp. Việc tiếp theo là đề xuất: dạy run K, dạy lại để đo độ nhiễu, và nhắm lỗi đặt lệch ở mức hai. |
| Mục của BTC | Kết quả (đã chứng minh và chưa chứng minh); việc tiếp theo |
| Số âm tiết | 118 |

### Cảnh 12 · Trợ lý phân tích: hỏi về run M

| Trường | Nội dung |
|---|---|
| Thời gian | 10:56–12:22 (86 giây) |
| Màn hình | Vòng `tray-jig-r1`. Mở `#/chat` (mục "Trợ lý phân tích" ở menu trái). Trước khi quay: "Phiên làm việc" → "+ Phiên mới". Không bấm "Thiết lập API" và không mở trang cấu hình chat. (1) Chế độ "Hỏi nhanh", gõ câu K1 của [danh sách kiểm 28/11](2026-11-28-checklist-quay.md) mục 2: "Run M đạt mốc ở những mức nào?", chờ trả lời xong. (2) Chuyển "Phân tích sâu", gõ lần lượt ba câu S1, mỗi câu chờ trả lời xong: "Phân tích lỗi đặt lệch của M" → "Lỗi này tập trung ở những seed hay điều kiện nào?" → "Mở video lượt tệ nhất cho tôi". (3) Sau câu cuối, bấm mở khối "Quá trình suy luận · N bước · M số đã đối chiếu" một lần, rê chuột qua các bước, rồi gập lại. Gõ tay ở tốc độ người; phần chờ được tua nhanh khi dựng. |
| Lời nói | Console có một trợ lý phân tích, dùng một model ngôn ngữ lớn gọi qua API; chỉ dữ liệu công khai được gửi đi. Trợ lý không trả lời từ trí nhớ: mã tra số từ chỉ mục, và mọi số được đối chiếu với nguồn. Hỏi nhanh: run M đạt mốc ở những mức nào? Trợ lý trả lời 136 trên 180 lượt, chưa đạt mốc 80; mức một đạt mốc 70; mức hai chưa đạt; bước đặt đạt mốc 50. Chuyển sang phân tích sâu, tôi hỏi về lỗi đặt lệch của M. Câu sau không nhắc lại M, nhưng trợ lý vẫn giữ đúng đối tượng và chỉ ra các điều kiện, các seed hỏng nhiều nhất. Tôi xin video lượt tệ nhất: trợ lý chọn đúng lượt đặt lệch xa nhất và đưa link video. Mở khối quá trình suy luận, ta thấy từng bước tra dữ liệu. Câu trả lời là đề xuất; người quyết định vẫn là đội. |
| Mục của BTC | Quá trình xử lý (đọc kết quả); ENVIRONMENT (model của trợ lý) |
| Số âm tiết | 181 |

### Cảnh 13 · Mở rộng và kết

| Trường | Nội dung |
|---|---|
| Thời gian | 12:22–13:19 (57 giây) |
| Màn hình | `#/tasks`: hai thẻ bài toán, mở "Phân bố dữ liệu, chuỗi bước & quy trình (8 tập)" của thẻ Bê khay; giữ tới hết câu về thêm bài toán. Rồi `#/home`, cuộn tới vòng "Sáu bước của vòng đang chọn"; 10 giây cuối giữ vòng tròn trên màn hình tới hết câu cảm ơn. |
| Lời nói | Cách làm này dùng lại được. Lõi hệ thống nối qua sáu giao diện chuẩn, không gắn với một model, robot hay trình mô phỏng nào. Thêm một kỹ năng là thêm một bài toán: một file mô tả, một bộ chấm và dữ liệu mẫu. Vòng đồ gá đã đổi cảnh và bộ chấm mà sáu bước giữ nguyên. Lộ trình đề xuất: trong ba tháng, dạy một kỹ năng của DENSO từ video DENSO quay, mục tiêu 50 rồi 75 phần trăm lượt thành công; đó là mục tiêu, chưa phải kết quả. Robot hỏng ở đâu, thu dữ liệu đúng chỗ đó. Cảm ơn quý vị đã theo dõi. |
| Mục của BTC | Hướng phát triển; ý tưởng (nhắc lại) |
| Số âm tiết | 119 |

## 5. Nguồn của từng số trong lời nói

(bản 1.0) Mọi số dưới đây đã kiểm trên server 4178 (bản `75cbb7c4`, chỉ mục `fwdata/console/index/`) hoặc trong repo ngày 29/11/2026. Không thêm số nào vào lời nói mà không thêm dòng ở đây.

| Số | Cảnh | Nguồn |
|---|---|---|
| 136/180 lượt thành công, 75,6 %; KTC 70,0–81,1 %; chưa đạt mốc 80 % | 1, 6, 11, 12 | `#/eval`, `#/report`, `#/home`; [tray-jig.md](../he/tray-jig.md) mục 5, quy tắc 1 |
| Mức 1 85,6 % (77/90) đạt mốc 70 %; mức 2 65,6 % (59/90) chưa đạt; bước đặt 89,4 % (161/180) đạt mốc 50 % | 6, 11, 12 | `#/eval`; tray-jig.md mục 5, quy tắc 2 và 3 |
| 60 điều kiện × 3 lượt = 180 lượt; hai mức | 6, 7 | `#/eval` ("Cảnh jig2, 180 rollout, bộ chấm bản 2"); tray-jig.md mục 5 |
| 5 cm, 10 độ | 6 | `#/report` ("lệch ≤ 5 cm, xoay ≤ 10°") |
| Đặt cạnh nhau trên 60 lượt: M 47/60 (lượt 0); vòng 1 từ 5 đến 10/60 | 6 | `#/eval` bảng "So sánh 60 lượt: run M (lượt 0) và bốn run vòng 1"; chú thích "chỉ đặt cạnh nhau" |
| Vòng 1: tới bàn B 50/60, đặt đúng 10/60 | 1, 9 | `#/home` dải "Từ phân tích vòng 1"; [tray.md](../he/tray.md) mục 20.18 bảng "Khay trên bàn B ở cuối lượt" |
| 2 376 tập, khoảng 19 giờ; phần lớn là mô phỏng (S1 1 247, S2 968) | 3 | `#/home` khối "Ba dòng dữ liệu nuôi bánh đà" và "Dữ liệu của bài toán 2.376 episode · 8 tập · 19,39 giờ" |
| 0 tập teleop của việc bê khay | 3 | `#/home` (không có dòng teleop trong phạm vi Bê khay); brief của lead mục 5 (teleop của tác giả là việc khác) |
| Tập train M 1 037 tập, 948 639 khung; 498 đầy đủ (356 + 142) + 539 bản cắt đoạn đặt (377 + 162) | 3, 5 | `#/data/M`; tray-jig.md mục 1 |
| Lọc ≤ 3 cm, ≤ 5°: giữ 1 037, bỏ 143 | 4 | `#/data/M` tab Chất lượng ("1037 kept, 143 dropped"); tray-jig.md mục 1 |
| 379 clip vào, 317 xuất; dây chuyền 7 bước | 3 | `#/egoflow` ("Số clip đầu vào 379", "Đã xuất: 317", "21×2 joints", "Dây chuyền 7 bước") |
| 30/30 lỗi cấy, 0/40 báo nhầm (lớp mã) | 4 | [defect-bench.md](../g0/defect-bench.md) dòng "Lớp code, báo nhầm trên bản sạch \| 0/40 job"; [agent-qa.md](../g0/agent-qa.md) mục 3.2 |
| 100 000 bước, GPU L4, 56,15 CU | 5, 10 | `#/runs`; `#/cost` vòng `tray-jig-r1`; tray-jig.md mục 4 |
| 6,8 CU cho 180 lượt thi | 10 | `#/cost` vòng `tray-jig-r1`; tray-jig.md mục 5 "Chi phí eval" |
| 44 lượt hỏng, 11 cụm | 8 | `#/diagnose`, `#/eval` (bảng phạm vi, "NHÓM LỖI CHÍNH"); tray-jig.md mục 5 quy tắc 7 |
| Ba lượt lặp của mức 1, seed 1000100: #0 thành công 3,48 cm, #1 đặt lệch 6,93 cm, #2 khay nghiêng | 7 | `#/follow?level=1&seed=1000100` |
| Hạ khay khi còn lệch ngoài vùng đồ gá tự dẫn | 7 | tray-jig.md mục 5 ("Lead-in của mặt vát là 4,2 cm… policy hạ khay khi còn lệch ngoài vùng đồ gá tự dẫn") |
| 23 lượt hỏng → 290 lượt sinh → 181 bài mẫu (qua 262, 261, 204) | 2 (181), 9 | `#/loop` vòng `tray-r1`; tray.md 20.16 |
| Vòng 1: khoảng 109 CU, khoảng 10,9 USD | 10 | `#/cost` vòng `tray-r1` ("109,22 CU ~10,91 USD" = 8,55 + 77,27 + 23,4) |
| Mỗi lần dạy ở vòng 1 khoảng 74–78 CU trên A100; 1,8 giờ máy cho 181 bài mẫu | 2 | `#/design?round=tray-r1` ("CU train (thực đo)": 73,979–77,929; "Giờ máy sinh và QA 1,83") |
| 0,1 USD một CU (giả định) | 2, 10 | Deck slide 15, ghi là giả định; `#/cost` quy đổi "~USD" |
| 6 giao diện chuẩn | 13 | Deck slide 16; [03 Kiến trúc](../product/03-architecture.md) mục 5.2 (6 Protocol) |
| mục tiêu 50 % rồi 75 % trong 3 tháng | 13 | Deck slide 16, ghi là mục tiêu |
| thêm bài toán = file mô tả + bộ chấm + dữ liệu mẫu | 13 | `seed/tasks.yaml` của console (`#/tasks` ghi "Chỉ mục: seed/tasks.yaml"); `configs/eval/scorer/` |

Số không dùng vì chưa tìm thấy nguồn trong repo: "thi 60 lượt khoảng 9 CU", "dạy 1 lần khoảng 76 CU" (deck), "922 bước con có nhãn", "×28". Số của trang Huấn luyện "8,4 giờ" là pha huấn luyện của phiên sau, không phải cả run (khoảng 21 giờ, tray-jig.md mục 4), nên lời nói không đọc số giờ.

## 6. Danh sách kiểm trước khi quay

(bản 1.0) Bật server, chat, trình duyệt và những gì không được lộ: theo [danh sách kiểm 28/11](2026-11-28-checklist-quay.md). Phần dưới chỉ ghi những gì riêng cho kịch bản này.

- [ ] Khung quay 1920×1080, zoom 125 % (tương đương khung 1536×864). Ngôn ngữ VI, nền sáng. Tab mới sau khi bật server.
- [ ] Vòng mặc định `tray-jig-r1`. Cảnh 2, 9 và 10 đổi sang `tray-r1` rồi đổi lại; kiểm ô "VÒNG" trước mỗi cảnh.
- [ ] Trước cảnh 12: "Phiên làm việc" → "+ Phiên mới". Nếu một câu trả lời sai số hoặc có cảnh báo, hỏi lại một lần; vẫn sai thì ghi lại và báo người duyệt.
- [ ] Không mở: trang cấu hình chat, nút "Thiết lập API", "Nguồn" có đường dẫn máy, "Đoạn cuối nhật ký huấn luyện", phần "Hiện vật đầu vào" của `#/qa`.
- [ ] Không có trên màn hình: kết quả thi lại của C70_R1 (tên C70_R1 chỉ được hiện ở tên bản cắt và tiến độ train, ví dụ nút 04 của `#/loop` vòng 1 và trang Thiết kế vòng 1); run N, DA-50, `da50-*`, `jig-n*`.

**Đã kiểm trên site** (29/11/2026, server 4178, bản `75cbb7c4`, khóa, tiếng Việt, khung 1536×864)

| Route | Vòng | Site hiện | Ghi chú khi quay |
|---|---|---|---|
| `#/tasks` | – | "Chọn bài toán": thẻ Bê khay (8 tập · 2.376 episode · 2 vòng) và Gắp vật giữa hai bàn (chưa có vòng) | Không còn khối "Thêm task mới" |
| `#/home` | jig | Dải M 136/180, ba ô số, dải "← Từ phân tích vòng 1", vòng sáu bước, "Ba dòng dữ liệu", "Diễn tiến" | Bấm dải "←" để sang vòng 1 |
| `#/design` | vòng 1 | Năm khối đầu vào, đầu ra, môi trường, thiết bị, định mức tài nguyên | Vòng jig: "chưa có dữ liệu cho trang này" |
| `#/data`, `#/data/M` | – | Thư viện; tập "Tập train run M" 1.037 episode, tab Tổng quan, Nội dung, Chất lượng, Nguồn gốc | |
| `#/egoflow` | – | 379 clip vào, 317 xuất, dây chuyền 7 bước | |
| `#/qa` | – | Ma trận tiêu chí × nguồn; "Các lần chạy Agent QA/QC 0" | Không còn ba ô 30/30 · 0/40 · 317/379 |
| `#/runs` | jig | Run M 100.000/100.000 bước, đường cong loss, 7 nhóm khớp | |
| `#/eval` | jig | Bốn thẻ luật, bảng phạm vi, bảng "So sánh 60 lượt", biểu đồ | |
| `#/sim` | jig | 180 rollout, lọc theo mức và kết quả, "▶ Xem video", "So 3 lượt lặp →" | |
| `#/follow?level=1&seed=1000100` | jig | Ba lượt lặp và ba video | |
| `#/diagnose` | jig | 11 cụm, bảng giả thuyết | Vòng 1: 8 cụm, phiếu DA-37, DA-38 |
| `#/loop` | jig / vòng 1 | jig: chưa có run sau vòng; vòng 1: chuỗi 23 → 181 và dòng "không trình bày" | |
| `#/cost` | jig / vòng 1 | jig: 56,15 CU, 6,8 CU; vòng 1: 109,22 CU; sổ theo việc | |
| `#/report`, `#/base` | jig | Báo cáo: M 136/180, KTC, mốc; Baseline: không có nhánh đối chứng | Trang Baseline không còn ba cột đã/chưa chứng minh và lộ trình |
| `#/chat` | jig | "Phiên làm việc", "Hỏi nhanh", "Phân tích sâu" | Có nút "Thiết lập API": không bấm |

Chưa kiểm ở lượt này: câu trả lời của trợ lý cho K1 và S1 trên bản dựng cuối; bản tiếng Anh của các trang.
