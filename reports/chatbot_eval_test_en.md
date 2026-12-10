# Chatbot: question understanding

test split (English translations), 34 questions, model: qwen3.5:4b. Entity linking 100%, dates 100%. Exact = same answer set as the gold plan.

| Kind | n | rules exact | rules F1 | llm exact | llm F1 |
|---|---|---|---|---|---|
| all | 34 | 56% | 0.64 | 88% | 0.90 |
| 1-hop | 10 | 90% | 0.90 | 90% | 0.90 |
| 2 điều kiện | 6 | 33% | 0.33 | 83% | 0.92 |
| 2-hop | 6 | 0% | 0.30 | 67% | 0.67 |
| 3-hop | 3 | 0% | 0.32 | 100% | 1.00 |
| đường đi | 1 | 100% | 1.00 | 100% | 1.00 |
| cặp | 1 | 100% | 1.00 | 100% | 1.00 |
| hồ sơ | 1 | 100% | 1.00 | 100% | 1.00 |
| SNA | 4 | 75% | 0.75 | 100% | 1.00 |
| ngoài phạm vi | 2 | 100% | 1.00 | 100% | 1.00 |
