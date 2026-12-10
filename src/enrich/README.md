# Làm giàu dữ liệu đồ thị (`src/enrich/`)

Phần này làm giàu đồ thị từ văn bản và tạo bằng chứng cho mục "Làm giàu và phân tích dữ liệu" (2đ) cùng mục
"mô hình ngôn ngữ nhỏ ≤ 9B". Code chỉ nằm trong thư mục này. Định dạng các file `data/` và code của chatbot giữ nguyên.

| File | Mục chấm | Làm gì |
|---|---|---|
| `ner_model.py` | NER (0.5đ) | Mô hình GLiNER đa ngữ (~0.2B tham số) chạy cạnh từ điển Wikidata. Nó tìm tên người và tổ chức mà từ điển bỏ sót, rồi liên kết sang Wikidata để thành node mới. Có đánh giá P/R/F1 so với từ điển. |
| `slm.py` | Quan hệ (0.5đ) + SLM ≤ 9B (1đ) | Dùng `qwen3.5:4b` qua Ollama, cùng mô hình với chatbot, để trích quan hệ. Mô hình này cũng làm người bỏ phiếu thứ 3 cho hai loại cạnh yếu (ECONOMIC_AID, EXPELLED_DIPLOMAT). Có so sánh với ensemble LLM lớn trên 314 nhãn vàng. |
| `wiki_events.py` | Thu thập (0.5đ) | Nguồn văn bản thứ hai có ngày tháng: các trang "Portal:Current events" trên Wikipedia. |
| `relink.py` | Quan hệ (0.5đ) | Gắn lại các câu đã trích với alias mới (China, Beijing, Iraq, Cuba, Peru, Laos, Oman, Fiji, Chad, Mali, Togo) và cho SLM trích quan hệ của các nước này. Không cần `data/raw`. |
| `test_enrich.py` | | Kiểm tra offline: `python src/enrich/test_enrich.py` in ra `ok` và `ok slm`. |

## Chuẩn bị (một lần)

```
pip install gliner
ollama pull qwen3.5:4b        # đã có nếu chatbot đã chạy được
```

Nếu máy không có `data/raw/*.jsonl` và `data/processed/sentences.jsonl` (không có trong git), `ner_model.py scan` và `slm.py eval` tự dùng văn bản câu trong `relations.jsonl` và thực thể trong `entity_links.jsonl.gz`.

## Bước 1 (không cần data/raw): gắn lại China và các nước tên ngắn

```
python src/enrich/relink.py link              # 2.206 câu được gắn thêm nước -> entity_links.jsonl.gz, relink_todo.jsonl
python src/enrich/relink.py extract           # Qwen trích quan hệ của các nước mới (sao lưu relations.before_relink.jsonl)
python src/enrich/relink.py sample --n 40     # -> reports/eval_relink_sample.csv: điền label_a, rồi
python src/evaluate.py score --file reports/eval_relink_sample.csv
```
Chỉ quan hệ có một đầu là nước vừa được gắn mới được thêm; quan hệ cũ của câu giữ nguyên. Câu chỉ có China và một thực thể khác chưa từng là câu ứng viên, nên vẫn cần `data/raw` và `preprocess.py` mới lấy được. Mọi lệnh chạy từ thư mục gốc của repo.

## Bước 2: NER bằng mô hình

```
python src/enrich/ner_model.py scan --max-sentences 20000   # ~20k câu ứng viên -> data/processed/ner_scan.jsonl
python src/enrich/ner_model.py sample --n 200               # -> reports/ner_eval_sample.csv
```
Mở `reports/ner_eval_sample.csv` và điền cột `gold`: mọi tên người, quốc gia hoặc tổ chức trong câu, ngăn cách bằng ` | `. Không tính cụm chức danh như "Ngoại trưởng Mỹ". Sau đó chạy:
```
python src/enrich/ner_model.py score                        # -> reports/ner_eval_result.json (P/R/F1: từ điển, mô hình, cả hai)
python src/enrich/ner_model.py link --min-count 3           # node mới -> persons.csv / organizations.csv / aliases*.json
                                                            #   danh sách: data/entities/ner_added.csv
python src/preprocess.py                                    # liên kết lại thực thể với từ điển đã mở rộng
```
Nếu chạy lại `seed_wikidata.py`, file thực thể sẽ bị ghi đè. Khi đó chạy lại `link`, vì nó bỏ qua các QID đã có.
Trên CPU, `scan` mất khoảng 0.1 giây mỗi câu. Không commit `ner_scan.jsonl` vì file này lớn.

## Bước 3: trích quan hệ bằng SLM ≤ 9B

```
python src/enrich/slm.py eval              # SLM trên 314 nhãn vàng -> reports/slm_eval.json
python src/enrich/slm.py extract           # trích quan hệ cho câu mới (sau bước 2), thêm vào relations.jsonl
python src/enrich/slm.py verify            # SLM bỏ phiếu thứ 3 cho ECONOMIC_AID / EXPELLED_DIPLOMAT
                                           #   (tự sao lưu relations.before_slm.jsonl)
```
Trong `reports/slm_eval.json`, mỗi loại cạnh có các chỉ số sau:
- `precision_llm_ensemble`: độ chính xác hiện tại.
- `precision_with_slm_vote`: độ chính xác nếu SLM phải đồng ý.
- `correct_kept_by_slm`: tỉ lệ cạnh đúng được giữ lại.
- `wrong_removed_by_slm`: tỉ lệ cạnh sai bị loại.

Chỉ chạy `verify` nếu `eval` cho thấy SLM giữ lại phần lớn cạnh đúng. Thử nhanh bằng `slm.py extract -- --limit 40`.

## Dựng lại đồ thị

```
python src/build_graph.py && python src/load_neo4j.py && python src/stats.py && python src/sna.py && python src/load_neo4j.py
```
