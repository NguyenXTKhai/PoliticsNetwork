# Chatbot: question understanding

dev split, 56 questions, model: qwen3.5:4b. Entity linking 100%, dates 100%. Exact = same answer set as the gold plan.

| Kind | n | rules exact | rules F1 | llm exact | llm F1 |
|---|---|---|---|---|---|
| all | 56 | 70% | 0.74 | 100% | 1.00 |
| 1-hop | 15 | 100% | 1.00 | 100% | 1.00 |
| 2 điều kiện | 10 | 70% | 0.78 | 100% | 1.00 |
| 2-hop | 9 | 0% | 0.15 | 100% | 1.00 |
| 3-hop | 4 | 0% | 0.12 | 100% | 1.00 |
| đường đi | 2 | 100% | 1.00 | 100% | 1.00 |
| cặp | 2 | 100% | 1.00 | 100% | 1.00 |
| hồ sơ | 2 | 100% | 1.00 | 100% | 1.00 |
| SNA | 8 | 100% | 1.00 | 100% | 1.00 |
| ngoài phạm vi | 4 | 75% | 0.75 | 100% | 1.00 |
