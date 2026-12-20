MẠNG LƯỚI NGOẠI GIAO TỪ CÁC BẢN TIN QUỐC TẾ
Xây dựng đồ thị tri thức, phân tích mạng và hỏi đáp nhiều bước bằng GraphRAG
với mô hình ngôn ngữ 4 tỷ tham số

Học phần : Phân tích mạng phương tiện xã hội trong kinh doanh (INT3235E 1)
Nhóm 11  : Nguyễn Xuân Trường Khải (23020544)
           Vũ Thanh Tùng (23020572)


1. LINK
----------------------------------------------------------------------
Mã nguồn (GitHub) : https://github.com/NguyenXTKhai/PoliticsNetwork
Ứng dụng demo     : http://127.0.0.1:8000 sau khi chạy python src/webapp/server.py
                    (Neo4j: http://localhost:7474)

2. TÓM TẮT
----------------------------------------------------------------------
Từ 83.232 bài báo (The Guardian, VnExpress, Báo Thế giới & Việt Nam,
2016-2026), nhóm xây dựng đồ thị tri thức về quan hệ ngoại giao, phân tích
cấu trúc mạng, và làm một chatbot GraphRAG chạy hoàn toàn trên laptop với
mô hình qwen3.5:4b để trả lời câu hỏi nhiều bước, có trích dẫn câu tin gốc.


3. KẾT QUẢ CHÍNH
----------------------------------------------------------------------
Đồ thị tri thức
  - 2.130 nút, 11.644 cạnh, 16 loại quan hệ; thực thể chuẩn hóa về Wikidata
  - Quan hệ trích bởi 2 mô hình phải đồng thuận (Agnes 2.5 Flash + 3.0 Flash):
    65.420 câu -> 10.111 quan hệ -> 6.439 cạnh hành động
  - Độ chính xác trên 314 mẫu gán nhãn tay: 92,7% (có trọng số: 93,4%)

Phân tích mạng (đồ thị ngoại giao: 1.157 nút, 4.981 cạnh)
  - Thế giới nhỏ: sigma = 33,2; trung bình 3,05 bước giữa hai thực thể
  - Cấu trúc hub-and-spoke; 10 cộng đồng Louvain theo khối địa-chính trị;
    hạt nhân 35 thực thể (k = 18)
  - Top PageRank: Mỹ, Việt Nam, Nga, Israel, Ukraine
  - Thiên lệch nguồn: Việt Nam hạng 1 trong tin tiếng Việt, hạng 160 trong
    tin tiếng Anh

Chatbot hỏi đáp GraphRAG (34 câu kiểm tra giữ riêng, trong 90 câu viết tay)
  - Đúng tập đáp án: 97% (bộ lập kế hoạch theo từ khóa: 59%)
  - Câu hỏi 2-3 bước: 9/9 (theo từ khóa: 0/9)
  - Hỏi bằng tiếng Anh: 88%
  - Câu tóm tắt không có nguồn: giảm từ 15/61 xuống 3/51 nhờ bắt buộc trích dẫn
  - Trung bình 9,6 giây/câu trên GPU laptop 4 GB


4. CÁC BÁO CÁO TRONG REPO (thư mục reports/)
----------------------------------------------------------------------
  stats.md                  thống kê tổng quan đồ thị
  sna.md                    phân tích mạng: thế giới nhỏ, xếp hạng, cộng đồng, hạt nhân
  eval_result.json          đánh giá độ chính xác quan hệ (314 mẫu, kappa, Gwet AC1)
  eval_kb_result.json       đánh giá nút bổ sung từ Wikidata (96,7% trên 60 mẫu)
  chatbot_eval_test.md      chatbot trên tập kiểm tra (34 câu)
  chatbot_eval_test_en.md   chatbot với câu hỏi tiếng Anh
  chatbot_eval_test_loose.md  chatbot khi không bắt buộc trích dẫn
  chatbot_eval_dev.md       chatbot trên tập phát triển (56 câu)
  ANNOTATION_GUIDE.md       hướng dẫn gán nhãn

Ghi chú: sau khi sửa tư cách thành viên tổ chức (10/12/2026), reports/stats.md
ghi 11.687 cạnh và 11 cộng đồng; báo cáo dùng số liệu trước lần sửa này.


5. CHẠY THỬ
----------------------------------------------------------------------
  conda env create -f environment.yml && conda activate politics-network
  docker compose --profile chatbot up -d                 # Neo4j + Ollama
  docker exec ollama-diplomacy ollama pull qwen3.5:4b    # một lần, ~3 GB
  python src/build_graph.py && python src/load_neo4j.py  # đồ thị -> Neo4j
  python src/sna.py && python src/load_neo4j.py          # phân tích mạng, ghi chỉ số vào nút
  python src/webapp/server.py                            # http://127.0.0.1:8000
  python src/webapp/server.py --host 0.0.0.0 --demo      # phát lại 30 câu demo ghi sẵn
