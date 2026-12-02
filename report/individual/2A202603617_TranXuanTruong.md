# Báo cáo cá nhân — Day18 Track3: Memory Systems for AI Agent

## Thông tin và cách tái hiện

- Họ và tên: Trần Xuân Trường.
- MSSV: 2A202603617.
- Repository: <https://github.com/XuanTruong28/K5-L3A-Track3-Day18-TranXuanTruong-2A202603617-MemorySystems4Agent>.
- Commit code đã kiểm chứng: `57640f0bbd2ee4bedc29fdbaf7b1ddcf83b29941`.
- Môi trường: Windows 11, Python 3.14.6; pytest 8.4.2, python-dotenv 1.0.1, tabulate 0.9.0.
- Ngày kiểm chứng: 02/12/2026.

Các lệnh cài đặt và chạy tại thư mục gốc repository:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r lab/config/requirements.txt
$env:PYTHONUTF8 = '1'
$env:LAB_FORCE_OFFLINE = '1'
$env:TEMP = Join-Path (Get-Location) 'state/tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
.venv\Scripts\python.exe lab/tools/check_frozen.py
.venv\Scripts\python.exe lab/tools/test_lab.py lab/tests/autograder -q
.venv\Scripts\python.exe lab/tools/test_lab.py lab/tests/student -q
.venv\Scripts\python.exe lab/tools/test_lab.py -q
.venv\Scripts\python.exe lab/src/benchmark.py
.venv\Scripts\python.exe lab/src/benchmark.py
```

Phần bắt buộc chạy offline, không cần API key hoặc dịch vụ ngoài. Thư mục tạm đặt trong `state/tmp` để tránh lỗi quyền truy cập thư mục tạm mặc định trên máy kiểm thử. Kết quả và mã thoát được lưu trong [final-review.txt](../../lab/results/final-review.txt); mã SHA-256 của source và các bằng chứng nằm trong [validation-metadata.json](../../lab/results/validation-metadata.json).

## Thiết kế CP1–CP3

Bài làm sử dụng ba lớp bộ nhớ. Baseline giữ toàn bộ lịch sử trong RAM theo thread, nhớ thông tin trong cùng thread và không đọc hồ sơ khi mở thread mới. Advanced kết hợp lịch sử gần nhất, hồ sơ bền vững `User.md` và summary của phần lịch sử đã nén. Hai agent trả kết quả theo interface `reply(user_id, thread_id, message)`.

Trong [memory_store.py](../../lab/src/memory_store.py), hàm `estimate_tokens()` dùng công thức `T(s) = ceil(len(s.strip()) / 4)`, trả 0 với chuỗi rỗng. Cùng estimator được sử dụng cho cả hai agent và phép đo context. Đây là ước lượng ký tự phục vụ so sánh, không phải tokenizer của model.

`UserProfileStore` ánh xạ mỗi user ID tới `profiles/<sha256(user_id)>/User.md`. Hash giữ riêng các ID khác nhau, kể cả khác chữ hoa/thường trên Windows. Đường dẫn được kiểm tra sau khi resolve để không thoát thư mục profile. Đọc user chưa có file trả chuỗi rỗng; ghi tự tạo thư mục cha; `edit_text()` thay đúng một lần xuất hiện và trả False nếu không tìm thấy. Kích thước hồ sơ được đo bằng byte UTF-8 thực tế.

Hồ sơ lưu các dòng `- key: value` cho tám thuộc tính: tên, nơi ở, nghề nghiệp, style trả lời, mối quan tâm, đồ uống, món ăn và thú cưng. `extract_profile_updates()` chuẩn hóa NFC, nhận khẳng định của người dùng và loại câu hỏi, giả định, câu đùa. Correction thay giá trị hiện tại thay vì nối nghề hoặc nơi ở cũ vào hồ sơ. Địa danh đi họp được xét trong mệnh đề chứa nó, tránh xóa một khẳng định nơi ở độc lập trong cùng câu. Dấu chấm bên trong địa danh như `TP.HCM` được giữ nguyên.

`CompactMemoryManager` đo tổng summary và message. Khi vượt ngưỡng và có lịch sử cũ để nén, manager giữ nguyên các message recent theo `keep_messages`, trộn fact từ summary trước với fact mới và lưu tối đa sáu đoạn trích ngắn. Counter chỉ tăng khi có phần lịch sử cũ thực sự được chuyển vào summary. Cấu hình benchmark mặc định là ngưỡng 600 token, giữ 4 message. Ngưỡng kích hoạt không phải trần cứng khi một message hoặc phần recent quá dài.

Trong [agent_advanced.py](../../lab/src/agent_advanced.py), trình tự xử lý là trích fact, ghi profile, append user, tính prompt, sinh response, append assistant và cộng counter. Profile hiện tại được ưu tiên hơn fact cũ trong summary. Hồ sơ được đọc lại từ file nên khả năng recall không phụ thuộc một dict dùng chung giữa các instance. Thread có owner riêng; tái sử dụng thread của user khác bị từ chối. [agent_baseline.py](../../lab/src/agent_baseline.py) giữ lịch sử và counter theo thread nhưng không tạo hồ sơ bền vững.

## Hai bảng benchmark CP4

Standard gồm 10 conversation, 101 lượt training và 14 câu recall. Long-context Stress gồm 1 conversation, 16 lượt training và 3 câu recall. Kết quả từ [benchmark.txt](../../lab/results/benchmark.txt):

| Standard | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2649 | 11850 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2851 | 18841 | 1.0000 | 5.0000 | 332 | 0 |

| Long-context Stress | Agent tokens only | Prompt tokens processed | Cross-session recall | Response quality | Memory growth (bytes) | Compactions |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 2604 | 21640 | 0.0000 | 0.0000 | 0 | 0 |
| Advanced | 2659 | 8640 | 1.0000 | 5.0000 | 283 | 13 |

Cách tính các chỉ số:

- **Agent tokens only:** cộng `T(user) + T(assistant)` cho mọi lượt training và recall; mỗi message tính một lần.
- **Prompt tokens processed:** cộng context sử dụng trước từng response. Baseline tính toàn bộ lịch sử của thread; Advanced tính profile, summary và recent. User hiện tại đã nằm trong recent nên không được cộng riêng lần nữa.
- **Cross-session recall:** chuẩn hóa NFC/casefold rồi so chuỗi. Đủ tất cả chuỗi kỳ vọng được 1; có một phần được 0.5; không có hoặc expected rỗng được 0. Lấy trung bình các câu recall.
- **Response quality:** `Q = 5 × số chuỗi kỳ vọng xuất hiện / số chuỗi kỳ vọng`; expected rỗng trả 0. Đây là heuristic coverage trong 0–5, không phải đánh giá ngữ nghĩa độc lập.
- **Memory growth:** tổng byte hồ sơ của tất cả user sau suite trừ trước suite; Baseline bằng 0. Chỉ số không tính RAM hoặc kích thước summary.
- **Compactions:** tổng số lần compact của mọi training và recall thread, kể cả compact khi append assistant.

[benchmark.py](../../lab/src/benchmark.py) cấp training thread riêng cho từng conversation và hỏi recall ngay sau conversation đó. Mỗi câu recall dùng một thread mới. Hai agent nhận cùng input và thứ tự; expected chỉ truyền cho scoring. Mỗi suite dùng agent mới và `TemporaryDirectory` riêng; profile được tiếp tục giữa các conversation trong cùng suite. Hai lần chạy trên state sạch cho output giống từng byte, đối chiếu tại [benchmark-repeat.txt](../../lab/results/benchmark-repeat.txt).

## Phân tích và test CP5

Advanced đạt recall 1.0 ở cả hai suite, trong khi Baseline đạt 0 vì các câu recall được hỏi ở thread mới. Kiểm tra tạo lại instance và một Python process riêng xác nhận Advanced đọc được correction từ file; user khác không nhận thông tin của hồ sơ đã học. Bằng chứng: [process-restart.txt](../../lab/results/process-restart.txt).

Ở Standard, prompt của Advanced cao hơn khoảng 59.0% vì hồ sơ phải được đưa vào nhiều thread ngắn. Các thread chưa vượt điều kiện compact mặc định nên không có lần nén. Token hội thoại cũng cao hơn do câu trả lời recall của Advanced có nội dung được nhớ lại.

Ở Stress, Advanced compact 13 lần và giảm prompt khoảng 60.1%, từ 21640 xuống 8640 token ước lượng. Token hội thoại gần nhau nhưng Baseline xử lý lại toàn bộ lịch sử ở mỗi lượt. Profile cuối của Standard là 332 byte, của Stress là 283 byte; khác biệt phản ánh các thuộc tính được học ở hai suite, không phải memory decay.

| Nhóm kiểm tra | Kết quả | Log |
|---|---:|---|
| FROZEN | 39/39 file khớp | [frozen.txt](../../lab/results/frozen.txt) |
| Autograder | 27 pass | [pytest-core.txt](../../lab/results/pytest-core.txt) |
| Test cá nhân | 48 pass | [pytest-student.txt](../../lab/results/pytest-student.txt) |
| Regression | 28 pass | [pytest-regressions.txt](../../lab/results/pytest-regressions.txt) |
| Toàn bộ suite | 95 pass, không skip | [pytest-all.txt](../../lab/results/pytest-all.txt) |

Bốn test trong [test_agents.py](../../lab/tests/student/test_agents.py) kiểm tra: CRUD/edit đúng một lần; compact nhiều lần giữ fact cũ và recent; recall qua instance mới của Advanced so với Baseline; prompt Advanced thấp hơn một nửa Baseline ở luồng dài được tạo cho test. Mỗi test có state riêng và assertion nội dung hoặc counter.

Các test bổ sung trong [test_regressions.py](../../lab/tests/student/test_regressions.py) kiểm tra câu hỏi không dấu hỏi, Unicode NFD, user/path isolation, correction, prompt không đếm đôi, bảo toàn ghi chú, summary và các cách diễn đạt ngoài dataset. Các lỗi kỹ thuật đã xử lý gồm:

| Lỗi | Cách xử lý | Kiểm chứng |
|---|---|---|
| Địa danh `TP.HCM` bị cắt thành `TP` | Giữ dấu chấm bên trong từ, phân biệt với dấu kết câu | Địa danh đầy đủ còn đúng sau ghi/đọc profile và restart |
| Câu có cả nơi ở và nơi đi họp làm mất nơi ở | Phân loại nhiễu theo mệnh đề chứa candidate | Đổi thứ tự mệnh đề vẫn giữ nơi ở; câu chỉ đi họp không ghi đè hồ sơ |
| Correction “không còn là …, giờ là …” giữ nghề cũ | Nhận correction lược chủ ngữ trong ngữ cảnh nghề rõ ràng | Nghề mới được lưu và trả đúng sau restart; câu “Giờ là mùa hè” không đổi nghề |
| Câu hỏi kết thúc bằng dấu chấm bị ghi thành fact | Lọc từ nghi vấn và yêu cầu nhắc lại trước extraction | Câu hỏi không thay nội dung hồ sơ |

Recall theo chuỗi vẫn có thể cho điểm cao khi response chứa cả fact đúng và sai; do đó test correction kiểm tra cả sự có mặt của giá trị mới và sự vắng mặt của giá trị cũ. Summary dựa trên fact và đoạn trích có thể mất chi tiết giữa lịch sử dài. Kết quả offline chứng minh hành vi memory trong phạm vi dữ liệu/test, không đại diện chất lượng mọi hội thoại hoặc chi phí một LLM thực.

## Bonus và tự đánh giá

**B1 — Confidence threshold:** `profile_candidates()` gán điểm heuristic 0.95 cho khẳng định và 0.55 cho câu mở đầu “hình như/có lẽ”. Ngưỡng mặc định 0.7 nhận khẳng định rõ và chặn cập nhật không chắc; hạ xuống 0.5 cho phép cùng cập nhật đó được ghi. Câu hỏi, giả định và câu đùa vẫn bị chặn khi ngưỡng bằng 0. Điểm này chưa được hiệu chỉnh thành xác suất đúng. Đối chứng: [bonus-controls.txt](../../lab/results/bonus-controls.txt), [pytest-bonus-offline.txt](../../lab/results/pytest-bonus-offline.txt).

**B2 — Memory decay:** `decay_memory()` nhận tuổi từng field từ bên gọi, tính retention `2 ** (-elapsed_days / half_life_days)`, mặc định half-life 30 ngày và ngưỡng xóa 0.2. Tuổi 90 ngày cho 0.125 nên đủ điều kiện xóa; field mới xác nhận có tuổi 0 được giữ. Tên được bảo vệ mặc định. `dry_run=True` chỉ xem trước; áp dụng cần `dry_run=False`. Khi xóa, context cũ của đúng user được làm sạch để không khôi phục fact từ summary/recent; user khác không bị ảnh hưởng. Lợi ích là kiểm soát dữ liệu cũ; rủi ro là quên fact vẫn đúng và mất context ngắn hạn của user khi áp dụng. Cơ chế chỉ chạy khi gọi chủ động, chưa tự theo dõi tuổi/tần suất. Bằng chứng trong [test_bonus.py](../../lab/tests/student/test_bonus.py) và log đối chứng B1/B2.

**B3 — Live mode:** dùng provider config được cấp, với llama.cpp `b12921` và Qwen2.5-0.5B-Instruct Q4_K_M chạy CPU qua endpoint `custom` tại loopback. Môi trường SDK riêng đặt trong `state/live-env`; model/binary không được commit. Bộ demo có 4 lượt training và 2 recall cho mỗi agent/chế độ; tổng 12 request LLM thật. Tham số: 4 CPU threads, context 4096, temperature 0, output tối đa 160 token/call; Advanced dùng ngưỡng compact 180, giữ 2 message.

| Chế độ | Recall | Quality | Prompt ước lượng | Input/output token endpoint | Thời gian request |
|---|---:|---:|---:|---|---:|
| offline/Baseline | 0 | 0 | 416 | Không gọi provider | 0.0037 s |
| offline/Advanced | 1 | 5 | 610 | Không gọi provider | 0.0262 s |
| live/Baseline | 0 | 0 | 608 | 918 / 217 | 6.0633 s |
| live/Advanced | 1 | 5 | 1254 | 1417 / 140 | 6.1757 s |

Trace tại [live-benchmark.json](../../lab/results/live-benchmark.json), stdout tại [live-benchmark.txt](../../lab/results/live-benchmark.txt), phiên bản/hash tại [live-runtime.json](../../lab/results/live-runtime.json), cách chạy tại [live-reproduction.md](../../lab/results/live-reproduction.md). Trace live, các test và benchmark core được kiểm chứng trên code commit `57640f0`. Bộ demo live không thay thế hai suite offline bắt buộc. Test routing dùng model giả được tách riêng trong [pytest-live-wiring.txt](../../lab/results/pytest-live-wiring.txt).

Phí hosted API của lần chạy local là 0 USD; tiền điện, CPU/RAM và khấu hao chưa được đo. Thời gian chỉ cộng request, không gồm tải/khởi động model và có ảnh hưởng cache. Nếu đổi sang cloud, cần tính phí theo usage thực tế và giá provider, đồng thời bảo vệ dữ liệu/key. Model nhỏ vẫn có thể hiểu sai đại từ, hallucinate hoặc nhầm fact cũ trong summary.

| Tiêu chí | Tự đánh giá | Bằng chứng chính |
|---|---:|---|
| C1 | 5/5 | Estimator ổn định và dùng chung |
| C2 | 10/10 | CRUD, byte size, đường dẫn và user isolation |
| C3 | 15/15 | Trigger/recent, summary kế thừa và prompt giảm |
| C4 | 10/10 | Baseline nhớ cùng thread, quên thread mới, counter đúng |
| C5 | 15/15 | Persistent recall qua instance/process mới |
| C6 | 10/10 | Correction, lọc nhiễu và regression ngoài dataset |
| C7 | 10/10 | Sáu chỉ số và công thức scoring |
| C8 | 10/10 | Fresh recall thread, state sạch, repeat giống nhau |
| C9 | 5/5 | Bốn test bắt buộc và các test bổ sung có assertion |
| C10 | 10/10 | Báo cáo, bảng kết quả và log liên kết source |
| **Bắt buộc** | **100/100** | |
| B1 | 3/3 | Confidence threshold có đối chứng |
| B2 | 3/3 | Decay có preview, test tuổi và rủi ro được phân tích |
| B3 | 4/4 | Provider thật, so offline/live, usage và chi phí |
| **Bonus** | **10/10** | |

Các điểm tự đánh giá căn cứ vào bằng chứng trong phạm vi đã kiểm chứng. Phần còn hạn chế gồm độ phủ diễn đạt của regex, bảo toàn chi tiết trong summary, ghi file đồng thời và tự theo dõi tuổi memory. Chưa kiểm chứng live trên toàn bộ Standard/Stress, các provider khác hoặc ma trận hệ điều hành/Python khác.

## AI, tài liệu tham khảo và khó khăn

**Người thực hiện và chịu trách nhiệm bài nộp: Trần Xuân Trường — MSSV 2A202603617.** Công cụ hỗ trợ: OpenAI Codex. Phạm vi hỗ trợ gồm đọc và phân tích hướng dẫn, giải thích yêu cầu, tạo/chỉnh sửa code và test, hỗ trợ chạy kiểm chứng và biên tập báo cáo. Các kết quả được đối chiếu bằng test, benchmark, hồ sơ lưu trên đĩa và log thực tế. Học viên chịu trách nhiệm kiểm tra, hiểu và giải thích nội dung bài nộp.

Tài liệu tham khảo: [README](../../README.md), [student guide](../../docs/student_guide.md), [contracts](../../docs/contracts.md), [RUBRIC](../../docs/RUBRIC.md), [SUBMISSION](../../docs/SUBMISSION.md) và [tài liệu ví dụ live](../../docs/references/examples/README.md). Helper tiếng Việt, provider, dữ liệu và test cố định của đề được giữ nguyên.

Khó khăn chính là phân biệt khẳng định với câu hỏi/nhiễu, cập nhật correction mà không giữ fact cũ, kế thừa summary qua nhiều lần compact và đo prompt không đếm đôi. Thiết kế offline xác định giúp tái hiện các ca lỗi; tách profile và summary giúp phân biệt độ bền qua phiên với mục tiêu giảm context. Đối với LLM thật, chỉ dẫn về đại từ người dùng và thứ tự ưu tiên profile hiện tại giúp giảm nhầm lẫn, nhưng vẫn cần kiểm tra response thay vì chỉ dựa vào điểm so khớp chuỗi.
